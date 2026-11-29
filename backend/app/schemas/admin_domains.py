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
    OperatingStatus,
    PublicationStatus,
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
    # Proposed by an import (IPEDS website match) rather than by a staff member.
    proposed_by_import: bool = False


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
    # Found again by a later import after an automatic dismissal (D4-10).
    rediscovered: bool = False
    # Rejected at some point in its history (including automatic dismissals).
    previously_rejected: bool = False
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
    # Send with retire/revoke: refused as stale if the domain, its links or the affected
    # verifications changed after this preview.
    preview_token: str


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


class RetireBody(APIModel):
    reason: Reason
    preview_token: Annotated[str | None, Field(max_length=128)] = None


class RevokeBody(APIModel):
    """Revocation needs the exact domain name typed back and a current impact preview (D4b-2)."""

    reason: Reason
    confirm_domain: Annotated[str, Field(min_length=1, max_length=253)]
    preview_token: Annotated[str, Field(min_length=16, max_length=128)]


class StaffInstitutionOut(APIModel):
    """Staff institution search (D4b-3): includes unpublished drafts, minimal fields."""

    id: uuid.UUID
    name: str
    city: str | None = None
    state: str | None = None
    ipeds_unitid: int | None = None
    publication_status: PublicationStatus
    operating_status: OperatingStatus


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
    # D4c-2: members asked for a domain whose latest record was revoked. Nothing was created; an
    # administrator decides whether to reconsider it (``POST .../reconsider``).
    reconsideration: bool = False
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


class VerificationSwitchOut(APIModel):
    """The school-email verification switch (D4c-2). ``forced``: the environment override is
    holding verification off, whatever the administrators' setting says."""

    paused: bool
    forced: bool
    reason: str | None = None
    changed_at: datetime | None = None
    changed_by_role: str | None = None
    request_id: str | None = None


class VerificationSwitchUpdate(APIModel):
    paused: bool
    reason: Reason
