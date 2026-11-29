"""Staff views of email domains, requests, verification reviews and institution groups (D4a).

Reads only, plus two staff decisions that change no trust: deciding a group of domain requests
(moderators) and classifying an institution group (administrators). Every trust decision goes
through ``app.services.domains``, whose service checks and database triggers apply.

Privacy (D4-12): request groups are aggregated by domain and institution, counts of 1-2 are
shown only as "few", and nothing here returns a requester's identity or any email address.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import String, cast, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.enums import (
    DomainAssociationScope,
    DomainAssociationStatus,
    DomainRequestDecision,
    DomainRequestStatus,
    EmailDomainSource,
    EmailDomainStatus,
    InstitutionGroupKind,
    UserRole,
    VerificationRecordState,
)
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models.directory import InstitutionGroup
from app.models.domains import (
    DomainRequest,
    EmailDomain,
    EmailDomainEvent,
    EmailDomainEvidence,
    EmailDomainInstitution,
)
from app.models.membership import MembershipVerification, UniversityMembership
from app.models.profile import StudentProfile
from app.models.university import University
from app.models.user import User
from app.schemas.admin_domains import (
    DomainEventOut,
    DomainLinkOut,
    DomainRequestGroupOut,
    EmailDomainDetail,
    EmailDomainSummary,
    EvidenceOut,
    ImpactOut,
    InstitutionGroupOut,
    VerificationReviewOut,
)
from app.schemas.common import Page
from app.services.audit import record_audit
from app.services.universities import contains_pattern
from app.utilities.pagination import PageParams, paginate_rows

FEW = 3  # request counts below this are shown only as "few" (D4-12)


class DomainNotFoundError(NotFoundError):
    message = "This email domain doesn't exist."


def _banded(count: int) -> int | None:
    return count if count >= FEW else None


def _summary_columns():  # type: ignore[no-untyped-def]
    links = (
        select(func.count())
        .where(EmailDomainInstitution.domain_id == EmailDomain.id)
        .scalar_subquery()
    )
    approved_links = (
        select(func.count())
        .where(
            EmailDomainInstitution.domain_id == EmailDomain.id,
            EmailDomainInstitution.status == DomainAssociationStatus.APPROVED,
        )
        .scalar_subquery()
    )
    shared = exists().where(
        EmailDomainInstitution.domain_id == EmailDomain.id,
        EmailDomainInstitution.scope == DomainAssociationScope.SHARED,
    )
    evidence = (
        select(func.count())
        .where(EmailDomainEvidence.domain_id == EmailDomain.id)
        .scalar_subquery()
    )
    qualifying = (
        select(func.count())
        .where(EmailDomainEvidence.domain_id == EmailDomain.id, EmailDomainEvidence.qualifies)
        .scalar_subquery()
    )
    requests = (
        select(func.count())
        .where(
            DomainRequest.email_domain_id == EmailDomain.id,
            DomainRequest.status == DomainRequestStatus.OPEN,
        )
        .scalar_subquery()
    )
    return links, approved_links, shared, evidence, qualifying, requests


def _summary(row) -> EmailDomainSummary:  # type: ignore[no-untyped-def]
    domain, links, approved, shared, evidence, qualifying, requests = row
    return EmailDomainSummary(
        id=domain.id,
        domain=domain.domain,
        status=domain.status,
        source=domain.source,
        allow_subdomains=domain.allow_subdomains,
        created_at=domain.created_at,
        status_changed_at=domain.status_changed_at,
        links=links,
        approved_links=approved,
        shared=bool(shared),
        evidence=evidence,
        qualifying_evidence=qualifying,
        has_open_requests=requests > 0,
        open_requests=_banded(requests),
    )


async def list_domains(
    db: AsyncSession,
    params: PageParams,
    *,
    status: EmailDomainStatus | None = None,
    source: EmailDomainSource | None = None,
    q: str | None = None,
    university_id: uuid.UUID | None = None,
    has_requests: bool | None = None,
) -> Page[EmailDomainSummary]:
    links, approved, shared, evidence, qualifying, requests = _summary_columns()
    stmt = select(EmailDomain, links, approved, shared, evidence, qualifying, requests)
    if status is not None:
        stmt = stmt.where(EmailDomain.status == status)
    if source is not None:
        stmt = stmt.where(EmailDomain.source == source)
    if q:
        stmt = stmt.where(EmailDomain.domain.ilike(contains_pattern(q.lower()), escape="\\"))
    if university_id is not None:
        stmt = stmt.where(
            exists().where(
                EmailDomainInstitution.domain_id == EmailDomain.id,
                EmailDomainInstitution.university_id == university_id,
            )
        )
    if has_requests is not None:
        stmt = stmt.where(requests > 0 if has_requests else requests == 0)
    stmt = stmt.order_by(EmailDomain.domain, EmailDomain.created_at.desc(), EmailDomain.id)
    rows, total = await paginate_rows(db, stmt, params)
    return Page[EmailDomainSummary](
        items=[_summary(row) for row in rows], total=total, limit=params.limit, offset=params.offset
    )


async def get_domain(db: AsyncSession, domain_id: uuid.UUID, *, lock: bool = False) -> EmailDomain:
    stmt = select(EmailDomain).where(EmailDomain.id == domain_id)
    if lock:
        stmt = stmt.with_for_update()
    domain = await db.scalar(stmt.execution_options(populate_existing=True))
    if domain is None:
        raise DomainNotFoundError()
    return domain


async def domain_detail(db: AsyncSession, domain_id: uuid.UUID) -> EmailDomainDetail:
    links, approved, shared, evidence, qualifying, requests = _summary_columns()
    row = (
        await db.execute(
            select(EmailDomain, links, approved, shared, evidence, qualifying, requests)
            .where(EmailDomain.id == domain_id)
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise DomainNotFoundError()
    domain = row[0]
    group = aliased(InstitutionGroup)
    link_rows = (
        await db.execute(
            select(EmailDomainInstitution, University.name, University.slug, group.name)
            .join(University, University.id == EmailDomainInstitution.university_id)
            .outerjoin(group, group.id == EmailDomainInstitution.group_id)
            .where(EmailDomainInstitution.domain_id == domain.id)
            .order_by(University.name)
        )
    ).all()
    superseded = set(
        await db.scalars(
            select(EmailDomainEvidence.supersedes_id).where(
                EmailDomainEvidence.domain_id == domain.id,
                EmailDomainEvidence.supersedes_id.is_not(None),
            )
        )
    )
    evidence_rows = (
        await db.scalars(
            select(EmailDomainEvidence)
            .where(EmailDomainEvidence.domain_id == domain.id)
            .order_by(EmailDomainEvidence.created_at, EmailDomainEvidence.id)
        )
    ).all()
    event_rows = (
        await db.scalars(
            select(EmailDomainEvent)
            .where(EmailDomainEvent.domain_id == domain.id)
            .order_by(EmailDomainEvent.created_at, EmailDomainEvent.id)
        )
    ).all()
    counts = dict(
        (
            await db.execute(
                select(MembershipVerification.state, func.count())
                .where(MembershipVerification.email_domain_id == domain.id)
                .group_by(MembershipVerification.state)
            )
        ).all()
    )
    summary = _summary(row)
    return EmailDomainDetail(
        **summary.model_dump(),
        status_reason=domain.status_reason,
        approved_at=domain.approved_at,
        retired_at=domain.retired_at,
        revoked_at=domain.revoked_at,
        import_run_id=domain.import_run_id,
        dismissed_by_import=domain.dismissed_by_import_run_id is not None,
        link_details=[
            DomainLinkOut(
                university_id=link.university_id,
                university_name=name,
                university_slug=slug,
                scope=link.scope,
                group_id=link.group_id,
                group_name=group_name,
                status=link.status,
                status_reason=link.status_reason,
                approved_at=link.approved_at,
                ended_at=link.ended_at,
                created_at=link.created_at,
            )
            for link, name, slug, group_name in link_rows
        ],
        evidence_items=[
            EvidenceOut(
                id=e.id,
                kind=e.kind,
                qualifies=e.qualifies,
                reference=e.reference,
                captured_at=e.captured_at,
                summary=e.summary,
                university_id=e.university_id,
                group_id=e.group_id,
                supersedes_id=e.supersedes_id,
                superseded=e.id in superseded,
                added_by_id=e.added_by_id,
                created_at=e.created_at,
            )
            for e in evidence_rows
        ],
        events=[DomainEventOut.model_validate(e) for e in event_rows],
        verifications={state.value: int(n) for state, n in counts.items()},
    )


async def impact(
    db: AsyncSession, domain_id: uuid.UUID, university_id: uuid.UUID | None = None
) -> ImpactOut:
    """What a revocation would suspend now (counts only; retirement suspends nothing)."""
    await get_domain(db, domain_id)
    conditions = [
        MembershipVerification.email_domain_id == domain_id,
        MembershipVerification.state.in_(
            [VerificationRecordState.TRUSTED, VerificationRecordState.PENDING_DOMAIN_REVIEW]
        ),
    ]
    if university_id is not None:
        conditions.append(MembershipVerification.university_id == university_id)
    rows = (
        await db.execute(
            select(University.name, func.count())
            .select_from(MembershipVerification)
            .join(University, University.id == MembershipVerification.university_id)
            .where(*conditions)
            .group_by(University.name)
            .order_by(University.name)
        )
    ).all()
    by_institution = {name: int(n) for name, n in rows}
    return ImpactOut(
        domain_id=domain_id,
        university_id=university_id,
        live_verifications=sum(by_institution.values()),
        by_institution=by_institution,
    )


# --- Domain requests (aggregated, D4-12) -----------------------------------------------------


async def list_request_groups(
    db: AsyncSession,
    params: PageParams,
    *,
    status: DomainRequestStatus = DomainRequestStatus.OPEN,
    q: str | None = None,
    university_id: uuid.UUID | None = None,
) -> Page[DomainRequestGroupOut]:
    count = func.count(DomainRequest.id)
    stmt = (
        select(
            DomainRequest.domain,
            DomainRequest.university_id,
            University.name,
            func.min(cast(EmailDomain.id, String)).label("email_domain_id"),
            func.min(EmailDomain.status).label("candidate_status"),
            count,
            func.min(DomainRequest.created_at),
            func.max(DomainRequest.created_at),
        )
        .join(University, University.id == DomainRequest.university_id)
        .outerjoin(EmailDomain, EmailDomain.id == DomainRequest.email_domain_id)
        .where(DomainRequest.status == status)
        .group_by(DomainRequest.domain, DomainRequest.university_id, University.name)
    )
    if q:
        stmt = stmt.where(DomainRequest.domain.ilike(contains_pattern(q.lower()), escape="\\"))
    if university_id is not None:
        stmt = stmt.where(DomainRequest.university_id == university_id)
    stmt = stmt.order_by(count.desc(), DomainRequest.domain, DomainRequest.university_id)
    rows, total = await paginate_rows(db, stmt, params)
    items = [
        DomainRequestGroupOut(
            domain=domain,
            university_id=uni_id,
            university_name=uni_name,
            email_domain_id=uuid.UUID(domain_id) if domain_id else None,
            candidate_status=EmailDomainStatus(candidate) if candidate else None,
            requests=_banded(int(n)),
            few_requests=int(n) < FEW,
            first_requested_at=first,
            last_requested_at=last,
        )
        for domain, uni_id, uni_name, domain_id, candidate, n, first, last in rows
    ]
    return Page[DomainRequestGroupOut](
        items=items, total=total, limit=params.limit, offset=params.offset
    )


async def decide_request_group(
    db: AsyncSession,
    actor: User,
    *,
    domain: str,
    university_id: uuid.UUID,
    accepted: bool,
    decision: DomainRequestDecision,
) -> int:
    """Decide every open request for one domain and institution. A request decision changes no
    trust: accepting means "under review", never approved."""
    if actor.role not in (UserRole.MODERATOR, UserRole.ADMIN):
        raise ForbiddenError("Only UniBridge staff can decide domain requests.")
    if accepted != (decision is DomainRequestDecision.APPROVED) and decision is not (
        DomainRequestDecision.ALREADY_KNOWN
    ):
        raise ConflictError(
            "That decision doesn't match accepting or declining.", code="decision_mismatch"
        )
    open_requests = (
        await db.scalars(
            select(DomainRequest)
            .where(
                DomainRequest.domain == domain.lower(),
                DomainRequest.university_id == university_id,
                DomainRequest.status == DomainRequestStatus.OPEN,
            )
            .with_for_update()
        )
    ).all()
    now = datetime.now(UTC)
    for request in open_requests:
        request.status = DomainRequestStatus.ACCEPTED if accepted else DomainRequestStatus.DECLINED
        request.decision_reason = decision
        request.decided_at = now
        request.decided_by_id = actor.id
    await db.flush()
    if open_requests:
        await record_audit(
            db,
            actor_id=actor.id,
            actor_role=actor.role.value,
            action="domain_request.decided",
            target_type="domain_request_group",
            details={
                "domain": domain.lower(),
                "university_id": str(university_id),
                "decision": decision.value,
                "accepted": accepted,
                "count": len(open_requests),
            },
        )
    return len(open_requests)


# --- Verification review queue ---------------------------------------------------------------


async def list_verification_reviews(
    db: AsyncSession, params: PageParams, *, state: VerificationRecordState
) -> Page[VerificationReviewOut]:
    if state not in (
        VerificationRecordState.SUSPENDED,
        VerificationRecordState.PENDING_DOMAIN_REVIEW,
    ):
        raise ConflictError(
            "The review queue lists suspended or pending verifications.", code="invalid_state"
        )
    stmt = (
        select(
            MembershipVerification,
            UniversityMembership.relationship_type,
            University.name,
            StudentProfile.display_name,
        )
        .join(UniversityMembership, UniversityMembership.id == MembershipVerification.membership_id)
        .join(University, University.id == MembershipVerification.university_id)
        .outerjoin(StudentProfile, StudentProfile.user_id == MembershipVerification.user_id)
        .where(MembershipVerification.state == state)
        .order_by(
            MembershipVerification.state_changed_at.desc().nullslast(), MembershipVerification.id
        )
    )
    rows, total = await paginate_rows(db, stmt, params)
    items = [
        VerificationReviewOut(
            record_id=record.id,
            membership_id=record.membership_id,
            user_id=record.user_id,
            display_name=display_name,
            university_id=record.university_id,
            university_name=uni_name,
            relationship=relationship,
            domain=record.domain,
            state=record.state,
            state_reason=record.state_reason,
            verified_at=record.verified_at,
            expires_at=record.expires_at,
        )
        for record, relationship, uni_name, display_name in rows
    ]
    return Page[VerificationReviewOut](
        items=items, total=total, limit=params.limit, offset=params.offset
    )


async def get_verification_record(db: AsyncSession, record_id: uuid.UUID) -> MembershipVerification:
    record = await db.scalar(
        select(MembershipVerification)
        .where(MembershipVerification.id == record_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if record is None:
        raise NotFoundError("This verification doesn't exist.")
    return record


# --- Institution groups ------------------------------------------------------------------------


async def list_groups(
    db: AsyncSession,
    params: PageParams,
    *,
    suggested: InstitutionGroupKind | None = None,
    kind: InstitutionGroupKind | None = None,
    q: str | None = None,
) -> Page[InstitutionGroupOut]:
    members = (
        select(func.count()).where(University.group_id == InstitutionGroup.id).scalar_subquery()
    )
    stmt = select(InstitutionGroup, members)
    if suggested is not None:
        stmt = stmt.where(InstitutionGroup.suggested_kind == suggested)
    if kind is not None:
        stmt = stmt.where(InstitutionGroup.kind == kind)
    if q:
        stmt = stmt.where(InstitutionGroup.name.ilike(contains_pattern(q), escape="\\"))
    stmt = stmt.order_by(InstitutionGroup.name, InstitutionGroup.id)
    rows, total = await paginate_rows(db, stmt, params)
    items = [
        InstitutionGroupOut(
            id=group.id,
            name=group.name,
            kind=group.kind,
            suggested_kind=group.suggested_kind,
            ipeds_system_code=group.ipeds_system_code,
            members=int(n),
        )
        for group, n in rows
    ]
    return Page[InstitutionGroupOut](
        items=items, total=total, limit=params.limit, offset=params.offset
    )


async def classify_group(
    db: AsyncSession, actor: User, group_id: uuid.UUID, *, kind: InstitutionGroupKind, reason: str
) -> InstitutionGroupOut:
    """An administrator states what kind of organization this is (D3-2: never automatic)."""
    if actor.role is not UserRole.ADMIN:
        raise ForbiddenError("Only UniBridge administrators can classify institution groups.")
    group = await db.get(InstitutionGroup, group_id, with_for_update=True)
    if group is None:
        raise NotFoundError("This institution group doesn't exist.")
    previous = group.kind
    group.kind = kind
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="institution_group.classified",
        target_type="institution_group",
        target_id=group.id,
        details={"from": previous.value, "to": kind.value, "reason": reason.strip()[:1000]},
    )
    members = await db.scalar(select(func.count()).where(University.group_id == group.id))
    return InstitutionGroupOut(
        id=group.id,
        name=group.name,
        kind=group.kind,
        suggested_kind=group.suggested_kind,
        ipeds_system_code=group.ipeds_system_code,
        members=int(members or 0),
    )
