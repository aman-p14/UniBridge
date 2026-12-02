"""Staff views of email domains, requests, verification reviews and institution groups (D4a).

Reads only, plus two staff decisions that change no trust: deciding a group of domain requests
(moderators) and classifying an institution group (administrators). Every trust decision goes
through ``app.services.domains``, whose service checks and database triggers apply.

Privacy (D4-12): request groups are aggregated by domain and institution, counts of 1-2 are
shown only as "few", and nothing here returns a requester's identity or any email address.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import String, and_, cast, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.enums import (
    DomainAssociationScope,
    DomainAssociationStatus,
    DomainEventType,
    DomainRequestDecision,
    DomainRequestStatus,
    EmailDomainSource,
    EmailDomainStatus,
    ImportEntityType,
    InstitutionGroupKind,
    PublicationStatus,
    UserRole,
    VerificationRecordState,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.directory import DirectoryImportChange, InstitutionGroup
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
    StaffInstitutionOut,
    VerificationReviewOut,
)
from app.schemas.common import Page
from app.services import verification_notices
from app.services.audit import record_audit
from app.services.staff_context import staff_action
from app.services.universities import contains_pattern
from app.utilities.pagination import PageParams, paginate_rows, paginate_scalars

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
    imported_links = set(
        await db.scalars(
            select(DirectoryImportChange.current["university_id"].astext).where(
                DirectoryImportChange.entity_type == ImportEntityType.EMAIL_DOMAIN_INSTITUTION,
                DirectoryImportChange.entity_id == domain.id,
            )
        )
    )
    event_types = {e.event for e in event_rows}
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
        rediscovered=DomainEventType.REDISCOVERED in event_types,
        previously_rejected=DomainEventType.REJECTED in event_types,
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
                proposed_by_import=str(link.university_id) in imported_links,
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


async def _impact_state(
    db: AsyncSession, domain_id: uuid.UUID, university_id: uuid.UUID | None
) -> tuple[dict[str, int], dict[str, int], str]:
    """Live verifications by institution (names and ids) and a token over everything a retire or
    revoke decision depends on: the domain's status, its links and those verifications."""
    domain = await get_domain(db, domain_id)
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
            select(University.id, University.name, func.count())
            .select_from(MembershipVerification)
            .join(University, University.id == MembershipVerification.university_id)
            .where(*conditions)
            .group_by(University.id, University.name)
            .order_by(University.name)
        )
    ).all()
    links = (
        await db.execute(
            select(
                EmailDomainInstitution.university_id,
                EmailDomainInstitution.status,
                EmailDomainInstitution.scope,
            )
            .where(EmailDomainInstitution.domain_id == domain_id)
            .order_by(EmailDomainInstitution.university_id)
        )
    ).all()
    state = {
        "status": domain.status.value,
        "status_changed_at": domain.status_changed_at.isoformat()
        if domain.status_changed_at
        else None,
        "links": [[str(u), st.value, sc.value] for u, st, sc in links],
        "verifications": [[str(uid), int(n)] for uid, _, n in rows],
        "scope": str(university_id) if university_id else None,
    }
    token = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    return {name: int(n) for _, name, n in rows}, {str(uid): int(n) for uid, _, n in rows}, token


async def impact(
    db: AsyncSession, domain_id: uuid.UUID, university_id: uuid.UUID | None = None
) -> ImpactOut:
    """What a revocation would suspend now (counts only; retirement suspends nothing)."""
    by_institution, _, token = await _impact_state(db, domain_id, university_id)
    return ImpactOut(
        domain_id=domain_id,
        university_id=university_id,
        live_verifications=sum(by_institution.values()),
        by_institution=by_institution,
        preview_token=token,
    )


async def assert_current_preview(
    db: AsyncSession, domain_id: uuid.UUID, university_id: uuid.UUID | None, token: str | None
) -> None:
    """Refuse a retire/revoke decision made on a stale impact preview (D4b)."""
    if token is None:
        return
    _, _, current = await _impact_state(db, domain_id, university_id)
    if current != token:
        raise ConflictError(
            "This domain, its links or the verifications it affects changed after you opened the "
            "preview. Review the new preview before deciding.",
            code="impact_preview_stale",
        )


def assert_confirmed(domain: EmailDomain, typed: str) -> None:
    """D4b-2: the exact normalized domain name, typed back (the server checks, not the UI)."""
    if typed.strip().lower().rstrip(".") != domain.domain:
        raise BadRequestError(
            f"Type {domain.domain} exactly to confirm.", code="confirmation_mismatch"
        )


# --- Staff institution search (D4b-3) ---------------------------------------------------------


async def search_institutions(
    db: AsyncSession, params: PageParams, *, q: str | None, include_drafts: bool = True
) -> Page[StaffInstitutionOut]:
    """Staff only: includes unpublished drafts (imported official records awaiting validation and
    member suggestions). The public directory never lists drafts."""
    stmt = select(University)
    if not include_drafts:
        stmt = stmt.where(University.publication_status == PublicationStatus.PUBLISHED)
    if q:
        text = q.strip()
        if re.fullmatch(r"\d{6}", text):
            stmt = stmt.where(University.ipeds_unitid == int(text))
        else:
            stmt = stmt.where(University.name.ilike(contains_pattern(text), escape="\\"))
    stmt = stmt.order_by(University.name, University.id)
    rows, total = await paginate_scalars(db, stmt, params)
    items = [
        StaffInstitutionOut(
            id=u.id,
            name=u.name,
            city=u.city,
            state=u.state,
            ipeds_unitid=u.ipeds_unitid,
            publication_status=u.publication_status,
            operating_status=u.operating_status,
        )
        for u in rows
    ]
    return Page[StaffInstitutionOut](
        items=items, total=total, limit=params.limit, offset=params.offset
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
            reconsideration=candidate == EmailDomainStatus.REVOKED.value,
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


@staff_action()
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
    if not accepted:
        # D4-11: each requester learns the outcome (never who else asked, or why in detail).
        await verification_notices.requests_declined(db, open_requests)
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
    db: AsyncSession,
    params: PageParams,
    *,
    state: VerificationRecordState,
    restorable: bool = False,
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
    if restorable:
        # D4d-6: suspended verifications whose domain name has an approved record again with an
        # approved link to the same institution. A finder only: each restore re-checks every
        # condition and is decided one by one.
        approved_again = (
            select(EmailDomain.id)
            .join(EmailDomainInstitution, EmailDomainInstitution.domain_id == EmailDomain.id)
            .where(
                EmailDomain.status == EmailDomainStatus.APPROVED,
                EmailDomainInstitution.status == DomainAssociationStatus.APPROVED,
                EmailDomainInstitution.university_id == MembershipVerification.university_id,
                or_(
                    EmailDomain.domain == MembershipVerification.domain,
                    and_(
                        EmailDomain.allow_subdomains.is_(True),
                        MembershipVerification.domain.like(func.concat("%.", EmailDomain.domain)),
                    ),
                ),
            )
            .exists()
        )
        stmt = stmt.where(approved_again)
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


@staff_action()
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
