"""Connection requests and connections: send, respond (accept/decline/cancel), list, remove.

Rules (docs/architecture.md D14, D28, D29):
* Who may ask whom is decided by ``connection_rules.evaluate_requests``, shared with search
  cards and profiles, so buttons and the API always agree.
* Transitions are single guarded UPDATEs (``WHERE status = 'pending' AND <role>``): double
  clicks and races resolve to one winner; the loser gets 409 ``request_not_pending``.
* The database enforces one pending request per pair in either direction (partial unique index)
  and one connection per pair (ordered pair + unique), so concurrent sends/accepts can't
  create duplicates.
* Errors never reveal blocks, hidden profiles or deleted accounts (generic 404).
* Send and accept take the pair lock (``pair_locks``) shared with blocking, so a block can't
  race a request or an acceptance.
* Declines are silent: the sender isn't notified. Cancel withdraws the recipient's
  notification. Removal records who removed the connection on the originating request.

Nothing here commits; the route does.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import and_, case, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.core.db_errors import (
    FOREIGN_KEY_VIOLATION,
    conflict_from_integrity_error,
    constraint_name,
    sqlstate,
)
from app.core.enums import (
    ConnectionReason,
    ConnectionRequestStatus,
    NotificationType,
)
from app.core.exceptions import (
    AppError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationParticipant,
)
from app.models.notification import Notification
from app.models.profile import StudentProfile
from app.models.university import University
from app.models.user import User
from app.schemas.connections import (
    ConnectionOut,
    ConnectionRequestCreate,
    ConnectionRequestOut,
    ConnectionState,
    RequestAction,
)
from app.schemas.profiles import ConnectionStatus, RequestDirection
from app.schemas.refs import UniversityRef
from app.services.blocks import is_blocked_between
from app.services.connection_rules import (
    CannotRequestReason,
    RequestEligibility,
    evaluate_request,
)
from app.services.email import connection_accepted_email, connection_request_email
from app.services.messaging import ensure_direct_conversation
from app.services.notifications import notify
from app.services.pair_locks import lock_pair
from app.services.profiles import PROFILE_NOT_FOUND
from app.services.universities import contains_pattern
from app.services.user_summaries import build_user_summaries
from app.services.visibility import (
    available_member_clause,
    is_hidden_from_members,
    ordered_pair,
)
from app.utilities.pagination import PageParams, paginate_rows, paginate_scalars

REQUEST_NOT_FOUND = "We couldn't find that connection request."
CONNECTION_NOT_FOUND = "We couldn't find that connection."
REQUEST_ENTITY = "connection_request"
CONNECTION_ENTITY = "connection"


# --- Status between two members -------------------------------------------------------------


def state_from_eligibility(user_id: uuid.UUID, eligibility: RequestEligibility) -> ConnectionState:
    """The viewer's relationship with ``user_id`` as returned by ``evaluate_requests``."""
    state = ConnectionState(
        user_id=user_id,
        can_request=eligibility.can_request,
        cannot_request_reason=eligibility.reason,
        can_ask_question=eligibility.can_ask_question,
    )
    if eligibility.reason is CannotRequestReason.ALREADY_CONNECTED:
        state.connection_status = ConnectionStatus.CONNECTED
        state.connection_id = eligibility.connection_id
    elif eligibility.reason is CannotRequestReason.REQUEST_PENDING:
        state.connection_status = ConnectionStatus.PENDING_OUTGOING
        state.pending_request_id = eligibility.outgoing_request_id
        state.request_direction = RequestDirection.OUTGOING
    elif eligibility.reason is CannotRequestReason.REVERSE_REQUEST_PENDING:
        state.connection_status = ConnectionStatus.PENDING_INCOMING
        state.pending_request_id = eligibility.incoming_request_id
        state.request_direction = RequestDirection.INCOMING
    return state


async def get_connection_state(
    db: AsyncSession, viewer: User, user_id: uuid.UUID
) -> ConnectionState:
    return state_from_eligibility(user_id, await evaluate_request(db, viewer, user_id))


# --- Sending --------------------------------------------------------------------------------


