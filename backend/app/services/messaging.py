"""Direct messages between connected members.

Policy (docs/architecture.md D41-D46):

* **One conversation per pair**, created when a request is accepted (or on first open) and kept
  across removal and reconnection: reconnecting reopens the same thread with its history.
* **Sending** needs your verified, unrestricted account (route guard), participation, a live
  connection, no block either way, and the other member present, not suspended and not hidden
  by moderators. Refusals are ``not_connected`` (the connection was removed) or
  ``unavailable`` (block, suspension, moderation or deleted account: one answer, so a block
  can't be told apart from anything else).
* **History** stays readable to both participants after a removal, a block, or the other
  member's suspension or account deletion: it is their own correspondence, and reports need it.
  Nothing new can be added. Unread counts leave out conversations whose other member is
  unavailable, so no badge moves because of someone you can't reach.
* **Ordering**: ``seq`` is allocated under the conversation row lock, so it follows commit
  order; every cursor uses it, never timestamps.
* **Idempotency**: one message per (conversation, sender, ``client_message_id``). A retry gets
  the stored message back (same id, HTTP 200) and never notifies twice.
* **Races**: sends take the pair lock shared with blocking and accepting, and hold a KEY SHARE
  lock on the connection row, so a concurrent removal or block waits for the send (and then
  ends it) instead of interleaving. Unique constraints and the participant foreign key are the
  database backstops.
* Message text is never logged, and notifications and emails never include it.

Nothing here commits; the route does.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Row, and_, exists, func, or_, select, true, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import rate_limit
from app.core.enums import ConversationKind, UserStatus
from app.core.exceptions import AppError, BadRequestError, ConflictError, NotFoundError
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationParticipant,
    Message,
)
from app.models.profile import StudentProfile
from app.models.user import User
from app.schemas.common import CursorPage, UserSummary
from app.schemas.messages import (
    PREVIEW_LENGTH,
    CannotSendReason,
    ConversationContext,
    ConversationDetail,
    ConversationSummary,
    LastMessage,
    MessageCreate,
    MessageOut,
    ReadState,
    UnreadMessages,
)
from app.services.email import new_message_email
from app.services.notifications import mark_conversation_notifications_read, notify_new_message
from app.services.pair_locks import lock_pair
from app.services.profiles import PROFILE_NOT_FOUND
from app.services.universities import contains_pattern
from app.services.user_summaries import MASKED_NAME, build_user_summaries
from app.services.visibility import available_member_clause, ordered_pair
from app.utilities.pagination import decode_cursor, encode_cursor

CONVERSATION_NOT_FOUND = "We couldn't find that conversation."

Me = ConversationParticipant  # the viewer's own participant row, in queries below


# --- Conversations between a pair -------------------------------------------------------------


def direct_key(a: uuid.UUID, b: uuid.UUID) -> str:
    return "{}:{}".format(*ordered_pair(a, b))


def other_participant(key: str | None, viewer_id: uuid.UUID) -> uuid.UUID:
    """The other member of a direct conversation, from its key (still known after that member
    deleted their account and their participant row went with it)."""
    if key is None:  # pragma: no cover - direct conversations always have a key (DB CHECK)
        raise NotFoundError(CONVERSATION_NOT_FOUND)
    low, high = (uuid.UUID(part) for part in key.split(":"))
    return high if low == viewer_id else low


async def ensure_direct_conversation(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> uuid.UUID:
    """The pair's direct conversation, created if missing. Atomic (``ON CONFLICT``): two
    members opening it at once get the same row. Kept across remove/reconnect."""
    stmt = insert(Conversation).values(kind=ConversationKind.DIRECT, direct_key=direct_key(a, b))
    stmt = stmt.on_conflict_do_update(
        index_elements=[Conversation.direct_key], set_={"updated_at": func.now()}
    ).returning(Conversation.id)
    conversation_id: uuid.UUID = (await db.execute(stmt)).scalar_one()
    await db.execute(
        insert(ConversationParticipant)
        .values(
            [
                {"conversation_id": conversation_id, "user_id": a},
                {"conversation_id": conversation_id, "user_id": b},
            ]
        )
        .on_conflict_do_nothing()
    )
    return conversation_id


async def _participant_row(
    db: AsyncSession, viewer_id: uuid.UUID, conversation_id: uuid.UUID
) -> Row[tuple[Conversation, int]]:
    """The conversation and the viewer's read position; 404 unless the viewer takes part (so a
    guessed id looks exactly like a missing one)."""
    row = (
        await db.execute(
            select(Conversation, Me.last_read_seq)
            .join(Me, and_(Me.conversation_id == Conversation.id, Me.user_id == viewer_id))
            .where(Conversation.id == conversation_id)
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise NotFoundError(CONVERSATION_NOT_FOUND)
    return row


# --- Who can send -----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Partner:
    available: bool  # exists, not blocked either way, not suspended, not hidden by moderators
    connected: bool


def _reason(partner: _Partner, *, viewer_restricted: bool) -> CannotSendReason | None:
    if viewer_restricted:
        return CannotSendReason.RESTRICTED
    if not partner.available:
        return CannotSendReason.UNAVAILABLE
    if not partner.connected:
        return CannotSendReason.NOT_CONNECTED
    return None


def _is_restricted(user: User) -> bool:
    return user.effective_status(datetime.now(UTC)) is UserStatus.RESTRICTED


async def _partners(
    db: AsyncSession, viewer_id: uuid.UUID, other_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, _Partner]:
    """Availability and connection with each member, in two queries."""
    ids = list(set(other_ids))
    if not ids:
        return {}
    available = set(
        (
            await db.execute(
                select(User.id)
                .join(StudentProfile, StudentProfile.user_id == User.id)
                .where(User.id.in_(ids), available_member_clause(viewer_id))
            )
        ).scalars()
    )
    pairs = (
        await db.execute(
            select(Connection.user_a_id, Connection.user_b_id).where(
                or_(
                    and_(Connection.user_a_id == viewer_id, Connection.user_b_id.in_(ids)),
                    and_(Connection.user_b_id == viewer_id, Connection.user_a_id.in_(ids)),
                )
            )
        )
    ).all()
    connected = {b if a == viewer_id else a for a, b in pairs}
    return {i: _Partner(available=i in available, connected=i in connected) for i in ids}


def _send_denied(reason: CannotSendReason) -> AppError:
    match reason:
        case CannotSendReason.NOT_CONNECTED:
            return ConflictError(
                "You can't send messages here anymore because you're no longer connected.",
                code="not_connected",
            )
        case CannotSendReason.RESTRICTED:  # pragma: no cover - the route guard refuses first
            return ConflictError("Your account can't send messages right now.", code=reason)
    return ConflictError("You can't send messages in this conversation.", code="unavailable")


# --- Reading: inbox and detail ----------------------------------------------------------------


def _preview(body: str) -> str:
    text = " ".join(body.split())
    return text if len(text) <= PREVIEW_LENGTH else text[: PREVIEW_LENGTH - 1].rstrip() + "…"


async def _unread_counts(
    db: AsyncSession, viewer_id: uuid.UUID, conversation_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """Messages from the other member after the viewer's read position, per conversation."""
    if not conversation_ids:
        return {}
    rows = await db.execute(
        select(Message.conversation_id, func.count())
        .join(Me, and_(Me.conversation_id == Message.conversation_id, Me.user_id == viewer_id))
        .where(
            Message.conversation_id.in_(conversation_ids),
            Message.seq > Me.last_read_seq,
            Message.sender_id.is_not(None),
            Message.sender_id != viewer_id,
        )
        .group_by(Message.conversation_id)
    )
    return {conversation_id: int(count) for conversation_id, count in rows.all()}


