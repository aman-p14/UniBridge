"""Institutional email domains: what verification accepts, the review lifecycle, evidence,
associations, historical-trust restoration and suspension (D2).

Backend service functions only; staff screens and their API come in D4. Every state change writes
an append-only ``email_domain_events`` row and an ``audit_logs`` entry.

Rules (UNIBRIDGE_PRODUCTION_DATA_AND_VERIFICATION_PLAN.md §3, PD-2/3/4/13/14/15, D2-3/6/8):

* A member verifies through a domain only if the domain **and** its association with the
  member's institution are ``approved`` (``accepted_domain``).
* Approving a domain or an association needs **qualifying** evidence (institution-authored:
  student IT documentation or institutional confirmation). Evidence-free approval exists only
  for ``demo_seed`` fixtures, and only where demo data may be written (D1 guard).
* Revoking a domain or an association suspends every verification made through it. Retiring
  or removing suspends nothing: history stays, claims expire on schedule.
* Approving an association never re-trusts history wholesale. Each pending historical
  verification is restored only if every D2-3 condition holds (``_restore_blockers``); otherwise
  it stays untrusted and the member verifies again.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    QUALIFYING_EVIDENCE,
    DomainAssociationScope,
    DomainAssociationStatus,
    DomainEventType,
    DomainEvidenceKind,
    DomainRequestDecision,
    DomainRequestStatus,
    EmailDomainSource,
    EmailDomainStatus,
    UserRole,
    VerificationRecordState,
    VerificationScope,
    VerificationState,
    VerificationStateReason,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.core.logging import get_request_id
from app.models.domains import (
    DOMAIN_FORMAT,
    DomainRequest,
    EmailDomain,
    EmailDomainEvent,
    EmailDomainEvidence,
    EmailDomainInstitution,
)
from app.models.membership import MembershipVerification, UniversityMembership
from app.models.user import User
from app.services import coordination, staff_context, trust, verification_notices
from app.services.accounts import is_sanctioned_identifier
from app.services.audit import record_audit
from app.services.identity import domain_matches
from app.services.production_data import assert_demo_data_allowed
from app.services.staff_context import staff_action

SANCTIONED_KIND = "institutional_email"
SEED_ROLE = "seed"

# Consumer mailbox providers: never institutional, whatever anyone claims.
CONSUMER_PROVIDERS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "yahoo.com",
        "ymail.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "proton.me",
        "protonmail.com",
        "gmx.com",
        "mail.com",
        "zoho.com",
        "yandex.com",
    }
)
# Public suffixes that are not themselves an institution (a domain *under* them may be).
PUBLIC_SUFFIX_ONLY = re.compile(r"^((k12\.)?[a-z]{2}\.us|edu\.[a-z]{2}|(com|org|net|gov|edu)\.us)$")
_FORMAT = re.compile(DOMAIN_FORMAT)


# --- Normalization and blocking -----------------------------------------------------------


def normalize_domain(raw: str) -> str:
    """Lower-case IDNA/ASCII form, or a 400 explaining what's wrong."""
    value = raw.strip().lower().rstrip(".")
    if value.startswith("@"):
        value = value[1:]
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise BadRequestError("Enter a valid email domain.", code="invalid_domain") from exc
    if len(value) > 253 or not _FORMAT.fullmatch(value):
        raise BadRequestError("Enter a valid email domain.", code="invalid_domain")
    return value


def blocked_reason(domain: str) -> str | None:
    if domain in CONSUMER_PROVIDERS:
        return "consumer email provider"
    if PUBLIC_SUFFIX_ONLY.fullmatch(domain):
        return "public suffix, not an institution"
    return None


def _assert_not_blocked(domain: str) -> None:
    reason = blocked_reason(domain)
    if reason is not None:
        raise BadRequestError(
            f"{domain} can't be an institutional domain ({reason}).", code="domain_not_allowed"
        )


# --- What verification accepts --------------------------------------------------------------


@dataclass(frozen=True)
class AcceptedDomain:
    domain_id: uuid.UUID
    domain: str
    scope: DomainAssociationScope
    group_id: uuid.UUID | None


def _accepted_stmt(university_id: uuid.UUID):  # type: ignore[no-untyped-def]
    return (
        select(
            EmailDomain.id,
            EmailDomain.domain,
            EmailDomain.allow_subdomains,
            EmailDomain.source,
            EmailDomainInstitution.scope,
            EmailDomainInstitution.group_id,
        )
        .join(EmailDomainInstitution, EmailDomainInstitution.domain_id == EmailDomain.id)
        .where(
            EmailDomainInstitution.university_id == university_id,
            EmailDomainInstitution.status == DomainAssociationStatus.APPROVED,
            EmailDomain.status == EmailDomainStatus.APPROVED,
        )
    )


async def accepted_domain(
    db: AsyncSession, university_id: uuid.UUID, host: str
) -> AcceptedDomain | None:
    """The approved domain + approved association that ``host`` verifies for this institution
    (exact, or a true subdomain where allowed; the longest match wins)."""
    rows = (await db.execute(_accepted_stmt(university_id))).all()
    rows = [row for row in rows if _usable(row.source)]
    matches = [
        row
        for row in rows
        if domain_matches(host, row.domain, allow_subdomains=row.allow_subdomains)
    ]
    if not matches:
        return None
    best = max(matches, key=lambda row: len(row.domain))
    return AcceptedDomain(best.id, best.domain, best.scope, best.group_id)


async def accepted_domain_names(db: AsyncSession, university_id: uuid.UUID) -> list[str]:
    rows = (await db.execute(_accepted_stmt(university_id))).all()
    return sorted({row.domain for row in rows if _usable(row.source)})


def _usable(source: EmailDomainSource) -> bool:
    """A demo fixture never verifies anyone in staging or production, even if one got there by
    a direct database write: the launch gate flags it, and verification ignores it."""
    return not (source is EmailDomainSource.DEMO_SEED and get_settings().is_deployed)


