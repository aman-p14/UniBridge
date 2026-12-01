"""Membership write shapes and institutional email verification.

The owner's read shape (``MembershipOut``) lives in ``app.schemas.membership`` because
``/auth/me`` and profiles share it.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.core.enums import MembershipRelationship
from app.schemas.common import APIModel

Year = Annotated[int, Field(ge=1950, le=2100)]


def _strip_whitespace(value: Any) -> Any:
    return re.sub(r"\s+", "", value) if isinstance(value, str) else value


VerificationCode = Annotated[
    str, BeforeValidator(_strip_whitespace), StringConstraints(pattern=r"^\d{6}$")
]
VerificationToken = Annotated[
    str, StringConstraints(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
]


class MembershipCreate(APIModel):
    """Add a relationship with a university.

    The first membership becomes primary automatically. ``is_public`` defaults to true only for
    an enrolled or alumni primary membership (pre-enrollment interest stays private).
    """

    university_id: uuid.UUID
    relationship: MembershipRelationship
    major_id: uuid.UUID | None = None
    minor_id: uuid.UUID | None = None
    start_year: Year | None = None
    graduation_year: Year | None = None
    is_transfer: bool = False
    transferred_from_university_id: uuid.UUID | None = None
    is_public: bool | None = None
    is_primary: bool | None = None


_NON_NULLABLE_UPDATE_FIELDS = ("relationship", "is_transfer", "is_public", "is_primary")


class MembershipUpdate(APIModel):
    """Partial update. Omitted fields are unchanged; ``null`` clears an optional field.

    ``university_id`` is immutable (verification evidence is tied to it), so it is rejected.
    Changing the relationship keeps verification evidence.
    """

    model_config = ConfigDict(extra="forbid")

    relationship: MembershipRelationship | None = None
    major_id: uuid.UUID | None = None
    minor_id: uuid.UUID | None = None
    start_year: Year | None = None
    graduation_year: Year | None = None
    is_transfer: bool | None = None
    transferred_from_university_id: uuid.UUID | None = None
    is_public: bool | None = None
    is_primary: bool | None = None

    @model_validator(mode="after")
    def _reject_nulls(self) -> MembershipUpdate:
        for name in _NON_NULLABLE_UPDATE_FIELDS:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be empty.")
        return self


class VerificationEmailRequest(APIModel):
    email: Annotated[str, StringConstraints(min_length=3, max_length=320)]


class VerificationStarted(APIModel):
    verification_id: uuid.UUID
    masked_email: str
    expires_at: datetime


class VerificationDelivery(APIModel):
    """Where the code email is (D4e-5). Deliberately coarse: ``undeliverable`` covers a rejected
    address, a bounce, a complaint and a suppressed address alike (never which one);
    ``not_sent`` is our side (outage, deadline); ``closed``: this code was replaced or used."""

    status: Literal["sending", "delayed", "sent", "undeliverable", "not_sent", "closed"]


class VerificationConfirm(APIModel):
    """Either the emailed link ``token``, or ``verification_id`` plus the 6-digit ``code``."""

    token: VerificationToken | None = None
    verification_id: uuid.UUID | None = None
    code: VerificationCode | None = None

    @model_validator(mode="after")
    def _one_method(self) -> VerificationConfirm:
        if self.token is not None:
            if self.verification_id is not None or self.code is not None:
                raise ValueError("Send either the link token or the code, not both.")
        elif self.verification_id is None or self.code is None:
            raise ValueError("Enter the 6-digit code from the verification email.")
        return self


class DomainReviewRequest(APIModel):
    """D4c-1: "please review my school's email domain". The **domain only**: clients extract it
    from an address before sending, and the server refuses anything that still looks like one."""

    university_id: uuid.UUID
    domain: Annotated[str, StringConstraints(min_length=1, max_length=255)]


class DomainReviewReceived(APIModel):
    """The same answer whatever the domain's review state (D4c-4)."""

    status: Literal["received"] = "received"


class VerificationAvailability(APIModel):
    """Whether members can start or confirm a school-email verification right now (D4c-2)."""

    paused: bool
