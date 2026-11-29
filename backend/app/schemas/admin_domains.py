"""Staff domain-review API schemas (D4a). Counts only where people would otherwise be identified:
no schema here carries an email address, and request groups never name a requester (D4-12)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.core.enums import (
    DomainAssociationScope,
    DomainAssociationStatus,
    DomainEventType,
    DomainEvidenceKind,
    DomainRequestDecision,
    EmailDomainSource,
    EmailDomainStatus,
    InstitutionGroupKind,
    MembershipRelationship,
    VerificationRecordState,
    VerificationStateReason,
)
from app.schemas.common import APIModel

Reason = Annotated[str, Field(min_length=3, max_length=1000)]


class EmailDomainSummary(APIModel):
    id: uuid.UUID
    domain: str
    status: EmailDomainStatus
    source: EmailDomainSource
    allow_subdomains: bool
    created_at: datetime
    status_changed_at: datetime | None = None
    links: int
    approved_links: int
    shared: bool
    evidence: int
    qualifying_evidence: int
    has_open_requests: bool
    # Exact only from 3 requests up; 1-2 are reported as "has_open_requests" alone (D4-12).
    open_requests: int | None = None


class DomainLinkOut(APIModel):
    university_id: uuid.UUID
    university_name: str
    university_slug: str
    scope: DomainAssociationScope
    group_id: uuid.UUID | None = None
    group_name: str | None = None
    status: DomainAssociationStatus
    status_reason: str | None = None
    approved_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime


class EvidenceOut(APIModel):
    id: uuid.UUID
    kind: DomainEvidenceKind
    qualifies: bool
    reference: str
    captured_at: datetime
    summary: str | None = None
    university_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    supersedes_id: uuid.UUID | None = None
    superseded: bool
    added_by_id: uuid.UUID | None = None
    created_at: datetime


class DomainEventOut(APIModel):
    id: uuid.UUID
    event: DomainEventType
    university_id: uuid.UUID | None = None
    from_status: str | None = None
    to_status: str | None = None
    reason: str | None = None
    affected_count: int | None = None
    actor_id: uuid.UUID | None = None
    actor_role: str | None = None
    request_id: str | None = None
    created_at: datetime


class EmailDomainDetail(EmailDomainSummary):
    status_reason: str | None = None
    approved_at: datetime | None = None
    retired_at: datetime | None = None
    revoked_at: datetime | None = None
    import_run_id: uuid.UUID | None = None
    dismissed_by_import: bool
    link_details: list[DomainLinkOut]
    evidence_items: list[EvidenceOut]
    events: list[DomainEventOut]
    # Verification records through this domain, by state (counts only, never members).
    verifications: dict[str, int]


class ImpactOut(APIModel):
    """What retiring or revoking would touch (counts only)."""

    domain_id: uuid.UUID
    university_id: uuid.UUID | None = None
    live_verifications: int
    by_institution: dict[str, int]


class DomainCreate(APIModel):
    domain: Annotated[str, Field(min_length=3, max_length=260)]
    university_id: uuid.UUID | None = None


class EvidenceCreate(APIModel):
    kind: DomainEvidenceKind
    reference: Annotated[str, Field(min_length=3, max_length=500)]
    captured_at: datetime
    summary: Annotated[str | None, Field(max_length=2000)] = None
    university_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    supersedes_id: uuid.UUID | None = None


class ReasonBody(APIModel):
    reason: Reason


class SubdomainsBody(APIModel):
    allow: bool


class LinkCreate(APIModel):
    university_id: uuid.UUID
    scope: DomainAssociationScope = DomainAssociationScope.INSTITUTION
    group_id: uuid.UUID | None = None


class RestoreSummary(APIModel):
    restored: int
    needs_fresh_verification: int


class SuspensionSummary(APIModel):
    suspended: int


class DomainRequestGroupOut(APIModel):
    domain: str
    university_id: uuid.UUID
    university_name: str
    email_domain_id: uuid.UUID | None = None
    candidate_status: EmailDomainStatus | None = None
    # Exact only from 3 requests up (D4-12).
    requests: int | None = None
    few_requests: bool
    first_requested_at: datetime
    last_requested_at: datetime


class DomainRequestDecisionIn(APIModel):
    domain: Annotated[str, Field(min_length=3, max_length=253)]
    university_id: uuid.UUID
    accepted: bool
    decision: DomainRequestDecision


class DecisionSummary(APIModel):
    decided: int


class VerificationReviewOut(APIModel):
    record_id: uuid.UUID
    membership_id: uuid.UUID
    user_id: uuid.UUID
    display_name: str | None = None
    university_id: uuid.UUID
    university_name: str
    relationship: MembershipRelationship
    domain: str
    state: VerificationRecordState
    state_reason: VerificationStateReason | None = None
    verified_at: datetime
    expires_at: datetime | None = None


class InstitutionGroupOut(APIModel):
    id: uuid.UUID
    name: str
    kind: InstitutionGroupKind
    suggested_kind: InstitutionGroupKind | None = None
    ipeds_system_code: str | None = None
    members: int


class GroupKindUpdate(APIModel):
    kind: InstitutionGroupKind
    reason: Reason
