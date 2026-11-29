"""Membership (university affiliation) shapes shared by /auth/me, profiles and memberships."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from app.core.enums import (
    MembershipRelationship,
    VerificationDetail,
    VerificationStateReason,
    VerificationStatus,
)
from app.schemas.common import APIModel
from app.schemas.refs import MajorRef, UniversityRef


class MembershipOut(APIModel):
    """The owner's full view of one of their memberships."""

    id: uuid.UUID
    university: UniversityRef
    relationship: MembershipRelationship
    is_primary: bool
    major: MajorRef | None = None
    minor: MajorRef | None = None
    start_year: int | None = None
    graduation_year: int | None = None
    is_transfer: bool = False
    transferred_from: UniversityRef | None = None
    is_public: bool = True
    verification_status: VerificationStatus
    verified_at: datetime | None = None
    verified_domain: str | None = None
    verification_expires_at: datetime | None = None
    # D4c (owner only): why the claim is or isn't trusted. ``verification_status`` keeps its
    # three values for compatibility; these say "paused", "being reviewed", "verify again".
    verification_detail: VerificationDetail = VerificationDetail.UNVERIFIED
    verification_detail_reason: VerificationStateReason | None = None
    verification_scope: Literal["institution", "shared"] | None = None
    shared_group_name: str | None = None
    # D4d: for an ``extended`` claim, when its historical alumni standing ends.
    verification_extended_until: datetime | None = None
    created_at: datetime
    updated_at: datetime
