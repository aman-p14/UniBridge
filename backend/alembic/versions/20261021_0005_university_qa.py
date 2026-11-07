"""university q&a: accepted answers, helpful votes, categories, search

The Q&A tables exist since 0001; this adds what the Q&A API relies on (docs/architecture.md
D47-D52):

* ``answers.is_helpful`` / ``helpful_marked_at`` are renamed ``is_accepted`` / ``accepted_at``
  (the question author's choice; "helpful" now means members' votes). At most one accepted
  answer per question (partial unique index); only a visible, undeleted answer can be accepted
  (CHECK), so hiding or deleting an answer must clear its acceptance in the same write.
* ``answer_votes``: one helpful vote per member per answer (primary key); totals are counted.
* Question categories gain ``academics`` and ``international``.
* ``ix_questions_title_trgm`` for partial-word title search (pg_trgm, created in 0001).
* ``uq_notifications_unread_answer``: one unread "question answered" notification per
  question, the coalescing target for bursts of answers.

Non-destructive: a column rename (data kept), new constraints, indexes and a table. If existing
rows would violate a new constraint, the upgrade stops with an explanation instead.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-21 18:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: str | Sequence[str] | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_CATEGORIES = (
    "category IN ('admissions', 'transfer', 'courses', 'professors', 'curriculum', 'internships', "
    "'research', 'housing', 'campus_life', 'financial_aid', 'clubs', 'careers', 'general')"
)
NEW_CATEGORIES = (
    "category IN ('admissions', 'academics', 'transfer', 'courses', 'professors', 'curriculum', "
    "'internships', 'research', 'housing', 'campus_life', 'financial_aid', 'clubs', 'careers', "
    "'international', 'general')"
)
PREFLIGHT = {
    "questions with more than one answer marked helpful": (
        "SELECT count(*) FROM (SELECT question_id FROM answers WHERE is_helpful "
        "GROUP BY question_id HAVING count(*) > 1) multiple"
    ),
    "answers marked helpful without a time": (
        "SELECT count(*) FROM answers WHERE is_helpful <> (helpful_marked_at IS NOT NULL)"
    ),
    "hidden, removed or deleted answers marked helpful": (
        "SELECT count(*) FROM answers WHERE is_helpful "
        "AND (status <> 'visible' OR deleted_at IS NOT NULL)"
    ),
    "duplicate unread question-answered notifications": (
        "SELECT count(*) FROM (SELECT user_id, entity_id FROM notifications "
        "WHERE type = 'question_answered' AND read_at IS NULL "
        "GROUP BY user_id, entity_id HAVING count(*) > 1) duplicates"
    ),
}


def _rename_not_null(old: str, new: str) -> None:
    """PostgreSQL 18 names NOT NULL constraints after the column; keep the name in step with a
    column rename (earlier versions have no such constraint, so this is a no-op there)."""
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = "
        f"'{old}' AND conrelid = 'answers'::regclass) THEN "
        f"ALTER TABLE answers RENAME CONSTRAINT {old} TO {new}; END IF; END $$"
    )


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    problems = [
        f"{count} {label}"
        for label, query in PREFLIGHT.items()
        if (count := bind.execute(sa.text(query)).scalar_one())
    ]
    if problems:
        raise RuntimeError(
            "Migration 0005 found rows that violate the new Q&A constraints: "
            + "; ".join(problems)
            + ". Nothing was changed. Review these rows before upgrading."
        )

    op.alter_column('answers', 'is_helpful', new_column_name='is_accepted')
    _rename_not_null('answers_is_helpful_not_null', 'answers_is_accepted_not_null')
    op.alter_column('answers', 'helpful_marked_at', new_column_name='accepted_at')
    op.create_index(
        'uq_answers_one_accepted_per_question', 'answers', ['question_id'], unique=True,
        postgresql_where=sa.text('is_accepted'),
    )
    op.create_check_constraint(
        op.f('ck_answers_accepted_state'), 'answers', 'is_accepted = (accepted_at IS NOT NULL)'
    )
    op.create_check_constraint(
        op.f('ck_answers_accepted_visible'), 'answers',
        "NOT is_accepted OR (status = 'visible' AND deleted_at IS NULL)",
    )

    op.create_table(
        'answer_votes',
        sa.Column('answer_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['answer_id'], ['answers.id'], name=op.f('fk_answer_votes_answer_id_answers'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_answer_votes_user_id_users'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('answer_id', 'user_id', name=op.f('pk_answer_votes')),
    )
    op.create_index(op.f('ix_answer_votes_user_id'), 'answer_votes', ['user_id'], unique=False)

    op.drop_constraint(op.f('ck_questions_question_category'), 'questions', type_='check')
    op.create_check_constraint(op.f('ck_questions_question_category'), 'questions', NEW_CATEGORIES)

    op.create_index(
        'ix_questions_title_trgm', 'questions', ['title'], unique=False,
        postgresql_using='gin', postgresql_ops={'title': 'gin_trgm_ops'},
    )
    op.create_index(
        'uq_notifications_unread_answer', 'notifications', ['user_id', 'entity_id'], unique=True,
        postgresql_where=sa.text("type = 'question_answered' AND read_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema. Refuses (instead of dropping data) while votes or the new categories
    are in use."""
    bind = op.get_bind()
    votes = bind.execute(sa.text("SELECT count(*) FROM answer_votes")).scalar_one()
    new_categories = bind.execute(
        sa.text("SELECT count(*) FROM questions WHERE category IN ('academics', 'international')")
    ).scalar_one()
    if votes or new_categories:
        raise RuntimeError(
            f"Downgrading 0005 would drop {votes} helpful votes and leave {new_categories} "
            "questions with categories the old schema doesn't allow. Nothing was changed."
        )
    op.drop_index('uq_notifications_unread_answer', table_name='notifications')
    op.drop_index('ix_questions_title_trgm', table_name='questions')
    op.drop_constraint(op.f('ck_questions_question_category'), 'questions', type_='check')
    op.create_check_constraint(op.f('ck_questions_question_category'), 'questions', OLD_CATEGORIES)
    op.drop_index(op.f('ix_answer_votes_user_id'), table_name='answer_votes')
    op.drop_table('answer_votes')
    op.drop_constraint(op.f('ck_answers_accepted_visible'), 'answers', type_='check')
    op.drop_constraint(op.f('ck_answers_accepted_state'), 'answers', type_='check')
    op.drop_index('uq_answers_one_accepted_per_question', table_name='answers')
    op.alter_column('answers', 'accepted_at', new_column_name='helpful_marked_at')
    op.alter_column('answers', 'is_accepted', new_column_name='is_helpful')
    _rename_not_null('answers_is_accepted_not_null', 'answers_is_helpful_not_null')
