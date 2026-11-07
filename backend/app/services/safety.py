"""Member safety tools: blocking and reporting.

Blocking (docs/architecture.md D28). One row (``user_blocks``) records who blocked whom, but the
effect is symmetric: while either member blocks the other, neither can see the other's profile,
find them in search or recommendations, send or accept a connection request, or receive
notifications about the other (``visibility``, ``blocks``, ``connection_rules``, ``notifications``
already apply this everywhere). Blocking also, in one transaction under the pair lock:
cancels pending requests both ways, removes the connection (its request is kept as ``removed``
by the blocker, so after an unblock the blocked member waits out the usual cool-down), deletes
saved-profile rows both ways and the notifications between the two. Unblocking restores none of
it. The blocked member is never told, and errors never reveal a block.

Reporting (D30). A member reports an *account* (its profile is snapshotted as evidence for
staff), *messages* in one of their conversations (only messages the other member sent, only
the ones chosen, with explicit consent; the snapshot is staff-only and its text admin-only), or
a public *question or answer* they can read (its text is snapshotted for staff).
Only one active report per reporter and target (409 ``report_already_open``). The reporter gets
a neutral receipt; the reported member is never told. Reports never trigger an automatic
sanction: staff decide (``moderation``).

Nothing here commits; the route does.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_errors import conflict_from_integrity_error
from app.core.enums import ConnectionRequestStatus, NotificationType, ReportTargetType
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.networking import Connection, ConnectionRequest
from app.models.notification import Notification
from app.models.profile import StudentProfile
from app.models.safety import Report, UserBlock
from app.models.saved import SavedProfile
from app.models.user import User
from app.schemas.common import UserSummary
from app.schemas.safety import BlockOut, ReportCreate, ReportReceipt
from app.services.messaging import message_report_evidence
from app.services.notifications import notify
from app.services.pair_locks import lock_pair
from app.services.questions import report_evidence
from app.services.user_summaries import MASKED_NAME, build_user_summaries
from app.services.visibility import ordered_pair
from app.utilities.pagination import PageParams, paginate_rows

MEMBER_NOT_FOUND = "We couldn't find that member."
REPORT_ENTITY = "report"


# --- Blocking -------------------------------------------------------------------------------


async def _summary(db: AsyncSession, user_id: uuid.UUID) -> UserSummary:
    # Built without a viewer: the blocker sees whom they blocked (only moderation masks it).
    summaries = await build_user_summaries(db, [user_id])
    return summaries.get(user_id) or UserSummary(id=user_id, display_name=MASKED_NAME, masked=True)


async def _sever(db: AsyncSession, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> None:
    """End every live relationship between the pair (caller holds the pair lock)."""
    low, high = ordered_pair(blocker_id, blocked_id)
    await db.execute(
        update(ConnectionRequest)
        .where(
            ConnectionRequest.pair_low_id == low,
            ConnectionRequest.pair_high_id == high,
            ConnectionRequest.status == ConnectionRequestStatus.PENDING,
        )
        .values(status=ConnectionRequestStatus.CANCELED, updated_at=func.now())
        .execution_options(synchronize_session=False)
    )
    removed = (
        await db.execute(
            delete(Connection)
            .where(Connection.user_a_id == low, Connection.user_b_id == high)
            .returning(Connection.request_id)
            .execution_options(synchronize_session=False)
        )
    ).scalars()
    request_ids = [request_id for request_id in removed if request_id is not None]
    if request_ids:
        await db.execute(
            update(ConnectionRequest)
            .where(
                ConnectionRequest.id.in_(request_ids),
                ConnectionRequest.status == ConnectionRequestStatus.ACCEPTED,
            )
            .values(
                status=ConnectionRequestStatus.REMOVED,
                removed_at=func.now(),
                removed_by_id=blocker_id,
                updated_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
    await db.execute(
        delete(SavedProfile)
        .where(
            or_(
                and_(SavedProfile.user_id == blocker_id, SavedProfile.saved_user_id == blocked_id),
                and_(SavedProfile.user_id == blocked_id, SavedProfile.saved_user_id == blocker_id),
            )
        )
        .execution_options(synchronize_session=False)
    )
    await db.execute(
        delete(Notification)
        .where(
            or_(
                and_(Notification.user_id == blocker_id, Notification.actor_id == blocked_id),
                and_(Notification.user_id == blocked_id, Notification.actor_id == blocker_id),
            )
        )
        .execution_options(synchronize_session=False)
    )


async def block_user(db: AsyncSession, blocker: User, blocked_id: uuid.UUID) -> BlockOut:
    """Idempotent: blocking someone you already blocked returns the existing block."""
    if blocked_id == blocker.id:
        raise BadRequestError("You can't block yourself.", code="cannot_block_self")
    if (await db.execute(select(User.id).where(User.id == blocked_id))).first() is None:
        raise NotFoundError(MEMBER_NOT_FOUND)
    await lock_pair(db, blocker.id, blocked_id)
    try:
        async with db.begin_nested():
            created_at = (
                await db.execute(
                    insert(UserBlock)
                    .values(blocker_id=blocker.id, blocked_id=blocked_id)
                    .on_conflict_do_nothing()
                    .returning(UserBlock.created_at)
                )
            ).scalar_one_or_none()
    except IntegrityError as exc:  # the account was deleted in the meantime
        raise NotFoundError(MEMBER_NOT_FOUND) from exc
    if created_at is None:
        created_at = (
            await db.execute(
                select(UserBlock.created_at).where(
                    UserBlock.blocker_id == blocker.id, UserBlock.blocked_id == blocked_id
                )
            )
        ).scalar_one()
    else:
        await _sever(db, blocker.id, blocked_id)
    return BlockOut(user=await _summary(db, blocked_id), created_at=created_at)


async def unblock_user(db: AsyncSession, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> None:
    """Idempotent. Lifts only *your* block (if they also blocked you, that stays)."""
    await db.execute(
        delete(UserBlock)
        .where(UserBlock.blocker_id == blocker_id, UserBlock.blocked_id == blocked_id)
        .execution_options(synchronize_session=False)
    )


async def list_blocks(
    db: AsyncSession, blocker_id: uuid.UUID, params: PageParams
) -> tuple[list[BlockOut], int]:
    """Your own blocks only (nobody can see who blocked them). Newest first."""
    stmt = (
        select(UserBlock.blocked_id, UserBlock.created_at)
        .where(UserBlock.blocker_id == blocker_id)
        .order_by(UserBlock.created_at.desc(), UserBlock.blocked_id)
    )
    rows, total = await paginate_rows(db, stmt, params)
    summaries = await build_user_summaries(db, [r.blocked_id for r in rows])
    items = [
        BlockOut(
            user=summaries.get(r.blocked_id)
            or UserSummary(id=r.blocked_id, display_name=MASKED_NAME, masked=True),
            created_at=r.created_at,
        )
        for r in rows
    ]
    return items, total


# --- Reporting ------------------------------------------------------------------------------


async def _account_report(db: AsyncSession, reporter: User, data: ReportCreate) -> Report:
    """An account report. The account must exist (even if it's hidden from you, blocked you,
    or you blocked it); its profile is snapshotted for staff."""
    if data.target_id == reporter.id:
        raise BadRequestError("You can't report yourself.", code="cannot_report_self")
    profile = (
        await db.execute(
            select(StudentProfile.display_name, StudentProfile.headline, StudentProfile.bio).where(
                StudentProfile.user_id == data.target_id
            )
        )
    ).first()
    if profile is None:
        raise NotFoundError(MEMBER_NOT_FOUND)
    return Report(
        reporter_id=reporter.id,
        target_type=ReportTargetType.USER,
        target_id=data.target_id,
        target_user_id=data.target_id,
        reason=data.reason,
        details=data.details or None,
        # Exactly the reported content at report time (it may be edited later). Public-profile
        # fields only: no email, courses, affiliations or private settings.
        evidence={
            "profile": {
                "display_name": profile.display_name,
                "headline": profile.headline,
                "bio": profile.bio,
            },
            "captured_at": datetime.now(UTC).isoformat(),
        },
        # Profiles are never auto-hidden (D31): reports only ever reach a human reviewer.
        counts_toward_auto_hide=False,
    )


async def _message_report(db: AsyncSession, reporter: User, data: ReportCreate) -> Report:
    """A report about messages in one of the reporter's conversations (any participant, also
    after a block or a removed connection: the history is theirs). Others get a 404."""
    if not data.message_ids:
        raise BadRequestError("Choose the messages you want to report.", code="messages_required")
    if not data.share_messages:
        raise BadRequestError(
            "Confirm that the selected messages may be shared with our moderators.",
            code="consent_required",
        )
    reported_id, evidence = await message_report_evidence(
        db, reporter.id, data.target_id, list(dict.fromkeys(data.message_ids))
    )
    return Report(
        reporter_id=reporter.id,
        target_type=ReportTargetType.CONVERSATION,
        target_id=data.target_id,
        target_user_id=reported_id,
        reason=data.reason,
        details=data.details or None,
        evidence=evidence,
        counts_toward_auto_hide=False,  # private messages are never auto-hidden
    )


async def _post_report(db: AsyncSession, reporter: User, data: ReportCreate) -> Report:
    """A report about a public question or answer the reporter can read (404 otherwise). The
    snapshot keeps the reported text; the reported member is the post's author."""
    author_id, evidence = await report_evidence(
        db, reporter, data.target_type.value, data.target_id
    )
    return Report(
        reporter_id=reporter.id,
        target_type=data.target_type,
        target_id=data.target_id,
        target_user_id=author_id,
        reason=data.reason,
        details=data.details or None,
        evidence=evidence,
        counts_toward_auto_hide=False,  # automatic hiding (D31) isn't built: staff decide
    )


async def submit_report(db: AsyncSession, reporter: User, data: ReportCreate) -> ReportReceipt:
    """File a report about an account or about messages."""
    if data.target_type is ReportTargetType.USER:
        report = await _account_report(db, reporter, data)
    elif data.target_type is ReportTargetType.CONVERSATION:
        report = await _message_report(db, reporter, data)
    else:
        report = await _post_report(db, reporter, data)
    try:
        async with db.begin_nested():
            db.add(report)
            await db.flush()
    except IntegrityError as exc:  # one active report per reporter and target; or target deleted
        error = conflict_from_integrity_error(exc)
        if error.code == "conflict":
            raise NotFoundError(MEMBER_NOT_FOUND) from exc
        raise error from exc
    await db.refresh(report)
    await notify(
        db,
        user_id=reporter.id,
        type_=NotificationType.REPORT_RECEIVED,
        entity_type=REPORT_ENTITY,
        entity_id=report.id,
    )
    return ReportReceipt(id=report.id, created_at=report.created_at)