# --- Events and authorization ---------------------------------------------------------------


def _require_staff(actor: User | None, *, admin: bool = False) -> None:
    allowed = {UserRole.ADMIN} if admin else {UserRole.ADMIN, UserRole.MODERATOR}
    if actor is None or actor.role not in allowed:
        raise ForbiddenError("Only UniBridge staff can review email domains.")


async def act_as(db: AsyncSession, actor: User | None, *, seed: bool = False) -> None:
    """Who is deciding, for the database's trust rules (security plan, stage B). A staff actor's
    authority is established by ``@staff_action`` on the calling entry point (database role plus
    a validated staff session); demo fixtures open a seed context, which the database refuses
    when deployed. Nothing here is a session setting the caller could forge."""
    if seed:
        await staff_context.seed(db)


async def _event(
    db: AsyncSession,
    domain: EmailDomain,
    event: DomainEventType,
    actor: User | None,
    *,
    actor_role: str | None = None,
    university_id: uuid.UUID | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    reason: str | None = None,
    affected_count: int | None = None,
) -> None:
    role = actor_role or (actor.role.value if actor is not None else None)
    db.add(
        EmailDomainEvent(
            domain_id=domain.id,
            university_id=university_id,
            event=event,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            affected_count=affected_count,
            actor_id=actor.id if actor is not None else None,
            actor_role=role,
            request_id=get_request_id(),
        )
    )
    await record_audit(
        db,
        actor_id=actor.id if actor is not None else None,
        actor_role=role,
        action=f"email_domain.{event.value}",
        target_type="email_domain",
        target_id=domain.id,
        details={
            "domain": domain.domain,
            **({"university_id": str(university_id)} if university_id else {}),
            **({"to": to_status} if to_status else {}),
            **({"affected": affected_count} if affected_count is not None else {}),
        },
    )
    await db.flush()


async def _set_status(
    db: AsyncSession,
    domain: EmailDomain,
    status: EmailDomainStatus,
    actor: User | None,
    event: DomainEventType,
    *,
    reason: str | None = None,
    actor_role: str | None = None,
    dismissed_by_run: uuid.UUID | None = None,
) -> None:
    previous = domain.status
    now = datetime.now(UTC)
    await act_as(db, actor, seed=actor_role == SEED_ROLE)
    domain.status = status
    if dismissed_by_run is not None:  # written in the same update as the dismissal itself
        domain.dismissed_by_import_run_id = dismissed_by_run
    domain.status_changed_at = now
    domain.status_changed_by_id = actor.id if actor else None
    if reason is not None:
        domain.status_reason = reason
    if status is EmailDomainStatus.APPROVED:
        domain.approved_at = now
        domain.approved_by_id = actor.id if actor else None
    elif status is EmailDomainStatus.RETIRED:
        domain.retired_at = now
    elif status is EmailDomainStatus.REVOKED:
        domain.revoked_at = now
    await db.flush()  # the transition trigger refuses anything not allowed
    await _event(
        db,
        domain,
        event,
        actor,
        actor_role=actor_role,
        from_status=previous.value,
        to_status=status.value,
        reason=reason,
    )


def _expect(domain: EmailDomain, *allowed: EmailDomainStatus) -> None:
    if domain.status not in allowed:
        raise ConflictError(
            f"This domain is {domain.status.value}; that change isn't allowed.",
            code="domain_state_conflict",
        )


# --- Domain lifecycle -----------------------------------------------------------------------


async def live_domain(db: AsyncSession, name: str) -> EmailDomain | None:
    return await db.scalar(
        select(EmailDomain).where(
            EmailDomain.domain == name,
            EmailDomain.status.not_in([EmailDomainStatus.RETIRED, EmailDomainStatus.REVOKED]),
        )
    )


async def _hold_for_decision(db: AsyncSession, domain: EmailDomain) -> None:
    """D4d-8: take the domain row FOR UPDATE (waits for confirmations and restores holding it FOR
    SHARE) and re-read it, so the decision applies to the latest committed state."""
    await coordination.lock_domain(db, domain.id, share=False)
    await db.refresh(domain)


async def unresolved_revocation(db: AsyncSession, name: str) -> EmailDomain | None:
    """D4c-2: the revoked record when the most recent record for ``name`` was revoked and nothing
    live has replaced it. Such a name comes back only through an administrator's audited
    reconsideration (``reconsider_domain``); the database enforces the same rule on insert."""
    if await live_domain(db, name) is not None:
        return None
    latest = await db.scalar(
        select(EmailDomain)
        .where(EmailDomain.domain == name)
        .order_by(EmailDomain.created_at.desc(), EmailDomain.id.desc())
        .limit(1)
    )
    return latest if latest is not None and latest.status is EmailDomainStatus.REVOKED else None


def _revoked(name: str) -> ConflictError:
    return ConflictError(
        f"{name} was revoked. An administrator must reconsider it before it can be reviewed again.",
        code="domain_revoked",
    )


@staff_action()
async def discover_domain(
    db: AsyncSession,
    raw: str,
    *,
    source: EmailDomainSource,
    university_id: uuid.UUID | None = None,
    actor: User | None = None,
    import_run_id: uuid.UUID | None = None,
) -> EmailDomain:
    """Record a candidate domain (``discovered``): never trusted. Optionally propose its
    association with an institution. Idempotent for a live domain."""
    if source in (EmailDomainSource.LEGACY, EmailDomainSource.DEMO_SEED):
        raise BadRequestError("Legacy and demo domains aren't discovered.", code="invalid_source")
    name = normalize_domain(raw)
    _assert_not_blocked(name)
    domain = await live_domain(db, name)
    if domain is None and await unresolved_revocation(db, name) is not None:
        raise _revoked(name)
    if domain is None:
        domain = EmailDomain(
            domain=name,
            status=EmailDomainStatus.DISCOVERED,
            source=source,
            import_run_id=import_run_id,
        )
        db.add(domain)
        await db.flush()
        await _event(
            db,
            domain,
            DomainEventType.DISCOVERED,
            actor,
            actor_role=None if actor else "system",
            to_status=domain.status.value,
        )
    if university_id is not None:
        await propose_association(db, domain, university_id, actor=actor)
    return domain


