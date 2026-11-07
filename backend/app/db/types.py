"""Column type helpers shared by all models."""

from __future__ import annotations

import os
import time
import uuid
from enum import StrEnum

import sqlalchemy as sa


def uuid7() -> uuid.UUID:
    """Time-ordered UUID (RFC 9562 version 7): 48-bit Unix ms timestamp + 74 random bits.

    Time ordering keeps B-tree inserts mostly sequential, which avoids the index bloat of
    random UUIDv4 primary keys while keeping IDs unguessable enough for public use.
    """
    unix_ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")
    value = (unix_ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76  # version 7
    value |= ((rand >> 62) & 0xFFF) << 64  # rand_a (12 bits)
    value |= 0b10 << 62  # RFC 4122 variant
    value |= rand & ((1 << 62) - 1)  # rand_b (62 bits)
    return uuid.UUID(int=value)


def enum_column(enum_cls: type[StrEnum], name: str, length: int = 40) -> sa.Enum:
    """Store a StrEnum as VARCHAR with a named CHECK constraint (no native PG enum).

    Values (not member names) are persisted, so ``UserRole.ADMIN`` is stored as ``'admin'``.
    Adding a value later = a migration that recreates the CHECK constraint.
    """
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


def enum_array_check(
    column: str, enum_cls: type[StrEnum], name: str | None = None
) -> sa.CheckConstraint:
    """CHECK that a VARCHAR[] column only contains values of ``enum_cls``.

    (SQLAlchemy cannot emit CHECKs for ARRAY of non-native enums, so we write it explicitly.
    Values come from our own enums, never from user input.)
    """
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return sa.CheckConstraint(
        f"{column} <@ ARRAY[{values}]::varchar[]", name=name or f"{column}_valid"
    )
