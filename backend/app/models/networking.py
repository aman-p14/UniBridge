"""Connection requests, connections, direct conversations and messages.

Message ordering uses a per-conversation sequence (``messages.seq``), allocated by
``UPDATE conversations SET last_message_seq = last_message_seq + 1 ... RETURNING`` inside the
send transaction. The row lock serializes senders until commit, so seq order equals commit
order. Sync cursors and unread counts use seq, never timestamps (timestamps are assigned at
transaction start and can commit out of order).

Database guarantees for direct messages (migration 0004): one conversation per unordered pair
(``direct_key`` is the ordered pair, unique, and must name two different members in order);
a message's sender must be a participant of its conversation (composite foreign key); bodies
can't be blank; one message per (conversation, sender, ``client_message_id``) for idempotent
retries.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ConnectionReason, ConnectionRequestStatus, ConversationKind
from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import enum_column


class ConnectionRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One request between two members and, after acceptance, the history of that connection.

    Lifecycle (``ConnectionRequestStatus``): pending -> accepted | declined | canceled, and
    accepted -> removed when either member removes the connection (``removed_at`` /
    ``removed_by_id``). Rows are never deleted by these transitions, so cool-downs and the
    pair's history survive; the live connection itself is the ``connections`` row.
    """

    __tablename__ = "connection_requests"
    __table_args__ = (
        sa.CheckConstraint("sender_id <> recipient_id", name="not_self"),
        sa.CheckConstraint("(status = 'removed') = (removed_at IS NOT NULL)", name="removed_state"),
        sa.CheckConstraint(
            "removed_by_id IS NULL OR removed_by_id IN (sender_id, recipient_id)",
            name="removed_by_party",
        ),
        # At most one *pending* request per pair, in either direction (DB-enforced).
        sa.Index(
            "uq_connection_requests_pending_pair",
            "pair_low_id",
            "pair_high_id",
            unique=True,
            postgresql_where=sa.text("status = 'pending'"),
        ),
        # Cool-down lookups (recent declined/canceled requests for a pair).
        sa.Index(
            "ix_connection_requests_pair_created", "pair_low_id", "pair_high_id", "created_at"
        ),
        sa.Index("ix_connection_requests_recipient_status", "recipient_id", "status", "created_at"),
        sa.Index("ix_connection_requests_sender_status", "sender_id", "status", "created_at"),
    )

    sender_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    recipient_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    pair_low_id: Mapped[uuid.UUID] = mapped_column(
        sa.Computed("LEAST(sender_id, recipient_id)", persisted=True)
    )
    pair_high_id: Mapped[uuid.UUID] = mapped_column(
        sa.Computed("GREATEST(sender_id, recipient_id)", persisted=True)
    )
    status: Mapped[ConnectionRequestStatus] = mapped_column(
        enum_column(ConnectionRequestStatus, "connection_request_status"),
        default=ConnectionRequestStatus.PENDING,
        server_default=ConnectionRequestStatus.PENDING,
    )
    reason: Mapped[ConnectionReason] = mapped_column(
        enum_column(ConnectionReason, "connection_reason")
    )
    message: Mapped[str] = mapped_column(sa.String(500))
    question: Mapped[str | None] = mapped_column(sa.String(500))
    university_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("universities.id", ondelete="SET NULL"), index=True
    )
    responded_at: Mapped[datetime | None]
    removed_at: Mapped[datetime | None]
    removed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )


class Connection(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """An accepted connection. Stored once per pair with user_a_id < user_b_id."""

    __tablename__ = "connections"
    __table_args__ = (
        sa.CheckConstraint("user_a_id < user_b_id", name="ordered_pair"),
        sa.UniqueConstraint("user_a_id", "user_b_id"),
    )

    user_a_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    user_b_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("connection_requests.id", ondelete="SET NULL"), index=True
    )


# Longest message body accepted (the API validates the same limit before the database does).
MESSAGE_MAX_LENGTH = 4000


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        sa.Index("ix_conversations_last_message_at", "last_message_at", "id"),
        # "<lower uuid>:<higher uuid>": two different members, in order (no self-conversation,
        # no second spelling of the same pair).
        sa.CheckConstraint(
            "kind <> 'direct' OR (direct_key IS NOT NULL AND "
            "split_part(direct_key, ':', 1)::uuid < split_part(direct_key, ':', 2)::uuid)",
            name="direct_pair",
        ),
        sa.CheckConstraint("last_message_seq >= 0", name="last_message_seq_nonnegative"),
    )

    kind: Mapped[ConversationKind] = mapped_column(
        enum_column(ConversationKind, "conversation_kind"),
        default=ConversationKind.DIRECT,
        server_default=ConversationKind.DIRECT,
    )
    # "<lower uuid>:<higher uuid>" for direct conversations: one DM thread per pair.
    direct_key: Mapped[str | None] = mapped_column(sa.String(80), unique=True)
    # Initialized to the open time, so list ordering never sees NULLs.
    last_message_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    last_message_seq: Mapped[int] = mapped_column(sa.BigInteger, default=0, server_default="0")


class ConversationParticipant(Base):
    __tablename__ = "conversation_participants"
    __table_args__ = (sa.CheckConstraint("last_read_seq >= 0", name="last_read_seq_nonnegative"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    # Monotonic: GREATEST(last_read_seq, LEAST(:seq, conversations.last_message_seq)).
    last_read_seq: Mapped[int] = mapped_column(sa.BigInteger, default=0, server_default="0")
    joined_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())


class Message(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        sa.UniqueConstraint("conversation_id", "seq"),
        # Idempotent retries: one client_message_id per sender per conversation (NULLs distinct).
        sa.UniqueConstraint("conversation_id", "sender_id", "client_message_id"),
        # Only a participant can be the sender. When the sender's account is deleted (their
        # participant row cascades), the message stays with sender_id = NULL.
        sa.ForeignKeyConstraint(
            ["conversation_id", "sender_id"],
            ["conversation_participants.conversation_id", "conversation_participants.user_id"],
            ondelete="SET NULL (sender_id)",
        ),
        sa.CheckConstraint("body ~ '[^[:space:]]'", name="body_not_blank"),
        sa.CheckConstraint("seq > 0", name="seq_positive"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("conversations.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(sa.BigInteger)
    sender_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    body: Mapped[str] = mapped_column(sa.String(MESSAGE_MAX_LENGTH))
    client_message_id: Mapped[uuid.UUID | None]
    edited_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]


class ConversationFeedback(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Voluntary "was this conversation useful?" feedback, keyed by the accepted request so a
    pair that reconnects later can rate the new connection. Defines a meaningful connection:
    an accepted request + a message from each participant + at least one ``is_useful``."""

    __tablename__ = "conversation_feedback"
    __table_args__ = (sa.UniqueConstraint("request_id", "user_id"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("connection_requests.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    is_useful: Mapped[bool]