def _denied(eligibility: RequestEligibility) -> AppError:
    """The API error for a request ``evaluate_requests`` refused (reasons double as codes)."""
    reason = eligibility.reason
    match reason:
        case CannotRequestReason.SELF:
            return BadRequestError(
                "You can't send a connection request to yourself.", code="cannot_request_self"
            )
        case CannotRequestReason.ALREADY_CONNECTED:
            return ConflictError("You're already connected with this member.", code=reason)
        case CannotRequestReason.REQUEST_PENDING:
            return ConflictError("You already sent this member a request.", code=reason)
        case CannotRequestReason.REVERSE_REQUEST_PENDING:
            return ConflictError(
                "This member already sent you a request. Accept it instead.",
                code=reason,
                details={"request_id": str(eligibility.incoming_request_id)},
            )
        case CannotRequestReason.NOT_ACCEPTING:
            return ConflictError(
                "This member isn't accepting connection requests right now.", code=reason
            )
        case CannotRequestReason.COOLDOWN:
            return ConflictError("You can't send this member another request yet.", code=reason)
        case CannotRequestReason.TOO_MANY_PENDING:
            limit = get_settings().max_pending_outgoing_requests
            return ConflictError(
                f"You have {limit} requests waiting for a reply. Cancel some or wait for "
                "replies before sending more.",
                code=reason,
            )
        case CannotRequestReason.TRY_LATER:
            return ConflictError(
                "This member received a lot of requests today. Try again tomorrow.", code=reason
            )
        case CannotRequestReason.VERIFY_EMAIL:
            return ForbiddenError(
                "Please verify your email address to do this.", code="email_not_verified"
            )
        case CannotRequestReason.RESTRICTED:
            return ForbiddenError(
                "Your account can't send connection requests right now.",
                code="account_restricted",
            )
    # UNAVAILABLE: missing, inactive, hidden, not visible to you, or blocked -- all alike.
    return NotFoundError(PROFILE_NOT_FOUND)


async def _send_conflict(
    db: AsyncSession, sender_id: uuid.UUID, recipient_id: uuid.UUID, exc: IntegrityError
) -> AppError:
    """A concurrent request won the race for this pair (or the recipient was just deleted)."""
    if constraint_name(exc) == "uq_connection_requests_pending_pair":
        low, high = ordered_pair(sender_id, recipient_id)
        pending = (
            await db.execute(
                select(ConnectionRequest.id, ConnectionRequest.sender_id).where(
                    ConnectionRequest.pair_low_id == low,
                    ConnectionRequest.pair_high_id == high,
                    ConnectionRequest.status == ConnectionRequestStatus.PENDING,
                )
            )
        ).first()
        if pending is not None and pending.sender_id == recipient_id:
            return _denied(
                RequestEligibility(
                    can_request=False,
                    reason=CannotRequestReason.REVERSE_REQUEST_PENDING,
                    incoming_request_id=pending.id,
                )
            )
        return _denied(
            RequestEligibility(can_request=False, reason=CannotRequestReason.REQUEST_PENDING)
        )
    if sqlstate(exc) == FOREIGN_KEY_VIOLATION:
        return NotFoundError(PROFILE_NOT_FOUND)
    return conflict_from_integrity_error(exc)