@staff_action()
async def start_review(db: AsyncSession, domain: EmailDomain, actor: User) -> None:
    _require_staff(actor)
    _expect(domain, EmailDomainStatus.DISCOVERED)
    await _set_status(
        db, domain, EmailDomainStatus.PENDING_REVIEW, actor, DomainEventType.REVIEW_STARTED
    )


@staff_action()
async def add_evidence(
    db: AsyncSession,
    domain: EmailDomain,
    actor: User,
    *,
    kind: DomainEvidenceKind,
    reference: str,
    captured_at: datetime,
    summary: str | None = None,
    university_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    supersedes: EmailDomainEvidence | None = None,
) -> EmailDomainEvidence:
    """Append evidence. Corrections are new rows that name what they supersede."""
    _require_staff(actor)
    if not reference.strip():
        raise BadRequestError(
            "Evidence needs a URL or document reference.", code="invalid_evidence"
        )
    if "@" in reference or (summary and "@" in summary):
        # Evidence is about the institution, never a person: no addresses.
        raise BadRequestError("Evidence must not contain email addresses.", code="invalid_evidence")
    evidence = EmailDomainEvidence(
        domain_id=domain.id,
        university_id=university_id,
        group_id=group_id,
        kind=kind,
        reference=reference.strip(),
        captured_at=captured_at,
        summary=summary,
        supersedes_id=supersedes.id if supersedes else None,
        added_by_id=actor.id,
    )
    db.add(evidence)
    await db.flush()
    await _event(db, domain, DomainEventType.EVIDENCE_ADDED, actor, university_id=university_id)
    return evidence


def _qualifying(domain_id: uuid.UUID):  # type: ignore[no-untyped-def]
    superseded = select(EmailDomainEvidence.supersedes_id).where(
        EmailDomainEvidence.supersedes_id.is_not(None)
    )
    return and_(
        EmailDomainEvidence.domain_id == domain_id,
        EmailDomainEvidence.kind.in_(QUALIFYING_EVIDENCE),
        EmailDomainEvidence.id.not_in(superseded),
    )


async def has_qualifying_evidence(
    db: AsyncSession,
    domain: EmailDomain,
    *,
    university_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
) -> bool:
    """Institution-authored evidence (PD-14), not superseded; for an association, about that
    institution (or, for a shared domain, about its group)."""
    condition = _qualifying(domain.id)
    if group_id is not None:
        condition = and_(condition, EmailDomainEvidence.group_id == group_id)
    elif university_id is not None:
        condition = and_(condition, EmailDomainEvidence.university_id == university_id)
    return bool(await db.scalar(select(exists().where(condition))))


@staff_action()
async def approve_domain(db: AsyncSession, domain: EmailDomain, actor: User) -> None:
    _require_staff(actor, admin=True)
    _expect(domain, EmailDomainStatus.PENDING_REVIEW)
    if not await has_qualifying_evidence(db, domain):
        raise ConflictError(
            "Approving a domain needs institution-authored evidence (student IT documentation "
            "or institutional confirmation). Website, .edu registration and DNS records alone "
            "aren't enough.",
            code="evidence_required",
        )
    await _set_status(db, domain, EmailDomainStatus.APPROVED, actor, DomainEventType.APPROVED)
    for university_id in await _approved_association_ids(db, domain):
        await restore_historical_verifications(db, domain, university_id, actor)
    await verification_notices.domain_now_accepted(db, domain)


@staff_action()
async def reject_domain(
    db: AsyncSession,
    domain: EmailDomain,
    actor: User,
    reason: str,
    *,
    dismissed_by_run: uuid.UUID | None = None,
) -> None:
    """Reject after review, or dismiss a never-reviewed candidate (D3-6), with a reason.
    Administrators only (D4-2). Only an import rollback passes ``dismissed_by_run``: the mark of
    an automatic dismissal that a later import may undo (D4-10)."""
    _require_staff(actor, admin=True)
    _expect(domain, EmailDomainStatus.PENDING_REVIEW, EmailDomainStatus.DISCOVERED)
    await _set_status(
        db,
        domain,
        EmailDomainStatus.REJECTED,
        actor,
        DomainEventType.REJECTED,
        reason=_reason(reason),
        dismissed_by_run=dismissed_by_run
        if domain.status is EmailDomainStatus.DISCOVERED
        else None,
    )


@staff_action()
async def reopen_domain(db: AsyncSession, domain: EmailDomain, actor: User) -> None:
    """Re-review a rejected domain. It overrides a rejection, so administrators only."""
    _require_staff(actor, admin=True)
    _expect(domain, EmailDomainStatus.REJECTED)
    await _set_status(db, domain, EmailDomainStatus.PENDING_REVIEW, actor, DomainEventType.REOPENED)


@staff_action()
async def retire_domain(db: AsyncSession, domain: EmailDomain, actor: User, reason: str) -> None:
    """Normal end (the school stopped issuing it): history stays, nothing is suspended; claims
    expire on schedule and can't be renewed on this domain."""
    _require_staff(actor, admin=True)
    await _hold_for_decision(db, domain)
    _expect(domain, EmailDomainStatus.APPROVED)
    await _set_status(
        db,
        domain,
        EmailDomainStatus.RETIRED,
        actor,
        DomainEventType.RETIRED,
        reason=_reason(reason),
    )


@staff_action()
async def revoke_domain(db: AsyncSession, domain: EmailDomain, actor: User, reason: str) -> int:
    """Security problem or wrong domain: suspends every verification made through it."""
    _require_staff(actor, admin=True)
    await _hold_for_decision(db, domain)
    _expect(domain, EmailDomainStatus.APPROVED)
    await _set_status(
        db,
        domain,
        EmailDomainStatus.REVOKED,
        actor,
        DomainEventType.REVOKED,
        reason=_reason(reason),
    )
    return await _suspend(db, domain, None, VerificationStateReason.DOMAIN_REVOKED, actor)