async def _summaries(
    db: AsyncSession, viewer: User, rows: Sequence[Row[tuple[Conversation, int]]]
) -> list[ConversationSummary]:
    """Inbox rows for (conversation, viewer's last_read_seq) pairs: a fixed number of queries
    whatever the page size (no N+1)."""
    others = {c.id: other_participant(c.direct_key, viewer.id) for c, _ in rows}
    users = await build_user_summaries(db, others.values(), viewer_id=viewer.id)
    partners = await _partners(db, viewer.id, others.values())
    with_messages = [(c.id, c.last_message_seq) for c, _ in rows if c.last_message_seq > 0]
    last = (
        {
            m.conversation_id: m
            for m in (
                await db.execute(
                    select(Message).where(
                        tuple_(Message.conversation_id, Message.seq).in_(with_messages)
                    )
                )
            ).scalars()
        }
        if with_messages
        else {}
    )
    unread = await _unread_counts(db, viewer.id, [c.id for c, _ in rows])
    restricted = _is_restricted(viewer)
    items = []
    for conversation, _ in rows:
        other_id = others[conversation.id]
        partner = partners[other_id]
        message = last.get(conversation.id)
        reason = _reason(partner, viewer_restricted=restricted)
        items.append(
            ConversationSummary(
                id=conversation.id,
                other_user=users.get(other_id)
                or UserSummary(id=other_id, display_name=MASKED_NAME, masked=True),
                last_message=LastMessage(
                    seq=message.seq,
                    preview=_preview(message.body),
                    is_mine=message.sender_id == viewer.id,
                    created_at=message.created_at,
                )
                if message is not None
                else None,
                last_message_at=conversation.last_message_at,
                unread_count=unread.get(conversation.id, 0) if partner.available else 0,
                can_send=reason is None,
                cannot_send_reason=reason,
            )
        )
    return items