async def _display_names(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = await db.execute(
        select(StudentProfile.user_id, StudentProfile.display_name).where(
            StudentProfile.user_id.in_(list(ids))
        )
    )
    return {user_id: name for user_id, name in rows.all()}


async def send_request(
    db: AsyncSession, sender: User, data: ConnectionRequestCreate
) -> ConnectionRequestOut:
    if data.recipient_id != sender.id:
        await lock_pair(db, sender.id, data.recipient_id)  # vs. a concurrent block or request
    eligibility = await evaluate_request(db, sender, data.recipient_id)
    if not eligibility.can_request:
        raise _denied(eligibility)
    asks_question = data.reason is ConnectionReason.ASK_QUESTION or bool(data.question)
    if asks_question and not eligibility.can_ask_question:
        raise BadRequestError(
            "This member isn't taking questions from prospective students right now. "
            "Choose another reason.",
            code="questions_not_accepted",
        )
    if (
        data.university_id is not None
        and not (
            await db.execute(select(exists().where(University.id == data.university_id)))
        ).scalar()
    ):
        raise BadRequestError("Choose a valid university.", code="invalid_university")

    request = ConnectionRequest(
        sender_id=sender.id,
        recipient_id=data.recipient_id,
        reason=data.reason,
        message=data.message,
        question=data.question or None,
        university_id=data.university_id,
    )
    try:
        async with db.begin_nested():
            db.add(request)
            await db.flush()
    except IntegrityError as exc:
        raise await _send_conflict(db, sender.id, data.recipient_id, exc) from exc
    await db.refresh(request)  # server-generated pair columns and timestamps

    # One "sent you a request" notification per pair: replace any left by an earlier request
    # (declined or accepted long ago), so repeated requests never stack up.
    await _delete_notifications(
        db,
        user_id=request.recipient_id,
        actor_id=sender.id,
        type_=NotificationType.CONNECTION_REQUEST_RECEIVED,
    )
    names = await _display_names(db, [sender.id, request.recipient_id])
    await notify(
        db,
        user_id=request.recipient_id,
        type_=NotificationType.CONNECTION_REQUEST_RECEIVED,
        actor_id=sender.id,
        entity_type=REQUEST_ENTITY,
        entity_id=request.id,
        email=connection_request_email(
            names.get(request.recipient_id, ""), names.get(sender.id, "A UniBridge member")
        ),
        email_dedupe_key=f"connection_request:{request.id}",
    )
    return (await _request_outs(db, sender.id, [request]))[0]


# --- Responding -----------------------------------------------------------------------------


async def _delete_notifications(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    type_: NotificationType,
    actor_id: uuid.UUID | None = None,
    entity_id: uuid.UUID | None = None,
) -> None:
    stmt = delete(Notification).where(Notification.user_id == user_id, Notification.type == type_)
    if actor_id is not None:
        stmt = stmt.where(Notification.actor_id == actor_id)
    if entity_id is not None:
        stmt = stmt.where(Notification.entity_id == entity_id)
    await db.execute(stmt.execution_options(synchronize_session=False))


async def _mark_request_notification_read(
    db: AsyncSession, recipient_id: uuid.UUID, request_id: uuid.UUID
) -> None:
    """Responding to a request clears its notification badge."""
    await db.execute(
        update(Notification)
        .where(
            Notification.user_id == recipient_id,
            Notification.type == NotificationType.CONNECTION_REQUEST_RECEIVED,
            Notification.entity_id == request_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=func.now())
        .execution_options(synchronize_session=False)
    )


async def _transition(
    db: AsyncSession,
    request_id: uuid.UUID,
    *,
    role: ColumnElement[bool],
    to: ConnectionRequestStatus,
) -> None:
    """Guarded single-statement transition out of ``pending``; 0 rows -> 409."""
    values: dict[str, object] = {"status": to, "updated_at": func.now()}
    if to in (ConnectionRequestStatus.ACCEPTED, ConnectionRequestStatus.DECLINED):
        values["responded_at"] = func.now()
    result = await db.execute(
        update(ConnectionRequest)
        .where(
            ConnectionRequest.id == request_id,
            role,
            ConnectionRequest.status == ConnectionRequestStatus.PENDING,
        )
        .values(**values)
        .returning(ConnectionRequest.id)
        .execution_options(synchronize_session=False)
    )
    if result.first() is None:
        raise ConflictError("This request is no longer pending.", code="request_not_pending")


async def _accept(
    db: AsyncSession, recipient: User, request_id: uuid.UUID, sender_id: uuid.UUID
) -> None:
    await lock_pair(db, recipient.id, sender_id)  # vs. a concurrent block
    # A sender who was blocked, suspended or hidden since sending can't be accepted.
    if await is_blocked_between(db, recipient.id, sender_id) or await is_hidden_from_members(
        db, sender_id
    ):
        raise NotFoundError(REQUEST_NOT_FOUND)
    await _transition(
        db,
        request_id,
        role=ConnectionRequest.recipient_id == recipient.id,
        to=ConnectionRequestStatus.ACCEPTED,
    )
    low, high = ordered_pair(sender_id, recipient.id)
    connection_id = (
        await db.execute(
            insert(Connection)
            .values(user_a_id=low, user_b_id=high, request_id=request_id)
            .on_conflict_do_nothing(index_elements=[Connection.user_a_id, Connection.user_b_id])
            .returning(Connection.id)
        )
    ).scalar_one_or_none()
    if connection_id is None:  # already connected through another path: keep that row
        connection_id = (
            await db.execute(
                select(Connection.id).where(
                    Connection.user_a_id == low, Connection.user_b_id == high
                )
            )
        ).scalar_one()
    await ensure_direct_conversation(db, low, high)
    await _mark_request_notification_read(db, recipient.id, request_id)

    await _delete_notifications(  # e.g. an earlier connection that was removed
        db,
        user_id=sender_id,
        actor_id=recipient.id,
        type_=NotificationType.CONNECTION_REQUEST_ACCEPTED,
    )
    names = await _display_names(db, [sender_id, recipient.id])
    await notify(
        db,
        user_id=sender_id,
        type_=NotificationType.CONNECTION_REQUEST_ACCEPTED,
        actor_id=recipient.id,
        entity_type=CONNECTION_ENTITY,
        entity_id=connection_id,
        email=connection_accepted_email(
            names.get(sender_id, ""), names.get(recipient.id, "A UniBridge member")
        ),
        email_dedupe_key=f"connection_accepted:{request_id}",
    )


async def respond_to_request(
    db: AsyncSession, user: User, request_id: uuid.UUID, action: RequestAction
) -> ConnectionRequestOut:
    """Accept/decline (recipient) or cancel (sender) a pending request.

    404 if the request doesn't exist or isn't yours; 403 for the wrong side of the request;
    409 ``request_not_pending`` once it has been answered, canceled or removed.
    """
    row = (
        await db.execute(
            select(ConnectionRequest.sender_id, ConnectionRequest.recipient_id).where(
                ConnectionRequest.id == request_id
            )
        )
    ).first()
    if row is None or user.id not in (row.sender_id, row.recipient_id):
        raise NotFoundError(REQUEST_NOT_FOUND)

    if action is RequestAction.CANCEL:
        if user.id != row.sender_id:
            raise ForbiddenError("Only the member who sent this request can cancel it.")
        await _transition(
            db,
            request_id,
            role=ConnectionRequest.sender_id == user.id,
            to=ConnectionRequestStatus.CANCELED,
        )
        await _delete_notifications(
            db,
            user_id=row.recipient_id,
            type_=NotificationType.CONNECTION_REQUEST_RECEIVED,
            entity_id=request_id,
        )
    else:
        if user.id != row.recipient_id:
            raise ForbiddenError("Only the member who received this request can respond to it.")
        if action is RequestAction.ACCEPT:
            await _accept(db, user, request_id, row.sender_id)
        else:
            await _transition(
                db,
                request_id,
                role=ConnectionRequest.recipient_id == user.id,
                to=ConnectionRequestStatus.DECLINED,
            )
            await _mark_request_notification_read(db, user.id, request_id)

    request = (
        await db.execute(
            select(ConnectionRequest)
            .where(ConnectionRequest.id == request_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return (await _request_outs(db, user.id, [request]))[0]


# --- Removing -------------------------------------------------------------------------------


async def remove_connection(db: AsyncSession, user_id: uuid.UUID, connection_id: uuid.UUID) -> None:
    """Either member may remove the connection; the other member isn't notified.

    The originating request is kept as ``removed`` (who and when), which also gives the
    remover a cool-down from new requests by the other member.
    """
    removed = (
        await db.execute(
            delete(Connection)
            .where(
                Connection.id == connection_id,
                or_(Connection.user_a_id == user_id, Connection.user_b_id == user_id),
            )
            .returning(Connection.request_id)
            .execution_options(synchronize_session=False)
        )
    ).first()
    if removed is None:
        raise NotFoundError(CONNECTION_NOT_FOUND)
    if removed.request_id is not None:
        await db.execute(
            update(ConnectionRequest)
            .where(
                ConnectionRequest.id == removed.request_id,
                ConnectionRequest.status == ConnectionRequestStatus.ACCEPTED,
            )
            .values(
                status=ConnectionRequestStatus.REMOVED,
                removed_at=func.now(),
                removed_by_id=user_id,
                updated_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )


# --- Reading --------------------------------------------------------------------------------


async def _request_outs(
    db: AsyncSession, viewer_id: uuid.UUID, requests: Sequence[ConnectionRequest]
) -> list[ConnectionRequestOut]:
    def other(r: ConnectionRequest) -> uuid.UUID:
        return r.recipient_id if r.sender_id == viewer_id else r.sender_id

    summaries = await build_user_summaries(db, [other(r) for r in requests], viewer_id=viewer_id)
    university_ids = {r.university_id for r in requests if r.university_id is not None}
    universities = (
        {
            u.id: UniversityRef.model_validate(u)
            for u in (
                await db.execute(select(University).where(University.id.in_(university_ids)))
            ).scalars()
        }
        if university_ids
        else {}
    )
    accepted = [r.id for r in requests if r.status is ConnectionRequestStatus.ACCEPTED]
    connection_ids = (
        dict(
            (
                await db.execute(
                    select(Connection.request_id, Connection.id).where(
                        Connection.request_id.in_(accepted)
                    )
                )
            ).all()
        )
        if accepted
        else {}
    )
    items = []
    for r in requests:
        summary = summaries.get(other(r))
        if summary is None:  # account deleted mid-request (rows cascade with it)
            continue
        items.append(
            ConnectionRequestOut(
                id=r.id,
                direction=(
                    RequestDirection.OUTGOING
                    if r.sender_id == viewer_id
                    else RequestDirection.INCOMING
                ),
                status=r.status,
                reason=r.reason,
                message=r.message,
                question=r.question,
                university=universities.get(r.university_id) if r.university_id else None,
                user=summary,
                created_at=r.created_at,
                responded_at=r.responded_at,
                connection_id=connection_ids.get(r.id),
            )
        )
    return items


async def list_requests(
    db: AsyncSession,
    viewer_id: uuid.UUID,
    *,
    direction: RequestDirection,
    statuses: Sequence[ConnectionRequestStatus],
    reasons: Sequence[ConnectionReason],
    params: PageParams,
) -> tuple[list[ConnectionRequestOut], int]:
    """Newest first. Requests involving members you can't see (blocked either way, suspended,
    hidden) are left out."""
    incoming = direction is RequestDirection.INCOMING
    other_id = ConnectionRequest.sender_id if incoming else ConnectionRequest.recipient_id
    mine = (
        ConnectionRequest.recipient_id == viewer_id
        if incoming
        else ConnectionRequest.sender_id == viewer_id
    )
    stmt = (
        select(ConnectionRequest)
        .join(User, User.id == other_id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .where(mine, ConnectionRequest.status.in_(statuses), available_member_clause(viewer_id))
        .order_by(ConnectionRequest.created_at.desc(), ConnectionRequest.id.desc())
    )
    if reasons:
        stmt = stmt.where(ConnectionRequest.reason.in_(reasons))
    rows, total = await paginate_scalars(db, stmt, params)
    return await _request_outs(db, viewer_id, rows), total


async def list_connections(
    db: AsyncSession, viewer_id: uuid.UUID, *, q: str | None, params: PageParams
) -> tuple[list[ConnectionOut], int]:
    """Newest first; ``q`` matches the other member's display name."""
    other_id = case(
        (Connection.user_a_id == viewer_id, Connection.user_b_id), else_=Connection.user_a_id
    )
    stmt = (
        select(Connection.id, other_id.label("other_id"), Connection.created_at)
        .join(User, User.id == other_id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .where(
            or_(Connection.user_a_id == viewer_id, Connection.user_b_id == viewer_id),
            available_member_clause(viewer_id),
        )
        .order_by(Connection.created_at.desc(), Connection.id.desc())
    )
    if q:
        stmt = stmt.where(StudentProfile.display_name.ilike(contains_pattern(q), escape="\\"))
    rows, total = await paginate_rows(db, stmt, params)

    summaries = await build_user_summaries(db, [r.other_id for r in rows], viewer_id=viewer_id)
    keys = {r.id: "{}:{}".format(*ordered_pair(viewer_id, r.other_id)) for r in rows}
    conversations = (
        dict(
            (
                await db.execute(
                    select(Conversation.direct_key, Conversation.id)
                    .join(
                        ConversationParticipant,
                        and_(
                            ConversationParticipant.conversation_id == Conversation.id,
                            ConversationParticipant.user_id == viewer_id,
                        ),
                    )
                    .where(Conversation.direct_key.in_(list(keys.values())))
                )
            ).all()
        )
        if keys
        else {}
    )
    items = [
        ConnectionOut(
            id=r.id,
            user=summaries[r.other_id],
            created_at=r.created_at,
            conversation_id=conversations.get(keys[r.id]),
        )
        for r in rows
        if r.other_id in summaries
    ]
    return items, total
