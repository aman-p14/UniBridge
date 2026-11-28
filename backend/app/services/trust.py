"""The one policy for whether a membership's verification counts (D2, PD-4, PD-13, D2-4).

Two levels, each with a Python form (for loaded rows) and an SQL form (for queries); tests assert
they agree:

* **trusted institutional email affiliation** (``is_trusted`` / ``trusted_clause``): the
  member's control of a mailbox at an approved domain is currently trusted. This includes an
  approved shared district/system domain. It is what a verification badge shows (the badge names
  the domain) and what general, campus-independent features use: the "verified school email
  only" filter when no specific campus is selected. It needs:
  - ``verified_at`` set and ``verification_state = 'trusted'`` (``pending_domain_review`` and
    ``suspended`` never count: legacy claims awaiting review, and claims through a revoked
    domain or association);
  - unexpired, or the member is an alum (alumni often lose their inbox, so a past verification
    keeps counting, labelled with its date).
* **trusted campus-specific affiliation** (``is_campus_trusted`` / ``campus_trusted_clause``):
  trusted **and** proven for this specific institution, i.e. not through a shared district/system
  domain (PD-13: the campus is then self-reported). Used for everything that speaks for one
  campus: campus email-verified counts, the "verified only" filter within a selected campus,
  campus-only ("my university community") profile visibility, and being treated as a peer of
  that campus's students when asking questions.

Neither level is needed for ordinary discovery or connection requests: those depend on opt-in,
account email confirmation, visibility, blocks and moderation, which are unchanged, so a member
verified through a shared domain is discoverable and can connect like anyone else.
``verified_filter_clause`` picks the level for the verified-only filter.

``verification_status`` is what the API reports. Pending and suspended claims are reported as
``unverified`` (no API change in D2); the accurate internal state stays in ``verification_state``.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import and_, func, or_
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import (
    MembershipRelationship,
    VerificationScope,
    VerificationState,
    VerificationStatus,
)

if TYPE_CHECKING:
    from app.models.membership import UniversityMembership


def _unexpired(membership: UniversityMembership, now: datetime) -> bool:
    expires = membership.verification_expires_at
    return expires is None or expires > now


def verification_status(membership: UniversityMembership, now: datetime) -> VerificationStatus:
    if (
        membership.verified_at is None
        or membership.verification_state is not VerificationState.TRUSTED
    ):
        return VerificationStatus.UNVERIFIED
    if not _unexpired(membership, now):
        return VerificationStatus.EXPIRED
    return VerificationStatus.VERIFIED


def is_trusted(membership: UniversityMembership, now: datetime) -> bool:
    if (
        membership.verified_at is None
        or membership.verification_state is not VerificationState.TRUSTED
    ):
        return False
    return _unexpired(membership, now) or (
        membership.relationship_type is MembershipRelationship.ALUMNI
    )


def is_campus_trusted(membership: UniversityMembership, now: datetime) -> bool:
    return (
        is_trusted(membership, now)
        and membership.verification_scope is not VerificationScope.SHARED
    )


def trusted_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return and_(
        membership.verified_at.is_not(None),
        membership.verification_state == VerificationState.TRUSTED,
        or_(
            membership.verification_expires_at.is_(None),
            membership.verification_expires_at > func.now(),
            membership.relationship_type == MembershipRelationship.ALUMNI,
        ),
    )


def matches_verified_filter(
    membership: UniversityMembership, now: datetime, *, campus_selected: bool
) -> bool:
    """The "verified school email only" filter: campus-specific when a campus is selected."""
    return is_campus_trusted(membership, now) if campus_selected else is_trusted(membership, now)


def verified_filter_clause(
    membership: type[UniversityMembership], *, campus_selected: bool
) -> ColumnElement[bool]:
    return campus_trusted_clause(membership) if campus_selected else trusted_clause(membership)


def campus_trusted_clause(membership: type[UniversityMembership]) -> ColumnElement[bool]:
    return and_(
        trusted_clause(membership),
        membership.verification_scope != VerificationScope.SHARED,
    )
