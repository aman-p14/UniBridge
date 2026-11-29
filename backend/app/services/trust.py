"""The one policy for whether a membership's verification counts (D2, PD-4, PD-13, D2-4, D4d).

Every level has a Python form (for loaded rows) and an SQL form (for queries); tests assert they
agree on the full matrix.

**Current verification** (``is_active`` / ``active_clause``): the member controls a mailbox at an
approved domain *now*. It needs ``verified_at`` set, ``verification_state = 'trusted'``
(``pending_domain_review`` and ``suspended`` never count) and an unexpired ``expires_at``. There's
no alumni exemption: an alum's verification is current only within its normal validity.

**Historical alumni verification** (``is_alumni_extended`` / ``alumni_extended_clause``, D4d-2): a
trusted claim past ``expires_at`` keeps a *labelled, historical* standing only when all hold:

- the relationship recorded at verification (``verification_relationship``) is ``enrolled`` or
  ``alumni``: legacy claims have none (D4d-1), and claims made as an applicant never qualify;
- the member is ``alumni`` now;
- now is before ``expires_at + ALUMNI_GRACE_YEARS`` (at most 5; calendar years, as PostgreSQL's
  ``interval '1 year'``: Feb 29 + 1 year = Feb 28);
- the claim is still trusted (a revoked domain or link suspends it at once, D4d-5).

The clock and the recorded relationship can't be changed after the fact (database rules), so
editing a profile never revives or extends anything.

**Institution trust** (``is_trusted`` / ``trusted_clause``) = current **or** historical alumni.
It's what the verification badge shows (labelled current or historical) and the profile
completion check. **It never grants anything campus-specific.**

**Campus trust** (``is_campus_trusted`` / ``campus_trusted_clause``) = **current** verification,
not through a shared district/system domain (PD-13). Everything that speaks for a campus or
counts verified members uses it: community visibility, connection eligibility, verified-contributor
counts, and the "verified only" filters (D4d-3: a filter called "verified" means current).

Ordinary and alumni discovery need neither: they depend on opt-in, account email confirmation,
visibility, blocks and moderation; historical alumni appear there with their labelled badge.

``verification_status`` (API): ``verified`` = current; ``expired`` = trusted but past
``expires_at`` (including historical alumni); otherwise ``unverified``.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import and_, func, or_
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.core.enums import (
    MembershipRelationship,
    VerificationScope,
    VerificationState,
    VerificationStatus,
)

if TYPE_CHECKING:
    from app.models.membership import UniversityMembership

# Relationships at verification time that can earn the alumni extension (D4d-2).
EXTENSION_ELIGIBLE_AT_VERIFICATION = (
    MembershipRelationship.ENROLLED,
    MembershipRelationship.ALUMNI,
)


def grace_years() -> int:
    return get_settings().alumni_grace_years


def add_years(moment: datetime, years: int) -> datetime:
    """Calendar years, as PostgreSQL adds ``interval 'N years'`` (Feb 29 -> Feb 28)."""
    try:
        return moment.replace(year=moment.year + years)
    except ValueError:  # Feb 29 in a non-leap target year
        return moment.replace(year=moment.year + years, day=28)


def extension_ends_at(expires_at: datetime | None) -> datetime | None:
    return add_years(expires_at, grace_years()) if expires_at is not None else None


def _is_trusted_state(membership: UniversityMembership) -> bool:
    return (
        membership.verified_at is not None
        and membership.verification_state is VerificationState.TRUSTED
    )


def _unexpired(membership: UniversityMembership, now: datetime) -> bool:
    expires = membership.verification_expires_at
    return expires is None or expires > now


def alumni_extension_eligible(
    relationship_at_verification: MembershipRelationship | None,
    relationship_now: MembershipRelationship,
    expires_at: datetime | None,
    now: datetime,
) -> bool:
    """The D4d-2 conditions on their own (also used by restores and the expiry notice)."""
    if expires_at is None or expires_at > now:
        return False
    if relationship_at_verification not in EXTENSION_ELIGIBLE_AT_VERIFICATION:
        return False
    if relationship_now is not MembershipRelationship.ALUMNI:
        return False
    return now < add_years(expires_at, grace_years())


# --- Python forms ---------------------------------------------------------------------------


def is_active(membership: UniversityMembership, now: datetime) -> bool:
    return _is_trusted_state(membership) and _unexpired(membership, now)


def is_alumni_extended(membership: UniversityMembership, now: datetime) -> bool:
    return _is_trusted_state(membership) and alumni_extension_eligible(
        membership.verification_relationship,
        membership.relationship_type,
        membership.verification_expires_at,
        now,
    )


def is_trusted(membership: UniversityMembership, now: datetime) -> bool:
    return is_active(membership, now) or is_alumni_extended(membership, now)


def is_campus_trusted(membership: UniversityMembership, now: datetime) -> bool:
    return (
        is_active(membership, now) and membership.verification_scope is not VerificationScope.SHARED
    )


def verification_status(membership: UniversityMembership, now: datetime) -> VerificationStatus:
    if not _is_trusted_state(membership):
        return VerificationStatus.UNVERIFIED
    if not _unexpired(membership, now):
        return VerificationStatus.EXPIRED
    return VerificationStatus.VERIFIED


def matches_verified_filter(
    membership: UniversityMembership, now: datetime, *, campus_selected: bool
) -> bool:
    """The "verified school email only" filter: current verification; campus-specific (not a
    shared domain) when a campus is selected. Historical alumni verifications never match."""
    return is_campus_trusted(membership, now) if campus_selected else is_active(membership, now)


# --- SQL forms ------------------------------------------------------------------------------


def _trusted_state_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return and_(
        membership.verified_at.is_not(None),
        membership.verification_state == VerificationState.TRUSTED,
    )


def active_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return and_(
        _trusted_state_clause(membership),
        or_(
            membership.verification_expires_at.is_(None),
            membership.verification_expires_at > func.now(),
        ),
    )


def alumni_extended_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return and_(
        _trusted_state_clause(membership),
        membership.verification_expires_at <= func.now(),
        membership.verification_relationship.in_(EXTENSION_ELIGIBLE_AT_VERIFICATION),
        membership.relationship_type == MembershipRelationship.ALUMNI,
        membership.verification_expires_at + func.make_interval(grace_years()) > func.now(),
    )


def trusted_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return or_(active_clause(membership), alumni_extended_clause(membership))


def campus_trusted_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return and_(
        active_clause(membership),
        membership.verification_scope != VerificationScope.SHARED,
    )


def verified_filter_clause(
    membership: type[UniversityMembership], *, campus_selected: bool
) -> ColumnElement[bool]:
    return campus_trusted_clause(membership) if campus_selected else active_clause(membership)