@staff_action()
async def reconsider_domain(
    db: AsyncSession, revoked: EmailDomain, actor: User, reason: str
) -> EmailDomain:
    """D4c-2: an administrator reopens a revoked name for review. A **new** record starts
    ``pending_review`` with no evidence (approval needs fresh qualifying evidence) and no approved
    link; the revoked record and its history stay as they are. Open member requests for the old
    record move to the new one and their institutions get proposed links. Suspended
    verifications are never restored by this (an administrator restores them one by one)."""
    _require_staff(actor, admin=True)
    text = _reason(reason)
    current = await unresolved_revocation(db, revoked.domain)
    if (
        revoked.status is not EmailDomainStatus.REVOKED
        or current is None
        or current.id != revoked.id
    ):
        raise ConflictError(
            "Only the most recent, revoked record of a domain can be reconsidered.",
            code="domain_state_conflict",
        )
    await act_as(db, actor)
    domain = EmailDomain(
        domain=revoked.domain,
        status=EmailDomainStatus.PENDING_REVIEW,
        source=EmailDomainSource.STAFF,
        status_changed_at=datetime.now(UTC),
        status_changed_by_id=actor.id,
    )
    db.add(domain)
    await db.flush()  # the database refuses this unless the acting role is admin
    await _event(
        db,
        revoked,
        DomainEventType.RECONSIDERED,
        actor,
        reason=f"Reconsideration opened as a new record ({domain.id}): {text}"[:1000],
    )
    await _event(
        db,
        domain,
        DomainEventType.RECONSIDERED,
        actor,
        to_status=domain.status.value,
        reason=f"Reconsideration of revoked record {revoked.id}: {text}"[:1000],
    )
    requests = (
        await db.scalars(
            select(DomainRequest)
            .where(
                DomainRequest.email_domain_id == revoked.id,
                DomainRequest.status == DomainRequestStatus.OPEN,
            )
            .with_for_update()
        )
    ).all()
    for university_id in sorted({r.university_id for r in requests}):
        await propose_association(db, domain, university_id)
    for request in requests:
        request.email_domain_id = domain.id
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="email_domain.reconsidered",
        target_type="email_domain",
        target_id=domain.id,
        details={"domain": domain.domain, "revoked_id": str(revoked.id), "reason": text},
    )
    return domain


def _reason(reason: str) -> str:
    text = reason.strip()
    if not text:
        raise BadRequestError("Give a reason.", code="reason_required")
    return text[:1000]


# --- Associations -----------------------------------------------------------------------------


