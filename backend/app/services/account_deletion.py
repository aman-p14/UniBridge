"""Self-service account deletion (D13). One transaction; the route commits.

Order of operations:
1. Deleted *while sanctioned* (effectively restricted/suspended, or restricted/suspended by a
   moderator in the last 90 days): keep HMACs of the sign-in mailbox and of verified
   institutional addresses (``sanctioned_identifiers``) for a year to stop ban evasion.
2. Optional ``delete_content``: hard-delete the user's answers; questions that other members
   answered are tombstoned and detached (their answers survive), the rest are hard-deleted.
3. Conversations in which nobody else is left are deleted (messages cascade).
4. A receipt email with ``user_id = NULL`` so it survives the delete.
5. Audit ``user.deleted`` (no actor, UUID target only).
6. A Core ``DELETE`` of the user row; database FK actions erase or detach everything else
   (questions/answers/messages keep their content with a NULL author/sender).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.enums import ContentStatus, ModerationActionType, UserRole, UserStatus
from app.core.exceptions import ConflictError, NotAuthenticatedError
from app.models.membership import UniversityMembership
from app.models.networking import Conversation, ConversationParticipant
from app.models.qa import Answer, Question
from app.models.safety import ModerationAction, SanctionedIdentifier
from app.models.user import User
from app.services import email as mail
from app.services.accounts import sanctioned_email_hmac
from app.services.audit import record_audit
from app.services.auth import SANCTIONED_EMAIL_KIND, verify_user_password

INSTITUTIONAL_EMAIL_KIND = "institutional_email"
SANCTION_LOOKBACK = timedelta(days=90)
SANCTIONED_IDENTIFIER_RETENTION = timedelta(days=365)
SANCTION_REASON_CODE = "deleted_while_sanctioned"
REMOVED_QUESTION_TITLE = "[removed by author]"
REMOVED_QUESTION_BODY = "This question was removed by its author."
_SANCTION_ACTIONS = (
    ModerationActionType.RESTRICT_USER,
    ModerationActionType.SUSPEND_USER,
    ModerationActionType.DISABLE_USER,
)
_NO_SYNC = {"synchronize_session": False}


class StaffCannotSelfDeleteError(ConflictError):
    code = "staff_cannot_self_delete"
    message = "Staff accounts can't be deleted. Ask an admin to remove your staff role first."


async def is_sanctioned(db: AsyncSession, user: User, now: datetime) -> bool:
    if user.effective_status(now) in (UserStatus.RESTRICTED, UserStatus.SUSPENDED):
        return True
    recent_action = exists().where(
        ModerationAction.target_user_id == user.id,
        ModerationAction.action.in_(_SANCTION_ACTIONS),
        ModerationAction.created_at >= now - SANCTION_LOOKBACK,
    )
    return bool(await db.scalar(select(recent_action)))


async def _record_sanctioned_identifiers(db: AsyncSession, user: User, now: datetime) -> None:
    institutional = (
        await db.scalars(
            select(UniversityMembership.verified_email_hash).where(
                UniversityMembership.user_id == user.id,
                UniversityMembership.verified_email_hash.is_not(None),
            )
        )
    ).all()
    expires_at = now + SANCTIONED_IDENTIFIER_RETENTION
    identifiers = {(SANCTIONED_EMAIL_KIND, sanctioned_email_hmac(user.email))}
    # Membership hashes are already keyed HMACs of the canonical institutional address.
    identifiers.update((INSTITUTIONAL_EMAIL_KIND, digest) for digest in institutional if digest)
    stmt = insert(SanctionedIdentifier).values(
        [
            {
                "kind": kind,
                "identifier_hmac": digest,
                "reason_code": SANCTION_REASON_CODE,
                "expires_at": expires_at,
            }
            for kind, digest in sorted(identifiers)
        ]
    )
    # Never shorten an existing entry (NULL expiry = indefinite).
    stmt = stmt.on_conflict_do_update(
        index_elements=[SanctionedIdentifier.kind, SanctionedIdentifier.identifier_hmac],
        set_={
            "reason_code": stmt.excluded.reason_code,
            "expires_at": case(
                (SanctionedIdentifier.expires_at.is_(None), None),
                else_=func.greatest(SanctionedIdentifier.expires_at, stmt.excluded.expires_at),
            ),
        },
    )
    await db.execute(stmt)


async def _delete_authored_content(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    await db.execute(
        delete(Answer).where(Answer.author_id == user_id).execution_options(**_NO_SYNC)
    )
    # The user's own answers are gone, so any visible answer left is someone else's.
    answered_by_others = exists().where(
        Answer.question_id == Question.id,
        Answer.status == ContentStatus.VISIBLE,
        Answer.deleted_at.is_(None),
    )
    await db.execute(
        update(Question)
        .where(Question.author_id == user_id, answered_by_others)
        .values(
            title=REMOVED_QUESTION_TITLE,
            body=REMOVED_QUESTION_BODY,
            status=ContentStatus.REMOVED,
            deleted_at=now,
            author_id=None,
            share_academic_context=False,
        )
        .execution_options(**_NO_SYNC)
    )
    await db.execute(
        delete(Question).where(Question.author_id == user_id).execution_options(**_NO_SYNC)
    )


async def _delete_orphaned_conversations(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Delete conversations in which no other participant remains.

    The conversation rows are locked first (in id order), so if both members delete their
    accounts concurrently the second waits for the first and then sees itself alone.
    """
    mine = select(ConversationParticipant.conversation_id).where(
        ConversationParticipant.user_id == user_id
    )
    locked = (
        await db.scalars(
            select(Conversation.id)
            .where(Conversation.id.in_(mine))
            .order_by(Conversation.id)
            .with_for_update()
        )
    ).all()
    if not locked:
        return
    other = aliased(ConversationParticipant)
    someone_else = exists().where(
        other.conversation_id == Conversation.id, other.user_id != user_id
    )
    await db.execute(
        delete(Conversation)
        .where(Conversation.id.in_(mine), ~someone_else)
        .execution_options(**_NO_SYNC)
    )


async def delete_account(
    db: AsyncSession, user: User, *, password: str, delete_content: bool
) -> None:
    """Erase the account (see module docstring). Raises 401 on a wrong password and 409
    ``staff_cannot_self_delete`` for moderators/admins."""
    await verify_user_password(user, password, rehash=False)
    if user.is_staff:
        raise StaffCannotSelfDeleteError()
    now = datetime.now(UTC)
    user_id, email = user.id, user.email

    if await is_sanctioned(db, user, now):
        await _record_sanctioned_identifiers(db, user, now)
    if delete_content:
        await _delete_authored_content(db, user_id, now)
    await _delete_orphaned_conversations(db, user_id)
    await mail.enqueue_email(
        db,
        to_email=email,
        content=mail.account_deleted_email(""),
        category="auth.account_deleted",
        user_id=None,  # survives the delete; scrubbed by the outbox once delivered
    )
    await record_audit(
        db,
        actor_id=None,
        action="user.deleted",
        target_type="user",
        target_id=user_id,
        details={"delete_content": delete_content},
    )
    # Guarded: a concurrent promotion to staff (or a concurrent deletion) deletes nothing and
    # the whole transaction is rolled back by the error below.
    deleted = (
        await db.execute(
            delete(User)
            .where(User.id == user_id, User.role == UserRole.USER)
            .returning(User.id)
            .execution_options(**_NO_SYNC)
        )
    ).first()
    if deleted is None:
        still_exists = await db.scalar(select(exists().where(User.id == user_id)))
        if still_exists:
            raise StaffCannotSelfDeleteError()
        raise NotAuthenticatedError()
