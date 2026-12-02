"""Self-service account deletion (POST /users/me/delete)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AuthTokenPurpose,
    ConnectionReason,
    ConnectionRequestStatus,
    ContentStatus,
    ModerationActionType,
    NotificationType,
    QuestionCategory,
    ReportReason,
    ReportTargetType,
    UserRole,
    UserStatus,
)
from app.core.security import keyed_digest
from app.db.base import Base
from app.models.membership import VerificationRequest
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationFeedback,
    ConversationParticipant,
    Message,
)
from app.models.notification import Notification
from app.models.profile import UserIntendedMajor
from app.models.qa import Answer, Question
from app.models.safety import AuditLog, ModerationAction, Report, SanctionedIdentifier, UserBlock
from app.models.saved import SavedAnswer, SavedProfile, SavedQuestion, SavedUniversity
from app.models.user import User, UserActivityDay, UserPreferences
from app.services import account_deletion
from app.services.accounts import sanctioned_email_hmac
from app.services.email import EmailContent, enqueue_email
from tests.conftest import ClientFactory
from tests.factories import (
    DEFAULT_PASSWORD,
    add_courses,
    add_interests,
    add_skills,
    arranged_by_owner,
    create_course,
    create_interest,
    create_major,
    create_membership,
    create_skill,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_auth import API, STRONG_PASSWORD, error_code, make_token, only_email, outbox

DELETE_URL = f"{API}/users/me/delete"


@dataclass
class World:
    user: User
    friend: User
    third: User
    conversation_id: uuid.UUID
    answered_question_id: uuid.UUID
    unanswered_question_id: uuid.UUID
    hidden_answers_question_id: uuid.UUID
    friend_question_id: uuid.UUID
    friend_answer_id: uuid.UUID
    third_answer_id: uuid.UUID
    own_answer_ids: tuple[uuid.UUID, uuid.UUID]
    own_message_id: uuid.UUID
    friend_message_id: uuid.UUID


async def _exists(db: AsyncSession, model: type[Base], **criteria: object) -> bool:
    stmt = select(func.count()).select_from(model).filter_by(**criteria)
    return bool(await db.scalar(stmt))


async def _get_fresh[T](db: AsyncSession, model: type[T], ident: object) -> T | None:
    return await db.get(model, ident, populate_existing=True)


async def populate(db: AsyncSession) -> World:
    """A user touching every user-referencing table, plus two other members."""
    now = datetime.now(UTC)
    user = await create_user(db, email="full.user@example.com", display_name="Full User")
    friend = await create_user(db, display_name="Friend Member")
    third = await create_user(db, display_name="Third Member")

    university = await create_university(db)
    suggested = await create_university(db)
    async with arranged_by_owner(db):  # directory data (stage C)
        suggested.created_by_id = user.id
    major = await create_major(db, university=university)
    course = await create_course(db, university)
    async with arranged_by_owner(db):  # directory data (stage C)
        course.created_by_id = user.id
    membership = await create_membership(db, user, university, verified=True, major=major)
    membership.verified_email_hash = keyed_digest("full@tu.example.edu", purpose="x")
    prefs = await db.get(UserPreferences, user.id)
    assert prefs is not None
    prefs.active_membership_id = membership.id
    await add_interests(db, user, await create_interest(db))
    await add_skills(db, user, await create_skill(db))
    await add_courses(db, user, course)
    db.add(UserIntendedMajor(user_id=user.id, major_id=major.id))
    db.add(UserActivityDay(user_id=user.id, day=date.today()))
    async with arranged_by_owner(db):  # requests are database-issued (stage D1)
        db.add(
            VerificationRequest(
                user_id=user.id,
                membership_id=membership.id,
                email_domain="tu.example.edu",
                email_hash="e" * 64,
                expires_at=now + timedelta(minutes=30),
            )
        )
    await make_token(db, user, AuthTokenPurpose.PASSWORD_RESET)
    await make_token(db, user, AuthTokenPurpose.EMAIL_CHANGE, new_email="pending.new@example.com")

    # Networking: a pending request, an accepted one with a connection and a conversation.
    db.add(
        ConnectionRequest(
            sender_id=user.id,
            recipient_id=third.id,
            reason=ConnectionReason.NETWORKING,
            message="Would love to connect.",
        )
    )
    accepted = ConnectionRequest(
        sender_id=friend.id,
        recipient_id=user.id,
        reason=ConnectionReason.STUDY_PARTNER,
        message="Study together?",
        status=ConnectionRequestStatus.ACCEPTED,
        university_id=university.id,
        responded_at=now,
    )
    db.add(accepted)
    await db.flush()
    low, high = sorted([user.id, friend.id])
    db.add(Connection(user_a_id=low, user_b_id=high, request_id=accepted.id))
    conversation = Conversation(direct_key=f"{low}:{high}", last_message_seq=2)
    db.add(conversation)
    await db.flush()
    db.add_all(
        [
            ConversationParticipant(conversation_id=conversation.id, user_id=user.id),
            ConversationParticipant(conversation_id=conversation.id, user_id=friend.id),
        ]
    )
    own_message = Message(conversation_id=conversation.id, seq=1, sender_id=user.id, body="Hey!")
    friend_message = Message(
        conversation_id=conversation.id, seq=2, sender_id=friend.id, body="Hi there!"
    )
    db.add_all([own_message, friend_message])
    db.add_all(
        [
            ConversationFeedback(
                conversation_id=conversation.id,
                request_id=accepted.id,
                user_id=user.id,
                is_useful=True,
            ),
            ConversationFeedback(
                conversation_id=conversation.id,
                request_id=accepted.id,
                user_id=friend.id,
                is_useful=True,
            ),
        ]
    )

    # Q&A: the user's questions (answered by others / unanswered / only hidden answers),
    # a friend's question the user answered, and the user's answer on their own question.
    def question(author: User, title: str) -> Question:
        return Question(
            author_id=author.id,
            university_id=university.id,
            category=QuestionCategory.ADMISSIONS,
            title=title,
            body=f"{title} - more details here.",
            share_academic_context=True,
        )

    answered = question(user, "How competitive is admission?")
    unanswered = question(user, "Which dorm is quietest?")
    hidden_only = question(user, "Is the shuttle reliable?")
    friend_question = question(friend, "Best intro CS professor?")
    db.add_all([answered, unanswered, hidden_only, friend_question])
    await db.flush()
    friend_answer = Answer(question_id=answered.id, author_id=friend.id, body="Very competitive.")
    own_followup = Answer(question_id=answered.id, author_id=user.id, body="Thanks, follow-up.")
    hidden_answer = Answer(
        question_id=hidden_only.id,
        author_id=friend.id,
        body="Hidden by a moderator.",
        status=ContentStatus.HIDDEN,
    )
    own_answer = Answer(question_id=friend_question.id, author_id=user.id, body="Professor X.")
    third_answer = Answer(question_id=friend_question.id, author_id=third.id, body="Professor Y.")
    db.add_all([friend_answer, own_followup, hidden_answer, own_answer, third_answer])
    await db.flush()

    db.add_all(
        [
            SavedUniversity(user_id=user.id, university_id=university.id),
            SavedProfile(user_id=user.id, saved_user_id=friend.id),
            SavedProfile(user_id=friend.id, saved_user_id=user.id),
            SavedQuestion(user_id=user.id, question_id=friend_question.id),
            SavedQuestion(user_id=friend.id, question_id=answered.id),
            SavedAnswer(user_id=user.id, answer_id=third_answer.id),
            SavedAnswer(user_id=friend.id, answer_id=own_answer.id),
            Notification(
                user_id=user.id,
                type=NotificationType.CONNECTION_REQUEST_ACCEPTED,
                actor_id=friend.id,
            ),
            Notification(
                user_id=friend.id,
                type=NotificationType.QUESTION_ANSWERED,
                actor_id=user.id,
                entity_type="question",
                entity_id=friend_question.id,
            ),
            Report(
                reporter_id=user.id,
                target_type=ReportTargetType.USER,
                target_id=third.id,
                target_user_id=third.id,
                reason=ReportReason.SPAM,
            ),
            Report(
                reporter_id=third.id,
                target_type=ReportTargetType.USER,
                target_id=user.id,
                target_user_id=user.id,
                reason=ReportReason.HARASSMENT,
            ),
            UserBlock(blocker_id=user.id, blocked_id=third.id),
            UserBlock(blocker_id=third.id, blocked_id=user.id),
            AuditLog(actor_id=user.id, action="auth.password_changed", target_id=user.id),
        ]
    )
    async with arranged_by_owner(db):  # moderation history is staff-written
        db.add(
            ModerationAction(
                action=ModerationActionType.HIDE_CONTENT,
                target_type="answer",
                target_id=hidden_answer.id,
                target_user_id=user.id,
            )
        )
    await enqueue_email(
        db,
        to_email=user.email,
        content=EmailContent(subject="Old mail", text="old", html="<p>old</p>"),
        category="test.misc",
        user_id=user.id,
    )
    await db.flush()
    return World(
        user=user,
        friend=friend,
        third=third,
        conversation_id=conversation.id,
        answered_question_id=answered.id,
        unanswered_question_id=unanswered.id,
        hidden_answers_question_id=hidden_only.id,
        friend_question_id=friend_question.id,
        friend_answer_id=friend_answer.id,
        third_answer_id=third_answer.id,
        own_answer_ids=(own_followup.id, own_answer.id),
        own_message_id=own_message.id,
        friend_message_id=friend_message.id,
    )


async def _user_fk_leftovers(db: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    """Rows in any column with a foreign key to users.id that still hold ``user_id``."""
    leftovers: dict[str, int] = {}
    async with arranged_by_owner(db):  # reads every table, including staff-only ones
        return await _count_leftovers(db, user_id, leftovers)


async def _count_leftovers(
    db: AsyncSession, user_id: uuid.UUID, leftovers: dict[str, int]
) -> dict[str, int]:
    for table in Base.metadata.sorted_tables:
        columns = [table.c.id] if table.name == "users" else []
        columns += [fk.parent for fk in table.foreign_keys if fk.column.table.name == "users"]
        for column in columns:
            count = await db.scalar(
                select(func.count()).select_from(table).where(column == user_id)
            )
            if count:
                leftovers[f"{table.name}.{column.name}"] = int(count)
    return leftovers


async def _tables_mentioning(db: AsyncSession, needle: str) -> dict[str, int]:
    """Rows, per table, in which any column (cast to text) contains ``needle``."""
    found: dict[str, int] = {}
    pattern = f"%{needle}%"
    async with arranged_by_owner(db):  # reads every table, including staff-only ones
        for table in Base.metadata.sorted_tables:
            condition = sa.or_(
                *(sa.cast(column, sa.Text).ilike(pattern) for column in table.columns)
            )
            count = await db.scalar(select(func.count()).select_from(table).where(condition))
            if count:
                found[table.name] = int(count)
    return found


async def test_delete_fully_populated_account(make_client: ClientFactory, db: AsyncSession) -> None:
    world = await populate(db)
    user_id, email = world.user.id, world.user.email
    signed_in = await make_client(world.user)
    friend_client = await make_client(world.friend)
    assert await _user_fk_leftovers(db, user_id)  # sanity: the fixture really is populated

    response = await signed_in.post(
        DELETE_URL, json={"password": DEFAULT_PASSWORD, "delete_content": True}
    )

    assert response.status_code == 204, response.text
    cleared = response.headers.get_list("set-cookie")
    assert any(c.startswith("ub_session=") and "Max-Age=0" in c for c in cleared)
    assert (await signed_in.get(f"{API}/auth/me")).status_code == 401
    assert await _user_fk_leftovers(db, user_id) == {}

    # The email address survives only in the pending deletion receipt, and only encrypted (D4e):
    # it appears in plain text nowhere in the database.
    assert await _tables_mentioning(db, email) == {}
    assert await _tables_mentioning(db, "pending.new@example.com") == {}
    receipt = await only_email(db, to_email=email, category="auth.account_deleted")
    assert receipt.user_id is None
    assert receipt.subject == "Your UniBridge account was deleted"
    assert "Full User" not in receipt.text

    # Content: the user's answers are gone; the answered question is a detached tombstone;
    # other members' answers survive; unanswered (or only hidden-answer) questions are gone.
    for answer_id in world.own_answer_ids:
        assert await _get_fresh(db, Answer, answer_id) is None
    tombstone = await _get_fresh(db, Question, world.answered_question_id)
    assert tombstone is not None
    assert tombstone.author_id is None
    assert tombstone.title == "[removed by author]"
    assert tombstone.body == "This question was removed by its author."
    assert tombstone.status is ContentStatus.REMOVED and tombstone.deleted_at is not None
    assert tombstone.share_academic_context is False
    assert await _get_fresh(db, Answer, world.friend_answer_id) is not None
    assert await _get_fresh(db, Question, world.unanswered_question_id) is None
    assert await _get_fresh(db, Question, world.hidden_answers_question_id) is None
    assert await _get_fresh(db, Question, world.friend_question_id) is not None
    assert await _get_fresh(db, Answer, world.third_answer_id) is not None

    # The conversation stays for the friend; the user's messages are detached.
    assert await _get_fresh(db, Conversation, world.conversation_id) is not None
    own_message = await _get_fresh(db, Message, world.own_message_id)
    assert own_message is not None and own_message.sender_id is None
    assert await _exists(db, ConversationParticipant, conversation_id=world.conversation_id) is True

    # Other members are untouched.
    for other in (world.friend, world.third):
        assert await _exists(db, User, id=other.id)
    assert await _exists(db, SavedQuestion, user_id=world.friend.id)
    assert await _exists(db, Report, reporter_id=world.third.id)
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "user.deleted"))
    ).scalar_one()
    assert audit.actor_id is None
    assert (audit.target_type, audit.target_id) == ("user", user_id)
    assert audit.details == {"delete_content": True}
    assert not (await db.execute(select(SanctionedIdentifier))).scalars().all()

    # When the friend deletes too, the now-orphaned conversation goes with its messages.
    friend_response = await friend_client.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})

    assert friend_response.status_code == 204
    assert await _get_fresh(db, Conversation, world.conversation_id) is None
    assert await _get_fresh(db, Message, world.friend_message_id) is None
    assert await _user_fk_leftovers(db, world.friend.id) == {}


async def test_without_delete_content_posts_remain_detached(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    world = await populate(db)
    signed_in = await make_client(world.user)

    response = await signed_in.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})

    assert response.status_code == 204
    for question_id in (world.answered_question_id, world.unanswered_question_id):
        question = await _get_fresh(db, Question, question_id)
        assert question is not None
        assert question.author_id is None and question.status is ContentStatus.VISIBLE
        assert question.title != "[removed by author]"
    for answer_id in world.own_answer_ids:
        answer = await _get_fresh(db, Answer, answer_id)
        assert answer is not None and answer.author_id is None
    assert await _user_fk_leftovers(db, world.user.id) == {}


async def test_delete_requires_auth_csrf_and_password(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db)
    signed_in = await make_client(user)

    anonymous = await client.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})
    no_csrf = await signed_in.post(
        DELETE_URL, json={"password": DEFAULT_PASSWORD}, headers={"X-CSRF-Token": ""}
    )
    wrong = await signed_in.post(DELETE_URL, json={"password": "not-my-password"})
    missing = await signed_in.post(DELETE_URL, json={})

    assert anonymous.status_code == 401
    assert no_csrf.status_code == 403 and error_code(no_csrf) == "csrf_failed"
    assert wrong.status_code == 401 and error_code(wrong) == "invalid_credentials"
    assert missing.status_code == 422
    assert await _exists(db, User, id=user.id)
    assert not await outbox(db, category="auth.account_deleted")


@pytest.mark.parametrize("role", [UserRole.MODERATOR, UserRole.ADMIN])
async def test_staff_cannot_self_delete(
    make_client: ClientFactory, db: AsyncSession, role: UserRole
) -> None:
    staff = await create_user(db, role=role)
    signed_in = await make_client(staff)

    response = await signed_in.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})

    assert response.status_code == 409
    assert error_code(response) == "staff_cannot_self_delete"
    assert await _exists(db, User, id=staff.id)


async def test_concurrent_promotion_blocks_deletion(db: AsyncSession) -> None:
    """The final DELETE is guarded by role, so a promotion that lands after the in-memory
    check still prevents deletion (and everything else rolls back)."""
    user = await create_user(db)
    await db.commit()
    user_id = user.id
    async with arranged_by_owner(db):  # a promotion landing concurrently (staff path)
        await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(role=UserRole.MODERATOR)
            .execution_options(synchronize_session=False)
        )
    assert user.role is UserRole.USER  # stale in-memory copy

    with pytest.raises(account_deletion.StaffCannotSelfDeleteError):
        await account_deletion.delete_account(
            db, user, password=DEFAULT_PASSWORD, delete_content=False
        )
    await db.rollback()

    assert await _exists(db, User, id=user_id)
    assert not await outbox(db, category="auth.account_deleted")


async def test_deleting_restricted_user_leaves_sanction_hmacs(
    make_client: ClientFactory, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await create_user(db, email="rule.breaker@gmail.com")
    university = await create_university(db)
    membership = await create_membership(db, user, university, verified=True)
    membership.verified_email_hash = keyed_digest("rb@tu.example.edu", purpose="institutional")
    await set_status(db, user, UserStatus.RESTRICTED)
    signed_in = await make_client(user)

    response = await signed_in.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})

    assert response.status_code == 204
    rows = {
        (row.kind, row.identifier_hmac): row
        for row in (await db.execute(select(SanctionedIdentifier))).scalars()
    }
    assert set(rows) == {
        ("email_canonical", sanctioned_email_hmac("rule.breaker@gmail.com")),
        ("institutional_email", membership.verified_email_hash),
    }
    for row in rows.values():
        assert row.reason_code == "deleted_while_sanctioned"
        assert row.expires_at is not None
        assert timedelta(days=364) < row.expires_at - datetime.now(UTC) <= timedelta(days=365)
    assert await _tables_mentioning(db, "rule.breaker@gmail.com") == {}  # encrypted (D4e)
    assert await only_email(db, to_email="rule.breaker@gmail.com", category="auth.account_deleted")

    # The same mailbox (any variant) can't simply sign up again.
    retry = await client.post(
        f"{API}/auth/register",
        json={
            "email": "RuleBreaker+new@gmail.com",
            "password": STRONG_PASSWORD,
            "display_name": "Fresh Start",
            "age_confirmed": True,
            "terms_accepted": True,
        },
    )
    assert retry.status_code == 202
    assert not await _exists(db, User, email="rulebreaker+new@gmail.com")
    await only_email(db, to_email="rulebreaker+new@gmail.com", category="auth.already_registered")


@pytest.mark.parametrize(
    ("action", "days_ago", "sanctioned"),
    [
        (ModerationActionType.SUSPEND_USER, 10, True),
        (ModerationActionType.RESTRICT_USER, 89, True),
        (ModerationActionType.RESTRICT_USER, 120, False),
        (ModerationActionType.HIDE_CONTENT, 1, False),
    ],
)
async def test_recent_moderation_counts_as_sanctioned(
    make_client: ClientFactory,
    db: AsyncSession,
    action: ModerationActionType,
    days_ago: int,
    sanctioned: bool,
) -> None:
    user = await create_user(db)
    async with arranged_by_owner(db):  # moderation history is staff-written
        db.add(
            ModerationAction(
                action=action,
                target_type="user",
                target_id=user.id,
                target_user_id=user.id,
                created_at=datetime.now(UTC) - timedelta(days=days_ago),
            )
        )
    signed_in = await make_client(user)

    response = await signed_in.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})

    assert response.status_code == 204
    count = await db.scalar(select(func.count()).select_from(SanctionedIdentifier))
    assert count == (1 if sanctioned else 0)


async def test_existing_sanction_entries_are_never_shortened(
    make_client: ClientFactory, db: AsyncSession
) -> None:
    user = await create_user(db, email="repeat@example.com")
    await set_status(db, user, UserStatus.RESTRICTED)
    db.add(
        SanctionedIdentifier(
            kind="email_canonical",
            identifier_hmac=sanctioned_email_hmac("repeat@example.com"),
            reason_code="manual_ban",
            expires_at=None,
        )
    )
    signed_in = await make_client(user)

    response = await signed_in.post(DELETE_URL, json={"password": DEFAULT_PASSWORD})

    assert response.status_code == 204
    row = (await db.execute(select(SanctionedIdentifier))).scalar_one()
    await db.refresh(row)
    assert row.expires_at is None  # indefinite stays indefinite