async def _association(
    db: AsyncSession, domain: EmailDomain, university_id: uuid.UUID, *, lock: bool = False
) -> EmailDomainInstitution | None:
    stmt = select(EmailDomainInstitution).where(
        EmailDomainInstitution.domain_id == domain.id,
        EmailDomainInstitution.university_id == university_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    return await db.scalar(stmt)


async def _approved_association_ids(db: AsyncSession, domain: EmailDomain) -> list[uuid.UUID]:
    rows = await db.scalars(
        select(EmailDomainInstitution.university_id).where(
            EmailDomainInstitution.domain_id == domain.id,
            EmailDomainInstitution.status == DomainAssociationStatus.APPROVED,
        )
    )
    return list(rows)


@staff_action()
async def propose_association(
    db: AsyncSession,
    domain: EmailDomain,
    university_id: uuid.UUID,
    *,
    scope: DomainAssociationScope = DomainAssociationScope.INSTITUTION,
    group_id: uuid.UUID | None = None,
    actor: User | None = None,
) -> EmailDomainInstitution:
    existing = await _association(db, domain, university_id)
    if existing is not None:
        return existing
    association = EmailDomainInstitution(
        domain_id=domain.id,
        university_id=university_id,
        scope=scope,
        group_id=group_id,
        status=DomainAssociationStatus.PROPOSED,
        created_by_id=actor.id if actor else None,
    )
    db.add(association)
    await db.flush()
    await _event(
        db,
        domain,
        DomainEventType.ASSOCIATION_PROPOSED,
        actor,
        actor_role=None if actor else "system",
        university_id=university_id,
        to_status=association.status.value,
    )
    return association


@staff_action()
async def approve_association(
    db: AsyncSession, domain: EmailDomain, university_id: uuid.UUID, actor: User
) -> tuple[int, int]:
    """Approve with qualifying evidence about this institution (or its group, for a shared
    domain). Returns ``(restored, need_fresh_verification)`` for historical verifications."""
    _require_staff(actor, admin=True)
    _expect(domain, EmailDomainStatus.PENDING_REVIEW, EmailDomainStatus.APPROVED)
    association = await _association(db, domain, university_id, lock=True)
    if association is None or association.status is not DomainAssociationStatus.PROPOSED:
        raise ConflictError(
            "Only a proposed association can be approved.", code="association_state_conflict"
        )
    shared = association.scope is DomainAssociationScope.SHARED
    if not await has_qualifying_evidence(
        db,
        domain,
        university_id=None if shared else university_id,
        group_id=association.group_id if shared else None,
    ):
        raise ConflictError(
            "Approving this association needs institution-authored evidence that "
            + ("the district or system" if shared else "this institution")
            + " issues addresses at this domain.",
            code="evidence_required",
        )
    await _approve_association_row(db, association, actor)
    await _event(
        db,
        domain,
        DomainEventType.ASSOCIATION_APPROVED,
        actor,
        university_id=university_id,
        from_status=DomainAssociationStatus.PROPOSED.value,
        to_status=DomainAssociationStatus.APPROVED.value,
    )
    if domain.status is EmailDomainStatus.APPROVED:
        outcome = await restore_historical_verifications(db, domain, university_id, actor)
        await verification_notices.domain_now_accepted(db, domain, [university_id])
        return outcome
    return (0, 0)


async def _approve_association_row(
    db: AsyncSession, association: EmailDomainInstitution, actor: User | None
) -> None:
    await act_as(db, actor, seed=actor is None)
    association.status = DomainAssociationStatus.APPROVED
    association.approved_at = datetime.now(UTC)
    association.approved_by_id = actor.id if actor else None
    await db.flush()  # the association trigger refuses mixed scopes or groups


@staff_action()
async def remove_association(
    db: AsyncSession,
    domain: EmailDomain,
    university_id: uuid.UUID,
    actor: User,
    reason: str,
    *,
    ended_by_run: uuid.UUID | None = None,
) -> None:
    """Normal end of an association: nothing is suspended (like retiring a domain)."""
    _require_staff(actor, admin=True)
    await _hold_for_decision(db, domain)
    association = await _association(db, domain, university_id, lock=True)
    if association is None or association.status not in (
        DomainAssociationStatus.PROPOSED,
        DomainAssociationStatus.APPROVED,
    ):
        raise ConflictError(
            "This association has already ended.", code="association_state_conflict"
        )
    previous = association.status
    await act_as(db, actor)
    association.status = DomainAssociationStatus.REMOVED
    association.status_reason = _reason(reason)
    association.ended_at = datetime.now(UTC)
    if ended_by_run is not None and previous is DomainAssociationStatus.PROPOSED:
        association.ended_by_import_run_id = ended_by_run
    await db.flush()
    await _event(
        db,
        domain,
        DomainEventType.ASSOCIATION_REMOVED,
        actor,
        university_id=university_id,
        from_status=previous.value,
        to_status=association.status.value,
        reason=association.status_reason,
    )


@staff_action()
async def revoke_association(
    db: AsyncSession, domain: EmailDomain, university_id: uuid.UUID, actor: User, reason: str
) -> int:
    """The association was wrong: suspends the verifications made through it at this
    institution, for review."""
    _require_staff(actor, admin=True)
    await _hold_for_decision(db, domain)
    association = await _association(db, domain, university_id, lock=True)
    if association is None or association.status is not DomainAssociationStatus.APPROVED:
        raise ConflictError(
            "Only an approved association can be revoked.", code="association_state_conflict"
        )
    await act_as(db, actor)
    association.status = DomainAssociationStatus.REVOKED
    association.status_reason = _reason(reason)
    association.ended_at = datetime.now(UTC)
    await db.flush()
    await _event(
        db,
        domain,
        DomainEventType.ASSOCIATION_REVOKED,
        actor,
        university_id=university_id,
        from_status=DomainAssociationStatus.APPROVED.value,
        to_status=association.status.value,
        reason=association.status_reason,
    )
    return await _suspend(
        db, domain, university_id, VerificationStateReason.ASSOCIATION_REVOKED, actor
    )


@staff_action()
async def set_subdomains(
    db: AsyncSession, domain: EmailDomain, actor: User, *, allow: bool
) -> None:
    """D4-4: the matching scope changes only while the domain is under review (the database
    enforces it too). An approved domain needs a new review to change it."""
    _require_staff(actor, admin=True)
    _expect(domain, EmailDomainStatus.PENDING_REVIEW)
    if domain.allow_subdomains is allow:
        return
    await act_as(db, actor)
    domain.allow_subdomains = allow
    await db.flush()
    await _event(
        db,
        domain,
        DomainEventType.SUBDOMAINS_CHANGED,
        actor,
        to_status="subdomains allowed" if allow else "exact domain only",
    )


@staff_action()
async def rediscover_domain(
    db: AsyncSession, domain: EmailDomain, actor: User, *, import_run_id: uuid.UUID
) -> bool:
    """D4-10: a later import may bring back a candidate that a rollback dismissed automatically,
    only if nobody reviewed, evidenced, requested or verified through it since (the database
    re-checks every condition). It returns only as ``discovered``, never trusted, and new
    evidence and approval are needed as for any candidate. Returns whether it came back."""
    if domain.status is not EmailDomainStatus.REJECTED or domain.dismissed_by_import_run_id is None:
        return False
    if not await _untouched_since_dismissal(db, domain):
        return False  # someone acted on it: it stays dismissed (the trigger would refuse anyway)
    await act_as(db, actor)
    previous = domain.status
    domain.status = EmailDomainStatus.DISCOVERED
    domain.status_reason = None
    domain.status_changed_at = datetime.now(UTC)
    domain.status_changed_by_id = actor.id
    domain.import_run_id = import_run_id
    await db.flush()
    await _event(
        db,
        domain,
        DomainEventType.REDISCOVERED,
        actor,
        from_status=previous.value,
        to_status=domain.status.value,
        reason="Found again by a later import after an automatic dismissal",
    )
    return True


async def _untouched_since_dismissal(db: AsyncSession, domain: EmailDomain) -> bool:
    """The same conditions the database checks for rediscovery (D4-10)."""
    acted = await db.scalar(
        select(
            exists().where(EmailDomainEvidence.domain_id == domain.id)
            | exists().where(DomainRequest.email_domain_id == domain.id)
            | exists().where(MembershipVerification.email_domain_id == domain.id)
            | exists().where(
                EmailDomainEvent.domain_id == domain.id,
                EmailDomainEvent.event.not_in(
                    [
                        DomainEventType.DISCOVERED,
                        DomainEventType.REDISCOVERED,
                        DomainEventType.ASSOCIATION_PROPOSED,
                        DomainEventType.ASSOCIATION_REMOVED,
                        DomainEventType.REJECTED,
                    ]
                ),
            )
        )
    )
    return not acted


@staff_action()
async def repropose_association(
    db: AsyncSession, domain: EmailDomain, university_id: uuid.UUID, actor: User
) -> bool:
    """Bring back a proposed link that an import rollback ended (database-checked)."""
    if domain.status is not EmailDomainStatus.DISCOVERED:
        return False  # its domain stayed dismissed (someone acted on it): so does the link
    association = await _association(db, domain, university_id, lock=True)
    if (
        association is None
        or association.status is not DomainAssociationStatus.REMOVED
        or association.ended_by_import_run_id is None
    ):
        return False
    await act_as(db, actor)
    association.status = DomainAssociationStatus.PROPOSED
    association.status_reason = None
    association.ended_at = None
    await db.flush()
    await _event(
        db,
        domain,
        DomainEventType.ASSOCIATION_PROPOSED,
        actor,
        university_id=university_id,
        from_status=DomainAssociationStatus.REMOVED.value,
        to_status=DomainAssociationStatus.PROPOSED.value,
        reason="Proposed again by a later import",
    )
    return True


# --- Demo fixtures (D2-6) --------------------------------------------------------------------


async def approve_demo_fixture(
    db: AsyncSession, raw: str, university_id: uuid.UUID, *, allow_subdomains: bool = False
) -> EmailDomain:
    """An evidence-free approved domain, explicitly marked ``demo_seed``. Refused unless demo data
    may be written here (development/test, local database: the D1 guard), so never in staging or
    production. Used by the seed; the D1 launch gate flags any ``demo_seed`` domain."""
    bind = db.get_bind()
    url = getattr(bind, "url", None) or bind.engine.url
    assert_demo_data_allowed(get_settings(), url.render_as_string(hide_password=True))
    name = normalize_domain(raw)
    domain = await live_domain(db, name)
    now = datetime.now(UTC)
    if domain is None and await unresolved_revocation(db, name) is not None:
        raise _revoked(name)
    if domain is None:
        domain = EmailDomain(
            domain=name,
            status=EmailDomainStatus.APPROVED,
            source=EmailDomainSource.DEMO_SEED,
            allow_subdomains=allow_subdomains,
            approved_at=now,
            status_changed_at=now,
        )
        db.add(domain)
        await db.flush()
        await _event(
            db, domain, DomainEventType.APPROVED, None, actor_role=SEED_ROLE, to_status="approved"
        )
    elif domain.source is EmailDomainSource.LEGACY:
        # A pre-D2 demo domain: mark it as the fixture it is, then approve it (pending → approved).
        domain.source = EmailDomainSource.DEMO_SEED
        if domain.status is EmailDomainStatus.PENDING_REVIEW:
            await _set_status(
                db,
                domain,
                EmailDomainStatus.APPROVED,
                None,
                DomainEventType.APPROVED,
                actor_role=SEED_ROLE,
            )
    if domain.source is not EmailDomainSource.DEMO_SEED:
        return domain  # a reviewed domain is never turned into a fixture
    association = await _association(db, domain, university_id, lock=True)
    if association is None:
        association = EmailDomainInstitution(
            domain_id=domain.id,
            university_id=university_id,
            scope=DomainAssociationScope.INSTITUTION,
            status=DomainAssociationStatus.PROPOSED,
        )
        db.add(association)
        await db.flush()
    if association.status is DomainAssociationStatus.PROPOSED:
        await _approve_association_row(db, association, None)
        await _event(
            db,
            domain,
            DomainEventType.ASSOCIATION_APPROVED,
            None,
            actor_role=SEED_ROLE,
            university_id=university_id,
            to_status="approved",
        )
        if domain.status is EmailDomainStatus.APPROVED:
            await restore_historical_verifications(db, domain, university_id, None)
    return domain


# --- Historical verifications (D2-3) and suspension (PD-4) -----------------------------------


async def _restore_blockers(
    db: AsyncSession,
    record: MembershipVerification,
    membership: UniversityMembership | None,
    domain: EmailDomain,
    association: EmailDomainInstitution,
    now: datetime,
) -> list[str]:
    """Every D2-3 condition for restoring trust to a historical verification; empty = restore."""
    blockers: list[str] = []
    # 1. The original verification was completed, and is still this membership's current claim.
    if (
        membership is None
        or membership.verified_at is None
        or membership.current_verification_id != record.id
        or membership.verified_at != record.verified_at
        or membership.verified_email_hash != record.email_hash
    ):
        blockers.append("not the completed current claim")
    # 2. The recorded domain and institution match the approved association.
    if record.university_id != association.university_id or (
        membership is not None and membership.university_id != association.university_id
    ):
        blockers.append("institution mismatch")
    if not domain_matches(record.domain, domain.domain, allow_subdomains=domain.allow_subdomains):
        blockers.append("domain mismatch")
    # 3. Still valid under expiration and revocation rules.
    if (
        domain.status is not EmailDomainStatus.APPROVED
        or association.status is not DomainAssociationStatus.APPROVED
    ):
        blockers.append("domain or association not approved")
    # D4d-2: an expired record is restorable only as a historical alumni verification: recorded
    # as enrolled/alumni at verification, the member is an alum now, within the grace period.
    if (
        record.expires_at is not None
        and record.expires_at <= now
        and not (
            membership is not None
            and trust.alumni_extension_eligible(
                record.relationship_at_verification,
                membership.relationship_type,
                record.expires_at,
                now,
            )
        )
    ):
        blockers.append("expired")
    # 4. Evidence supports the institution-domain relationship (demo fixtures stand in for it
    #    only where demo data is allowed: approve_demo_fixture checked that).
    if domain.source is not EmailDomainSource.DEMO_SEED:
        shared = association.scope is DomainAssociationScope.SHARED
        if not await has_qualifying_evidence(
            db,
            domain,
            university_id=None if shared else association.university_id,
            group_id=association.group_id if shared else None,
        ):
            blockers.append("no qualifying evidence")
    # 5. No security suspension or conflicting affiliation.
    if membership is not None and membership.verification_state is VerificationState.SUSPENDED:
        blockers.append("suspended")
    if await is_sanctioned_identifier(db, SANCTIONED_KIND, record.email_hash):
        blockers.append("address sanctioned")
    conflict = await db.scalar(
        select(
            exists().where(
                UniversityMembership.verified_email_hash == record.email_hash,
                UniversityMembership.user_id != record.user_id,
                UniversityMembership.verified_at.is_not(None),
            )
        )
    )
    if conflict:
        blockers.append("address verified by another account")
    return blockers


@staff_action()
async def restore_historical_verifications(
    db: AsyncSession, domain: EmailDomain, university_id: uuid.UUID, actor: User | None
) -> tuple[int, int]:
    """After a domain and association are both approved: restore trust to each pending
    historical verification that meets every D2-3 condition; mark the rest as needing a fresh
    verification (still untrusted). Returns ``(restored, need_fresh_verification)``."""
    association = await _association(db, domain, university_id)
    if (
        association is None
        or association.status is not DomainAssociationStatus.APPROVED
        or domain.status is not EmailDomainStatus.APPROVED
    ):
        return (0, 0)
    records = (
        await db.scalars(
            select(MembershipVerification)
            .where(
                MembershipVerification.university_id == university_id,
                MembershipVerification.state == VerificationRecordState.PENDING_DOMAIN_REVIEW,
            )
            .with_for_update()
        )
    ).all()
    now = datetime.now(UTC)
    await act_as(db, actor, seed=actor is None)
    shared = association.scope is DomainAssociationScope.SHARED
    restored = fresh = 0
    for record in records:
        if not domain_matches(
            record.domain, domain.domain, allow_subdomains=domain.allow_subdomains
        ):
            continue  # belongs to another domain's review
        membership = await db.get(UniversityMembership, record.membership_id, with_for_update=True)
        blockers = await _restore_blockers(db, record, membership, domain, association, now)
        record.state_changed_at = now
        record.state_changed_by_id = actor.id if actor else None
        if blockers:
            record.state_reason = VerificationStateReason.NEEDS_FRESH_VERIFICATION
            fresh += 1
            continue
        assert membership is not None
        scope = VerificationScope.SHARED if shared else VerificationScope.INSTITUTION
        record.state = VerificationRecordState.TRUSTED
        record.state_reason = None
        record.scope = scope
        record.group_id = association.group_id if shared else None
        record.email_domain_id = domain.id
        membership.verification_state = VerificationState.TRUSTED
        membership.verification_scope = scope
        restored += 1
        if membership.current_verification_id == record.id:
            await verification_notices.verification_restored(
                db,
                user_id=record.user_id,
                membership_id=record.membership_id,
                university_id=record.university_id,
                domain=record.domain,
            )
    await db.flush()
    if restored or fresh:
        await _event(
            db,
            domain,
            DomainEventType.VERIFICATIONS_RESTORED,
            actor,
            actor_role=None if actor else SEED_ROLE,
            university_id=university_id,
            affected_count=restored,
            reason=f"{fresh} need a fresh verification" if fresh else None,
        )
    return (restored, fresh)


async def _suspend(
    db: AsyncSession,
    domain: EmailDomain,
    university_id: uuid.UUID | None,
    reason: VerificationStateReason,
    actor: User,
) -> int:
    now = datetime.now(UTC)
    await act_as(db, actor)
    live = (
        VerificationRecordState.TRUSTED,
        VerificationRecordState.PENDING_DOMAIN_REVIEW,
    )
    conditions = [
        MembershipVerification.email_domain_id == domain.id,
        MembershipVerification.state.in_(live),
    ]
    if university_id is not None:
        conditions.append(MembershipVerification.university_id == university_id)
    ids = list(
        await db.scalars(
            update(MembershipVerification)
            .where(*conditions)
            .values(
                state=VerificationRecordState.SUSPENDED,
                state_reason=reason,
                state_changed_at=now,
                state_changed_by_id=actor.id,
            )
            .returning(MembershipVerification.id)
            .execution_options(synchronize_session=False)
        )
    )
    if ids:
        paused = (
            await db.execute(
                update(UniversityMembership)
                .where(UniversityMembership.current_verification_id.in_(ids))
                .values(verification_state=VerificationState.SUSPENDED)
                .returning(
                    UniversityMembership.user_id,
                    UniversityMembership.id,
                    UniversityMembership.university_id,
                    UniversityMembership.verified_domain,
                )
                .execution_options(synchronize_session=False)
            )
        ).all()
        # D4-11: each member whose current claim was paused is told (nothing about why).
        for user_id, membership_id, member_university_id, verified_domain in paused:
            await verification_notices.verification_suspended(
                db,
                user_id=user_id,
                membership_id=membership_id,
                university_id=member_university_id,
                domain=verified_domain or domain.domain,
            )
    await _event(
        db,
        domain,
        DomainEventType.VERIFICATIONS_SUSPENDED,
        actor,
        university_id=university_id,
        affected_count=len(ids),
        reason=reason.value,
    )
    return len(ids)


@staff_action()
async def restore_verification(
    db: AsyncSession, record: MembershipVerification, actor: User
) -> None:
    """Review queue: restore one suspended verification. Only when its domain (a live record of
    the same name) and association are approved again and every D2-3 condition holds; otherwise
    the member must verify again."""
    _require_staff(actor, admin=True)
    if record.state is not VerificationRecordState.SUSPENDED:
        raise ConflictError(
            "Only a suspended verification can be restored.", code="verification_state_conflict"
        )
    domain: EmailDomain | None = None
    for candidate in await db.scalars(
        select(EmailDomain).where(EmailDomain.status == EmailDomainStatus.APPROVED)
    ):
        if domain_matches(
            record.domain, candidate.domain, allow_subdomains=candidate.allow_subdomains
        ) and (domain is None or len(candidate.domain) > len(domain.domain)):
            domain = candidate
    association = await _association(db, domain, record.university_id) if domain else None
    if domain is not None and association is not None:
        # D4d-8: hold the domain and link against a concurrent revocation (lock order: domain,
        # link, membership), then re-read them: the checks below use the latest committed state.
        await coordination.lock_domain(db, domain.id, share=True)
        await coordination.lock_link(db, domain.id, record.university_id, share=True)
        await db.refresh(domain)
        await db.refresh(association)
    membership = await db.get(UniversityMembership, record.membership_id, with_for_update=True)
    if domain is None or association is None:
        raise ConflictError(
            "This domain isn't approved for the institution, so the member needs to verify again.",
            code="fresh_verification_required",
        )
    # The suspension itself is what's being reviewed, so it isn't a blocker here.
    blockers = [
        b
        for b in await _restore_blockers(
            db, record, membership, domain, association, datetime.now(UTC)
        )
        if b != "suspended"
    ]
    if blockers:
        raise ConflictError(
            "This verification can't be restored (" + ", ".join(blockers) + "); the member needs "
            "to verify again.",
            code="fresh_verification_required",
        )
    assert membership is not None
    await act_as(db, actor)
    shared = association.scope is DomainAssociationScope.SHARED
    scope = VerificationScope.SHARED if shared else VerificationScope.INSTITUTION
    record.state = VerificationRecordState.TRUSTED
    record.state_reason = VerificationStateReason.STAFF_RESTORED
    record.state_changed_at = datetime.now(UTC)
    record.state_changed_by_id = actor.id
    record.email_domain_id = domain.id
    record.scope = scope
    record.group_id = association.group_id if shared else None
    membership.verification_state = VerificationState.TRUSTED
    membership.verification_scope = scope
    await db.flush()
    await _event(
        db, domain, DomainEventType.VERIFICATION_RESTORED, actor, university_id=record.university_id
    )
    if membership.current_verification_id == record.id:
        await verification_notices.verification_restored(
            db,
            user_id=record.user_id,
            membership_id=record.membership_id,
            university_id=record.university_id,
            domain=record.domain,
        )


@staff_action()
async def clear_verification(
    db: AsyncSession, record: MembershipVerification, actor: User, reason: str | None = None
) -> None:
    """Review queue: end a suspended or pending verification. The history row stays
    (``cleared``); the membership's current claim is emptied so the member can verify again."""
    _require_staff(actor, admin=True)
    if record.state not in (
        VerificationRecordState.SUSPENDED,
        VerificationRecordState.PENDING_DOMAIN_REVIEW,
    ):
        raise ConflictError(
            "Only a suspended or pending verification can be cleared.",
            code="verification_state_conflict",
        )
    await act_as(db, actor)
    record.state = VerificationRecordState.CLEARED
    record.state_reason = VerificationStateReason.STAFF_CLEARED
    record.state_changed_at = datetime.now(UTC)
    record.state_changed_by_id = actor.id
    membership = await db.get(UniversityMembership, record.membership_id, with_for_update=True)
    if membership is not None and membership.current_verification_id == record.id:
        # D4c-5: a neutral notice with guidance, never the reason or the evidence.
        await verification_notices.verification_cleared(
            db,
            user_id=record.user_id,
            membership_id=record.membership_id,
            university_id=record.university_id,
            domain=record.domain,
        )
        membership.verified_at = None
        membership.verification_expires_at = None
        membership.verification_method = None
        membership.verified_domain = None
        membership.verified_email_hash = None
        membership.verification_state = None
        membership.verification_scope = None
        membership.verification_relationship = None
        membership.current_verification_id = None
    await db.flush()
    if record.email_domain_id is not None:
        domain = await db.get(EmailDomain, record.email_domain_id)
        if domain is not None:
            await _event(
                db,
                domain,
                DomainEventType.VERIFICATION_CLEARED,
                actor,
                university_id=record.university_id,
                reason=reason.strip()[:1000] if reason else None,
            )


# --- Member requests -------------------------------------------------------------------------


async def request_domain(
    db: AsyncSession, user: User, university_id: uuid.UUID, raw: str
) -> DomainRequest:
    """ "My school uses this domain": stores the domain only. Creates (or links) a ``discovered``
    candidate and a proposed association, never anything trusted. One open request per member,
    institution and domain (the existing one is returned). Rate-limited at the API (D4)."""
    name = normalize_domain(raw)
    _assert_not_blocked(name)
    existing = await db.scalar(
        select(DomainRequest).where(
            DomainRequest.user_id == user.id,
            DomainRequest.university_id == university_id,
            DomainRequest.domain == name,
            DomainRequest.status == DomainRequestStatus.OPEN,
        )
    )
    if existing is not None:
        return existing
    domain = await live_domain(db, name)
    revoked = await unresolved_revocation(db, name) if domain is None else None
    if revoked is not None:
        # D4c-2: no new candidate over a revocation. The request is kept against the revoked
        # record, where staff see it as a request to reconsider; nothing else changes.
        request = DomainRequest(
            user_id=user.id, university_id=university_id, domain=name, email_domain_id=revoked.id
        )
        db.add(request)
        await db.flush()
        return request
    if domain is None:
        domain = await discover_domain(
            db, name, source=EmailDomainSource.MEMBER_REQUEST, university_id=university_id
        )
    else:
        await propose_association(db, domain, university_id)
    request = DomainRequest(
        user_id=user.id, university_id=university_id, domain=name, email_domain_id=domain.id
    )
    db.add(request)
    await db.flush()
    return request


@staff_action()
async def decide_domain_request(
    db: AsyncSession,
    request: DomainRequest,
    actor: User,
    *,
    accepted: bool,
    decision: DomainRequestDecision,
) -> None:
    _require_staff(actor)
    if request.status is not DomainRequestStatus.OPEN:
        raise ConflictError("This request was already decided.", code="request_state_conflict")
    request.status = DomainRequestStatus.ACCEPTED if accepted else DomainRequestStatus.DECLINED
    request.decision_reason = decision
    request.decided_at = datetime.now(UTC)
    request.decided_by_id = actor.id
    await db.flush()
    if not accepted:
        await verification_notices.requests_declined(db, [request])
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action=f"domain_request.{request.status.value}",
        target_type="domain_request",
        target_id=request.id,
        details={"domain": request.domain, "decision": decision.value},
    )
