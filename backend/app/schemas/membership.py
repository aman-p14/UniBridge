"""Membership (university affiliation) shapes shared by /auth/me, profiles and memberships."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.core.enums import MembershipRelationship, VerificationStatus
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
    created_at: datetime
    updated_at: datetime
