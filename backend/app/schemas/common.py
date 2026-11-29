"""Shared API schemas: pagination envelopes, member representations, errors, input types."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

from app.core.enums import MembershipRelationship
from app.core.text import check_identity_text, clean_single_line, clean_text


class APIModel(BaseModel):
    """Base for every response/request schema."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Reusable input types -----------------------------------------------------------------
# Lengths mirror the database columns. Use these for every user-provided string, e.g.
#   QuestionTitle = SingleLine(200, min_length=10)
#   class QuestionCreate(APIModel): title: QuestionTitle


def SingleLine(max_length: int, min_length: int = 1) -> Any:  # noqa: N802 - type factory
    """Single-line text: control/invisible characters stripped, whitespace collapsed."""
    return Annotated[
        str,
        AfterValidator(clean_single_line),
        StringConstraints(min_length=min_length, max_length=max_length),
    ]


def MultiLine(max_length: int, min_length: int = 1) -> Any:  # noqa: N802 - type factory
    """Multi-line text: control/invisible characters stripped (newlines kept), trimmed."""
    return Annotated[
        str,
        AfterValidator(clean_text),
        StringConstraints(min_length=min_length, max_length=max_length),
    ]


def _display_name(value: str) -> str:
    return check_identity_text(value)


def _headline(value: str) -> str:
    return check_identity_text(value, headline=True)


DisplayName = Annotated[
    str, AfterValidator(_display_name), StringConstraints(min_length=1, max_length=60)
]
Headline = Annotated[str, AfterValidator(_headline), StringConstraints(max_length=120)]


def _https_only(url: HttpUrl) -> HttpUrl:
    if url.scheme != "https" or url.username or url.password:
        raise ValueError("Use an https:// link without a username or password.")
    return url


SafeUrl = Annotated[HttpUrl, AfterValidator(_https_only)]
"""https-only URL without credentials (≤ 2048 chars). Render with rel="nofollow noopener ugc"."""


# --- Errors & pagination -----------------------------------------------------------------


class ErrorDetail(APIModel):
    code: str
    message: str
    details: Any = None
    request_id: str | None = None


class ErrorResponse(APIModel):
    error: ErrorDetail


class Page[T](APIModel):
    """Offset pagination envelope for directory/search lists."""

    items: list[T]
    total: int
    limit: int
    offset: int


class CursorPage[T](APIModel):
    """Cursor pagination envelope for live feeds (messages, conversations, notifications)."""

    items: list[T]
    next_cursor: str | None = None
    has_more: bool = False


# --- Member representations --------------------------------------------------------------


class AffiliationBadge(APIModel):
    """A member's *public* relationship with one university, with verification evidence.

    ``verified`` means the member confirmed access to an address at ``verified_domain`` on
    ``verified_at`` (for alumni, a past verification still counts; ``verification_current``
    says whether it is still within its validity window). Unverified relationships are
    self-reported. Verification is never an endorsement by the university.
    """

    university_id: uuid.UUID
    university_name: str
    university_short_name: str | None
    university_slug: str
    relationship: MembershipRelationship
    major_name: str | None = None
    graduation_year: int | None = None
    is_transfer: bool = False
    verified: bool = False
    verification_current: bool = False
    verified_domain: str | None = None
    verified_at: datetime | None = None
    # D4c-3, trusted claims only: "shared" = a district- or system-wide domain, which proves the
    # mailbox, not enrollment at this campus. The group is named only from authoritative data.
    verification_scope: Literal["institution", "shared"] | None = None
    shared_group_name: str | None = None
    # D4d-3: "current" = mailbox control now; "historical" = an alum's past verification, shown
    # with its date (it doesn't show current mailbox control, enrollment, graduation or a campus).
    verification_basis: Literal["current", "historical"] | None = None


class UserSummary(APIModel):
    """Minimal, privacy-safe representation of a member for authenticated surfaces.

    ``masked`` = the member is unavailable to this viewer (blocked, suspended or hidden); render
    the placeholder name without a profile link.
    """

    id: uuid.UUID
    display_name: str
    headline: str | None = None
    is_demo: bool = False
    masked: bool = False
    affiliation: AffiliationBadge | None = None


class PublicAuthor(APIModel):
    """Author of public Q&A content. ``id`` is present only when the viewer may open the
    profile (never for anonymous viewers). ``academic_context`` only with per-post consent."""

    id: uuid.UUID | None = None
    display_name: str
    headline: str | None = None
    is_demo: bool = False
    masked: bool = False
    profile_visible: bool = False
    academic_context: AffiliationBadge | None = None


class IdList(APIModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