async def list_conversations(
    db: AsyncSession, viewer: User, *, q: str | None, cursor: str | None, limit: int
) -> CursorPage[ConversationSummary]:
    """Conversations with at least one message, most recent activity first, keyed by
    ``(last_message_at, id)``. ``q`` matches the other member's name, only for members
    available to you (a block can't be found by searching the blocked member's name)."""
    stmt = (
        select(Conversation, Me.last_read_seq)
        .join(Me, and_(Me.conversation_id == Conversation.id, Me.user_id == viewer.id))
        .where(Conversation.last_message_seq > 0)
    )
    if q:
        other = aliased(ConversationParticipant)
        matching = (
            select(User.id)
            .join(StudentProfile, StudentProfile.user_id == User.id)
            .where(
                StudentProfile.display_name.ilike(contains_pattern(q), escape="\\"),
                available_member_clause(viewer.id),
            )
        )
        stmt = stmt.where(
            exists().where(
                other.conversation_id == Conversation.id,
                other.user_id != viewer.id,
                other.user_id.in_(matching),
            )
        )
    if cursor:
        at, row_id = decode_cursor(cursor)
        stmt = stmt.where(
            tuple_(Conversation.last_message_at, Conversation.id) < tuple_(at, row_id)
        )
    stmt = stmt.order_by(Conversation.last_message_at.desc(), Conversation.id.desc()).limit(
        limit + 1
    )
    rows = list((await db.execute(stmt)).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = await _summaries(db, viewer, rows)
    last_conversation = rows[-1][0] if rows else None
    return CursorPage[ConversationSummary](
        items=items,
        next_cursor=encode_cursor(last_conversation.last_message_at, last_conversation.id)
        if has_more and last_conversation is not None
        else None,
        has_more=has_more,
    )


async def unread_totals(db: AsyncSession, viewer: User) -> UnreadMessages:
    """The inbox badge: unread messages from members available to you.

    Polled by every signed-in page, so it never scans all messages: conversations with nothing
    new are skipped via the denormalized ``last_message_seq``, and the rest count only their
    unread range on the ``(conversation_id, seq)`` index (LATERAL, one range per conversation).
    """
    other = aliased(ConversationParticipant)
    unread = (
        select(func.count().label("n"))
        .where(
            Message.conversation_id == Me.conversation_id,
            Message.seq > Me.last_read_seq,
            Message.sender_id != viewer.id,
        )
        .correlate(Me)
        .lateral("unread")
    )
    conversations, messages = (
        await db.execute(
            select(
                func.count().filter(unread.c.n > 0),
                func.coalesce(func.sum(unread.c.n), 0),
            )
            .select_from(Me)
            .join(
                Conversation,
                and_(
                    Conversation.id == Me.conversation_id,
                    Conversation.last_message_seq > Me.last_read_seq,
                ),
            )
            .join(
                other, and_(other.conversation_id == Me.conversation_id, other.user_id != viewer.id)
            )
            .join(User, User.id == other.user_id)
            .join(StudentProfile, StudentProfile.user_id == User.id)
            .join(unread, true())
            .where(Me.user_id == viewer.id, available_member_clause(viewer.id))
        )
    ).one()
    return UnreadMessages(unread_conversations=int(conversations), unread_messages=int(messages))


async def _context(
    db: AsyncSession, viewer_id: uuid.UUID, other_id: uuid.UUID
) -> ConversationContext | None:
    """The accepted request behind the *current* connection (none once it was removed)."""
    low, high = ordered_pair(viewer_id, other_id)
    request = (
        await db.execute(
            select(ConnectionRequest)
            .join(Connection, Connection.request_id == ConnectionRequest.id)
            .where(Connection.user_a_id == low, Connection.user_b_id == high)
        )
    ).scalar_one_or_none()
    if request is None:
        return None
    return ConversationContext(
        reason=request.reason,
        message=request.message,
        question=request.question,
        sent_by_me=request.sender_id == viewer_id,
        created_at=request.created_at,
    )


async def get_conversation(
    db: AsyncSession, viewer: User, conversation_id: uuid.UUID
) -> ConversationDetail:
    row = await _participant_row(db, viewer.id, conversation_id)
    conversation, last_read_seq = row
    [summary] = await _summaries(db, viewer, [row])
    # Pinned only while connected (and never for a member you can't see).
    context = (
        None if summary.other_user.masked else await _context(db, viewer.id, summary.other_user.id)
    )
    return ConversationDetail(
        **summary.model_dump(),
        last_message_seq=conversation.last_message_seq,
        last_read_seq=last_read_seq,
        context=context,
        created_at=conversation.created_at,
    )


async def open_conversation(
    db: AsyncSession, viewer: User, user_id: uuid.UUID
) -> ConversationDetail:
    """The conversation with a connected member (created if it doesn't exist yet). Members you
    can't reach get the same 404 as a private profile; members you're not connected with 409."""
    if user_id == viewer.id:
        raise BadRequestError("You can't message yourself.", code="cannot_message_self")
    await rate_limit.check("conversation_open_user", viewer.id)
    await lock_pair(db, viewer.id, user_id)  # vs. a concurrent block
    partner = (await _partners(db, viewer.id, [user_id]))[user_id]
    if not partner.available:
        raise NotFoundError(PROFILE_NOT_FOUND)
    if not partner.connected:
        raise ConflictError("You can message members once you're connected.", code="not_connected")
    conversation_id = await ensure_direct_conversation(db, viewer.id, user_id)
    return await get_conversation(db, viewer, conversation_id)


# --- Messages -------------------------------------------------------------------------------


def _out(message: Message, viewer_id: uuid.UUID) -> MessageOut:
    mine = message.sender_id == viewer_id
    return MessageOut(
        id=message.id,
        conversation_id=message.conversation_id,
        seq=message.seq,
        sender_id=message.sender_id,
        is_mine=mine,
        body=message.body,
        created_at=message.created_at,
        client_message_id=message.client_message_id if mine else None,
    )


async def list_messages(
    db: AsyncSession,
    viewer: User,
    conversation_id: uuid.UUID,
    *,
    before_seq: int | None,
    after_seq: int | None,
    limit: int,
) -> CursorPage[MessageOut]:
    """Always oldest first within the page.

    * neither cursor: the latest ``limit`` messages (``has_more``: older ones exist);
    * ``before_seq``: the ``limit`` messages just before it (to load history);
    * ``after_seq``: the first ``limit`` messages after it (to sync; repeat while ``has_more``).

    ``next_cursor`` is the seq to pass to continue in the same direction.
    """
    if before_seq is not None and after_seq is not None:
        raise BadRequestError("Use before_seq or after_seq, not both.", code="invalid_cursor")
    await _participant_row(db, viewer.id, conversation_id)
    stmt = select(Message).where(Message.conversation_id == conversation_id)
    if after_seq is not None:
        stmt = stmt.where(Message.seq > after_seq).order_by(Message.seq.asc())
    else:
        if before_seq is not None:
            stmt = stmt.where(Message.seq < before_seq)
        stmt = stmt.order_by(Message.seq.desc())
    rows = list((await db.execute(stmt.limit(limit + 1))).scalars())
    has_more = len(rows) > limit
    rows = rows[:limit]
    if after_seq is None:
        rows.reverse()
    # The edge to continue from: newest when syncing forward, oldest when paging back.
    cursor_row = (rows[-1] if after_seq is not None else rows[0]) if rows else None
    return CursorPage[MessageOut](
        items=[_out(m, viewer.id) for m in rows],
        next_cursor=str(cursor_row.seq) if has_more and cursor_row is not None else None,
        has_more=has_more,
    )


async def _sent_with_client_id(
    db: AsyncSession, conversation_id: uuid.UUID, sender_id: uuid.UUID, client_id: uuid.UUID
) -> Message | None:
    return (
        await db.execute(
            select(Message).where(
                Message.conversation_id == conversation_id,
                Message.sender_id == sender_id,
                Message.client_message_id == client_id,
            )
        )
    ).scalar_one_or_none()


def _replay(existing: Message, data: MessageCreate, sender_id: uuid.UUID) -> MessageOut:
    if existing.body != data.body:
        raise ConflictError(
            "This message ID was already used for a different message.",
            code="client_message_id_reused",
        )
    return _out(existing, sender_id)


async def send_message(
    db: AsyncSession, sender: User, conversation_id: uuid.UUID, data: MessageCreate
) -> tuple[MessageOut, bool]:
    """Store a message and notify the other member. Returns ``(message, created)``; a retry
    with the same ``client_message_id`` returns the stored message with ``created = False``."""
    conversation, _ = await _participant_row(db, sender.id, conversation_id)
    if existing := await _sent_with_client_id(
        db, conversation.id, sender.id, data.client_message_id
    ):
        return _replay(existing, data, sender.id), False
    await rate_limit.check("message_burst_user", sender.id)
    await rate_limit.check("message_user", sender.id)

    other_id = other_participant(conversation.direct_key, sender.id)
    await lock_pair(db, sender.id, other_id)  # vs. a concurrent block (and duplicate sends)
    # A concurrent retry of this message may have committed while we waited for the lock.
    if existing := await _sent_with_client_id(
        db, conversation.id, sender.id, data.client_message_id
    ):
        return _replay(existing, data, sender.id), False
    low, high = ordered_pair(sender.id, other_id)
    # KEY SHARE on the connection: a concurrent removal (DELETE) waits until this commits.
    await db.execute(
        select(Connection.id)
        .where(Connection.user_a_id == low, Connection.user_b_id == high)
        .with_for_update(read=True, key_share=True)
    )
    reason = _reason(
        (await _partners(db, sender.id, [other_id]))[other_id], viewer_restricted=False
    )
    if reason is not None:
        raise _send_denied(reason)

    try:
        async with db.begin_nested():
            # The row lock taken here serializes senders, so seq follows commit order.
            seq = (
                await db.execute(
                    update(Conversation)
                    .where(Conversation.id == conversation.id)
                    .values(
                        last_message_seq=Conversation.last_message_seq + 1,
                        last_message_at=func.greatest(Conversation.last_message_at, func.now()),
                        updated_at=func.now(),
                    )
                    .returning(Conversation.last_message_seq)
                    .execution_options(synchronize_session=False)
                )
            ).scalar_one()
            message = Message(
                conversation_id=conversation.id,
                seq=seq,
                sender_id=sender.id,
                body=data.body,
                client_message_id=data.client_message_id,
            )
            db.add(message)
            await db.flush()
    except IntegrityError as exc:
        # Backstop for a duplicate the lock didn't serialize (the unique client id), or a
        # participant row that vanished (account deleted mid-request).
        if existing := await _sent_with_client_id(
            db, conversation.id, sender.id, data.client_message_id
        ):
            return _replay(existing, data, sender.id), False
        raise NotFoundError(CONVERSATION_NOT_FOUND) from exc
    await db.refresh(message)

    names = dict(
        (
            await db.execute(
                select(StudentProfile.user_id, StudentProfile.display_name).where(
                    StudentProfile.user_id.in_([sender.id, other_id])
                )
            )
        ).all()
    )
    await notify_new_message(
        db,
        recipient_id=other_id,
        sender_id=sender.id,
        conversation_id=conversation.id,
        email=new_message_email(
            names.get(other_id, ""),
            names.get(sender.id, "A UniBridge member"),
            str(conversation.id),
        ),
    )
    return _out(message, sender.id), True


async def mark_read(
    db: AsyncSession, viewer: User, conversation_id: uuid.UUID, up_to_seq: int
) -> ReadState:
    """Move *your own* read position forward (never back, never past the last message). Once
    nothing is unread, the conversation's message notification is marked read too."""
    new_seq = (
        await db.execute(
            update(Me)
            .where(
                Me.conversation_id == conversation_id,
                Me.user_id == viewer.id,
                Conversation.id == Me.conversation_id,
            )
            .values(
                last_read_seq=func.greatest(
                    Me.last_read_seq, func.least(up_to_seq, Conversation.last_message_seq)
                )
            )
            .returning(Me.last_read_seq)
            .execution_options(synchronize_session=False)
        )
    ).scalar_one_or_none()
    if new_seq is None:
        raise NotFoundError(CONVERSATION_NOT_FOUND)
    unread = (await _unread_counts(db, viewer.id, [conversation_id])).get(conversation_id, 0)
    if unread == 0:
        await mark_conversation_notifications_read(
            db, user_id=viewer.id, conversation_id=conversation_id
        )
    return ReadState(last_read_seq=int(new_seq), unread_count=unread)


# --- Reports ----------------------------------------------------------------------------------


async def message_report_evidence(
    db: AsyncSession,
    reporter_id: uuid.UUID,
    conversation_id: uuid.UUID,
    message_ids: list[uuid.UUID],
) -> tuple[uuid.UUID, dict[str, object]]:
    """``(reported member, evidence)`` for a report about messages: only a participant can
    report, only messages the *other* member sent, and only the messages chosen. The snapshot
    keeps exactly those messages, so later account deletion or blocking can't erase it."""
    conversation, _ = await _participant_row(db, reporter_id, conversation_id)
    other_id = other_participant(conversation.direct_key, reporter_id)
    messages = list(
        (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conversation.id, Message.id.in_(message_ids))
                .order_by(Message.seq)
            )
        ).scalars()
    )
    if len(messages) != len(set(message_ids)) or any(m.sender_id != other_id for m in messages):
        raise BadRequestError(
            "You can only report messages the other member sent in this conversation.",
            code="invalid_messages",
        )
    name = (
        await db.execute(
            select(StudentProfile.display_name).where(StudentProfile.user_id == other_id)
        )
    ).scalar_one_or_none()
    evidence: dict[str, object] = {
        "kind": "messages",
        "conversation_id": str(conversation.id),
        "reported_member": {"display_name": name},
        "messages": [
            {
                "id": str(m.id),
                "seq": m.seq,
                "body": m.body,
                "sent_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
        "captured_at": datetime.now(UTC).isoformat(),
    }
    return other_id, evidence
