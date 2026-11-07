"""Identity helpers: email canonicalization/normalization, domain matching, effective status."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import and_, or_
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import UserStatus
from app.core.exceptions import BadRequestError
from app.core.security import keyed_digest
from app.models.user import User

GMAIL_DOMAINS = frozenset({"gmail.com", "googlemail.com"})


def canonical_email(email: str) -> str:
    """Canonical identity of a mailbox: lower-cased, ``+tag`` removed, Gmail dots removed.

    Used only for uniqueness (one person, one account); mail is sent to the original address.
    """
    local, _, domain = email.strip().lower().rpartition("@")
    local = local.split("+", 1)[0]
    if domain in GMAIL_DOMAINS:
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


@dataclass(frozen=True)
class InstitutionalEmail:
    address: str  # exact, validated address to send to
    domain: str  # IDNA/ASCII, lower-case
    identity_hash: str  # HMAC of the canonical form (uniqueness across accounts)


def normalize_institutional_email(raw: str) -> InstitutionalEmail:
    """Strictly validate an institutional address.

    ASCII local parts only, no quoted parts / domain literals / display names. The identity hash
    is computed over the canonical form (lower-case, ``+tag`` removed) so ``NetID+1@`` and
    ``netid@`` count as the same mailbox.
    """
    try:
        result = validate_email(
            raw.strip(),
            check_deliverability=False,
            allow_smtputf8=False,
            allow_quoted_local=False,
            allow_domain_literal=False,
            allow_display_name=False,
        )
    except EmailNotValidError as exc:
        raise BadRequestError(
            "Enter a valid university email address.", code="invalid_email"
        ) from exc
    domain = result.ascii_domain.lower()
    local = result.ascii_local_part.lower()  # type: ignore[union-attr]
    canonical = f"{local.split('+', 1)[0]}@{domain}"
    return InstitutionalEmail(
        address=f"{local}@{domain}",
        domain=domain,
        identity_hash=keyed_digest(canonical, purpose="institutional-email"),
    )


def domain_matches(host: str, accepted: str, *, allow_subdomains: bool) -> bool:
    """Exact match, or a true subdomain when allowed. Never suffix/substring matching
    (``evilutdallas.edu`` and ``utdallas.edu.evil.com`` must not match ``utdallas.edu``)."""
    host = host.lower().rstrip(".")
    accepted = accepted.lower().rstrip(".")
    return host == accepted or (allow_subdomains and host.endswith("." + accepted))


def effectively_active_clause(now: datetime) -> ColumnElement[bool]:
    """SQL: the account is active, or its timed restriction/suspension has elapsed."""
    return or_(
        User.status == UserStatus.ACTIVE,
        and_(User.status_until.is_not(None), User.status_until <= now),
    )
