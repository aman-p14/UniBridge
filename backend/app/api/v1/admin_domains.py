"""Staff domain review API (D4a): email domains, evidence, institution links, member requests,
the verification review queue and institution groups.

Authorization in three layers (D4-2): the route dependency (``ModeratorUser`` / ``AdminUser`` /
``StepUpAdmin``), the service function (exact role per action) and the database triggers (an
administrator acting role for every trust decision, evidence for every approval). High-impact
trust decisions also need a recent step-up (D4-3). Every write is rate-limited and audited, with
the request id on the domain event (D4a item 7).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.dependencies import AdminUser, DbSession, ModeratorUser, StepUpAdmin
from app.core import rate_limit
from app.core.enums import (
    DomainRequestStatus,
    EmailDomainSource,
    EmailDomainStatus,
    InstitutionGroupKind,
    VerificationRecordState,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.directory import InstitutionGroup
from app.models.domains import EmailDomainEvidence
from app.models.university import University
from app.models.user import User
from app.schemas.admin_domains import (
    DecisionSummary,
    DomainCreate,
    DomainRequestDecisionIn,
    DomainRequestGroupOut,
    EmailDomainDetail,
    EmailDomainSummary,
    EvidenceCreate,
    GroupKindUpdate,
    ImpactOut,
    InstitutionGroupOut,
    LinkCreate,
    ReasonBody,
    RestoreSummary,
    RetireBody,
    RevokeBody,
    StaffInstitutionOut,
    SubdomainsBody,
    SuspensionSummary,
    VerificationReviewOut,
    VerificationSwitchOut,
    VerificationSwitchUpdate,
)
from app.schemas.common import Page
from app.services import admin_domains as views
from app.services import domains, verification_controls
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["admin: email domains"])
Q = Annotated[str | None, Query(max_length=100)]


async def _write_limit(user: User) -> None:
    await rate_limit.check("staff_domain_write", user.id)


async def _university(db: DbSession, university_id: uuid.UUID) -> University:
    university = await db.get(University, university_id)
    if university is None:
        raise NotFoundError("This institution doesn't exist.")
    return university


# --- Email domains --------------------------------------------------------------------------


@router.get(
    "/admin/email-domains", response_model=Page[EmailDomainSummary], summary="List email domains"
)
async def list_email_domains(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    status_: Annotated[EmailDomainStatus | None, Query(alias="status")] = None,
    source: EmailDomainSource | None = None,
    q: Q = None,
    university_id: uuid.UUID | None = None,
    has_requests: bool | None = None,
) -> Page[EmailDomainSummary]:
    return await views.list_domains(
        db,
        params,
        status=status_,
        source=source,
        q=q,
        university_id=university_id,
        has_requests=has_requests,
    )


@router.get(
    "/admin/email-domains/{domain_id:uuid}",
    response_model=EmailDomainDetail,
    summary="Get an email domain",
)
async def get_email_domain(
    domain_id: uuid.UUID, db: DbSession, staff: ModeratorUser
) -> EmailDomainDetail:
    return await views.domain_detail(db, domain_id)


@router.get(
    "/admin/email-domains/{domain_id:uuid}/impact",
    response_model=ImpactOut,
    summary="Preview what revoking would suspend",
)
async def email_domain_impact(
    domain_id: uuid.UUID, db: DbSession, admin: AdminUser, university_id: uuid.UUID | None = None
) -> ImpactOut:
    return await views.impact(db, domain_id, university_id)


@router.post(
    "/admin/email-domains",
    response_model=EmailDomainDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Add a candidate email domain",
)
async def create_email_domain(
    data: DomainCreate, db: DbSession, staff: ModeratorUser
) -> EmailDomainDetail:
    """Adds (or returns the live record of) a ``discovered`` candidate. Never trusted."""
    await _write_limit(staff)
    if data.university_id is not None:
        await _university(db, data.university_id)
    domain = await domains.discover_domain(
        db,
        data.domain,
        source=EmailDomainSource.STAFF,
        university_id=data.university_id,
        actor=staff,
    )
    await db.commit()
    return await views.domain_detail(db, domain.id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/review",
    response_model=EmailDomainDetail,
    summary="Start reviewing a candidate",
)
async def start_domain_review(
    domain_id: uuid.UUID, db: DbSession, staff: ModeratorUser
) -> EmailDomainDetail:
    await _write_limit(staff)
    await domains.start_review(db, await views.get_domain(db, domain_id, lock=True), staff)
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/evidence",
    response_model=EmailDomainDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Add evidence (append-only)",
)
async def add_domain_evidence(
    domain_id: uuid.UUID, data: EvidenceCreate, db: DbSession, staff: ModeratorUser
) -> EmailDomainDetail:
    await _write_limit(staff)
    domain = await views.get_domain(db, domain_id, lock=True)
    if data.university_id is not None and data.group_id is not None:
        raise BadRequestError(
            "Evidence is about an institution or a group, not both.", code="invalid_evidence"
        )
    if data.university_id is not None:
        await _university(db, data.university_id)
    if data.group_id is not None and await db.get(InstitutionGroup, data.group_id) is None:
        raise NotFoundError("This institution group doesn't exist.")
    supersedes = None
    if data.supersedes_id is not None:
        supersedes = await db.get(EmailDomainEvidence, data.supersedes_id)
        if supersedes is None or supersedes.domain_id != domain.id:
            raise NotFoundError("The evidence it corrects isn't on this domain.")
    await domains.add_evidence(
        db,
        domain,
        staff,
        kind=data.kind,
        reference=data.reference,
        captured_at=data.captured_at,
        summary=data.summary,
        university_id=data.university_id,
        group_id=data.group_id,
        supersedes=supersedes,
    )
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/approve",
    response_model=EmailDomainDetail,
    summary="Approve a domain (step-up)",
)
async def approve_email_domain(
    domain_id: uuid.UUID, db: DbSession, admin: StepUpAdmin
) -> EmailDomainDetail:
    await _write_limit(admin)
    await domains.approve_domain(db, await views.get_domain(db, domain_id, lock=True), admin)
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/reject",
    response_model=EmailDomainDetail,
    summary="Reject a domain (step-up)",
)
async def reject_email_domain(
    domain_id: uuid.UUID, data: ReasonBody, db: DbSession, admin: StepUpAdmin
) -> EmailDomainDetail:
    await _write_limit(admin)
    await domains.reject_domain(
        db, await views.get_domain(db, domain_id, lock=True), admin, data.reason
    )
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/reopen",
    response_model=EmailDomainDetail,
    summary="Re-review a rejected domain (step-up)",
)
async def reopen_email_domain(
    domain_id: uuid.UUID, db: DbSession, admin: StepUpAdmin
) -> EmailDomainDetail:
    await _write_limit(admin)
    await domains.reopen_domain(db, await views.get_domain(db, domain_id, lock=True), admin)
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/retire",
    response_model=EmailDomainDetail,
    summary="Retire a domain (step-up)",
)
async def retire_email_domain(
    domain_id: uuid.UUID, data: RetireBody, db: DbSession, admin: StepUpAdmin
) -> EmailDomainDetail:
    await _write_limit(admin)
    domain = await views.get_domain(db, domain_id, lock=True)
    await views.assert_current_preview(db, domain_id, None, data.preview_token)
    await domains.retire_domain(db, domain, admin, data.reason)
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/revoke",
    response_model=SuspensionSummary,
    summary="Revoke a domain (step-up)",
)
async def revoke_email_domain(
    domain_id: uuid.UUID, data: RevokeBody, db: DbSession, admin: StepUpAdmin
) -> SuspensionSummary:
    """Suspends every verification made through it, in the same transaction. Needs the exact
    domain name typed back and a current impact preview (D4b-2); the server checks both."""
    await _write_limit(admin)
    domain = await views.get_domain(db, domain_id, lock=True)
    views.assert_confirmed(domain, data.confirm_domain)
    await views.assert_current_preview(db, domain_id, None, data.preview_token)
    suspended = await domains.revoke_domain(db, domain, admin, data.reason)
    await db.commit()
    return SuspensionSummary(suspended=suspended)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/subdomains",
    response_model=EmailDomainDetail,
    summary="Set subdomain policy (step-up)",
)
async def set_domain_subdomains(
    domain_id: uuid.UUID, data: SubdomainsBody, db: DbSession, admin: StepUpAdmin
) -> EmailDomainDetail:
    await _write_limit(admin)
    await domains.set_subdomains(
        db, await views.get_domain(db, domain_id, lock=True), admin, allow=data.allow
    )
    await db.commit()
    return await views.domain_detail(db, domain_id)


# --- Institution links -------------------------------------------------------------------------


@router.post(
    "/admin/email-domains/{domain_id:uuid}/links",
    response_model=EmailDomainDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Propose a link to an institution",
)
async def propose_domain_link(
    domain_id: uuid.UUID, data: LinkCreate, db: DbSession, staff: ModeratorUser
) -> EmailDomainDetail:
    await _write_limit(staff)
    domain = await views.get_domain(db, domain_id, lock=True)
    await _university(db, data.university_id)
    if data.group_id is not None and await db.get(InstitutionGroup, data.group_id) is None:
        raise NotFoundError("This institution group doesn't exist.")
    await domains.propose_association(
        db, domain, data.university_id, scope=data.scope, group_id=data.group_id, actor=staff
    )
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/links/{university_id:uuid}/approve",
    response_model=RestoreSummary,
    summary="Approve a link (step-up)",
)
async def approve_domain_link(
    domain_id: uuid.UUID, university_id: uuid.UUID, db: DbSession, admin: StepUpAdmin
) -> RestoreSummary:
    """Needs evidence about this institution (or its group). Restores eligible historical
    verifications (D2-3) and reports how many need a fresh verification."""
    await _write_limit(admin)
    restored, fresh = await domains.approve_association(
        db, await views.get_domain(db, domain_id, lock=True), university_id, admin
    )
    await db.commit()
    return RestoreSummary(restored=restored, needs_fresh_verification=fresh)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/links/{university_id:uuid}/remove",
    response_model=EmailDomainDetail,
    summary="End a link normally (step-up)",
)
async def remove_domain_link(
    domain_id: uuid.UUID,
    university_id: uuid.UUID,
    data: ReasonBody,
    db: DbSession,
    admin: StepUpAdmin,
) -> EmailDomainDetail:
    await _write_limit(admin)
    await domains.remove_association(
        db, await views.get_domain(db, domain_id, lock=True), university_id, admin, data.reason
    )
    await db.commit()
    return await views.domain_detail(db, domain_id)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/links/{university_id:uuid}/revoke",
    response_model=SuspensionSummary,
    summary="Revoke a wrong link (step-up)",
)
async def revoke_domain_link(
    domain_id: uuid.UUID,
    university_id: uuid.UUID,
    data: RevokeBody,
    db: DbSession,
    admin: StepUpAdmin,
) -> SuspensionSummary:
    await _write_limit(admin)
    domain = await views.get_domain(db, domain_id, lock=True)
    views.assert_confirmed(domain, data.confirm_domain)
    await views.assert_current_preview(db, domain_id, university_id, data.preview_token)
    suspended = await domains.revoke_association(db, domain, university_id, admin, data.reason)
    await db.commit()
    return SuspensionSummary(suspended=suspended)


@router.post(
    "/admin/email-domains/{domain_id:uuid}/reconsider",
    response_model=EmailDomainDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Reconsider a revoked domain as a new record",
)
async def reconsider_email_domain(
    domain_id: uuid.UUID, data: ReasonBody, db: DbSession, admin: StepUpAdmin
) -> EmailDomainDetail:
    """D4c-2. Administrators only, after step-up, with a reason. Creates a new record under
    review (no evidence, no approved link) and keeps the revoked record and its history. Approval
    needs fresh qualifying evidence; suspended verifications are never restored by this."""
    await _write_limit(admin)
    revoked = await views.get_domain(db, domain_id, lock=True)
    domain = await domains.reconsider_domain(db, revoked, admin, data.reason)
    await db.commit()
    return await views.domain_detail(db, domain.id)


# --- Staff institution search (D4b-3) -----------------------------------------------------------


@router.get(
    "/admin/institutions",
    response_model=Page[StaffInstitutionOut],
    summary="Find institutions, including unpublished drafts (staff)",
)
async def search_staff_institutions(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    q: Q = None,
    include_drafts: bool = True,
) -> Page[StaffInstitutionOut]:
    """For linking domains to imported records before publication. The public directory never
    lists drafts; this staff-only search does, with minimal fields."""
    return await views.search_institutions(db, params, q=q, include_drafts=include_drafts)


# --- Member requests (aggregated, D4-12) ---------------------------------------------------------


@router.get(
    "/admin/domain-requests",
    response_model=Page[DomainRequestGroupOut],
    summary="Domain requests by domain and institution",
)
async def list_domain_requests(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    status_: Annotated[DomainRequestStatus, Query(alias="status")] = DomainRequestStatus.OPEN,
    q: Q = None,
    university_id: uuid.UUID | None = None,
) -> Page[DomainRequestGroupOut]:
    return await views.list_request_groups(
        db, params, status=status_, q=q, university_id=university_id
    )


@router.post(
    "/admin/domain-requests/decide",
    response_model=DecisionSummary,
    summary="Decide the requests for a domain and institution",
)
async def decide_domain_requests(
    data: DomainRequestDecisionIn, db: DbSession, staff: ModeratorUser
) -> DecisionSummary:
    await _write_limit(staff)
    decided = await views.decide_request_group(
        db,
        staff,
        domain=data.domain,
        university_id=data.university_id,
        accepted=data.accepted,
        decision=data.decision,
    )
    await db.commit()
    return DecisionSummary(decided=decided)


# --- Verification review queue ---------------------------------------------------------------


@router.get(
    "/admin/verification-reviews",
    response_model=Page[VerificationReviewOut],
    summary="Suspended or pending verifications",
)
async def list_verification_reviews(
    db: DbSession,
    admin: AdminUser,
    params: PageParamsDep,
    state: VerificationRecordState = VerificationRecordState.SUSPENDED,
    restorable: bool = False,
) -> Page[VerificationReviewOut]:
    """``restorable`` (D4d-6): only those whose domain and link are approved again. Each restore
    is still an individual, audited decision."""
    return await views.list_verification_reviews(db, params, state=state, restorable=restorable)


@router.post(
    "/admin/verification-reviews/{record_id:uuid}/restore",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Restore a suspended verification (step-up)",
)
async def restore_verification_record(
    record_id: uuid.UUID, db: DbSession, admin: StepUpAdmin
) -> None:
    await _write_limit(admin)
    await domains.restore_verification(
        db, await views.get_verification_record(db, record_id), admin
    )
    await db.commit()


@router.post(
    "/admin/verification-reviews/{record_id:uuid}/clear",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear a suspended or pending verification (step-up)",
)
async def clear_verification_record(
    record_id: uuid.UUID, data: ReasonBody, db: DbSession, admin: StepUpAdmin
) -> None:
    await _write_limit(admin)
    await domains.clear_verification(
        db, await views.get_verification_record(db, record_id), admin, data.reason
    )
    await db.commit()


# --- Institution groups ----------------------------------------------------------------------


@router.get(
    "/admin/institution-groups",
    response_model=Page[InstitutionGroupOut],
    summary="IPEDS organizations",
)
async def list_institution_groups(
    db: DbSession,
    staff: ModeratorUser,
    params: PageParamsDep,
    suggested: InstitutionGroupKind | None = None,
    kind: InstitutionGroupKind | None = None,
    q: Q = None,
) -> Page[InstitutionGroupOut]:
    return await views.list_groups(db, params, suggested=suggested, kind=kind, q=q)


@router.patch(
    "/admin/institution-groups/{group_id:uuid}",
    response_model=InstitutionGroupOut,
    summary="Classify an organization",
)
async def classify_institution_group(
    group_id: uuid.UUID, data: GroupKindUpdate, db: DbSession, admin: StepUpAdmin
) -> InstitutionGroupOut:
    await _write_limit(admin)
    out = await views.classify_group(db, admin, group_id, kind=data.kind, reason=data.reason)
    await db.commit()
    return out


# --- Verification switch (D4c-2) ---------------------------------------------------------------


@router.get(
    "/admin/verification-switch",
    response_model=VerificationSwitchOut,
    summary="Whether new school-email verifications are stopped",
)
async def get_verification_switch(db: DbSession, admin: AdminUser) -> VerificationSwitchOut:
    state = await verification_controls.current_state(db)
    return VerificationSwitchOut(**vars(state))


@router.post(
    "/admin/verification-switch",
    response_model=VerificationSwitchOut,
    summary="Stop or resume new school-email verifications",
)
async def set_verification_switch(
    data: VerificationSwitchUpdate, db: DbSession, admin: StepUpAdmin
) -> VerificationSwitchOut:
    """Administrators only, after step-up. Stops new code requests and confirmations of pending
    codes; never touches existing verifications or staff review, revocation and suspension."""
    await _write_limit(admin)
    state = await verification_controls.set_paused(
        db, admin, paused=data.paused, reason=data.reason
    )
    await db.commit()
    return VerificationSwitchOut(**vars(state))
