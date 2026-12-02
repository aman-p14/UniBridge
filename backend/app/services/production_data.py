"""Keeping demo and fictional data out of real deployments.

Two independent safeguards, so neither a wrong ``ENVIRONMENT`` nor a wrong ``DATABASE_URL`` alone
can put demo data into a real database:

* ``demo_data_refusal``: demo data may be *written* only when the environment is development or
  test **and** the database is on this machine (loopback host or a local socket) **and** its name
  doesn't look like a deployed one. Used by every demo-writing entry point (``seed``, the E2E and
  visual-review API launcher via ``seed --demo``).
* ``demo_data_findings``: what demo or fictional data a database *contains*. In staging and
  production any finding fails the readiness probe and the launch gate
  (``python -m app.scripts.check_production_data``). Findings are counts by category only, never
  names or addresses.

"Demo or fictional" means: rows the seed marks ``data_source = demo_seed`` (universities, their
domain associations, programmes and courses), ``demo_seed`` email domains (evidence-free
fixtures) and unreviewed ``legacy`` domains, demo accounts (``is_demo``), anything those accounts
wrote or took part in, and accounts at reserved example/test domains (RFC 2606/6761), which real
people can't receive mail at.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

from sqlalchemy import exists, func, or_, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import Environment, Settings, get_settings
from app.core.enums import DataSource, EmailDomainSource
from app.models.domains import EmailDomain, EmailDomainInstitution
from app.models.membership import UniversityMembership
from app.models.networking import ConnectionRequest, Message
from app.models.qa import Answer, Question
from app.models.university import Course, University, UniversityMajor
from app.models.user import User

DEMO_ENVIRONMENTS = frozenset({Environment.DEVELOPMENT, Environment.TEST})
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
# A database whose name says it is deployed is refused even locally (e.g. a restored dump).
DEPLOYED_NAME_MARKERS = ("prod", "staging", "live")
# Reserved for documentation and testing: nobody can receive mail at these (RFC 2606, RFC 6761).
RESERVED_EMAIL_SUFFIXES = (
    "@example.com",
    "@example.net",
    "@example.org",
    ".example",
    ".test",
    ".invalid",
    ".localhost",
)


class DemoDataRefusedError(RuntimeError):
    """Demo data must not be written to this environment or database."""


def _is_local_host(host: str | None) -> bool:
    if not host:  # no host: a Unix-domain socket on this machine
        return True
    host = host.strip("[]").lower()
    if host in LOCAL_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def demo_data_refusal(settings: Settings, database_url: str | None = None) -> str | None:
    """Why demo data can't be written here, or ``None`` when it can."""
    if settings.environment not in DEMO_ENVIRONMENTS:
        return (
            f"Refusing to write demo data: ENVIRONMENT is {settings.environment.value}. Demo "
            "data is allowed only in development and test."
        )
    try:
        url = make_url(database_url or settings.database_url)
    except ArgumentError:
        return "Refusing to write demo data: DATABASE_URL can't be parsed."
    if not _is_local_host(url.host):
        return (
            f"Refusing to write demo data: the database host {url.host!r} is not on this "
            "machine. Demo data is allowed only in a local database."
        )
    name = (url.database or "").lower()
    if any(marker in name for marker in DEPLOYED_NAME_MARKERS):
        return (
            f"Refusing to write demo data: the database name {url.database!r} looks like a "
            "deployed database."
        )
    return None


def assert_demo_data_allowed(settings: Settings, database_url: str | None = None) -> None:
    reason = demo_data_refusal(settings, database_url)
    if reason is not None:
        raise DemoDataRefusedError(reason)


@dataclass(frozen=True)
class DataFinding:
    category: str
    count: int


def _reserved_email() -> ColumnElement[bool]:
    email = func.lower(User.email)
    return or_(*(email.endswith(suffix) for suffix in RESERVED_EMAIL_SUFFIXES))


def _fictional_user() -> ColumnElement[bool]:
    return or_(User.is_demo.is_(True), _reserved_email())


def _fictional_user_id(column: ColumnElement) -> ColumnElement[bool]:
    return exists().where(User.id == column, _fictional_user())


async def demo_data_findings(db: AsyncSession) -> list[DataFinding]:
    """Counts of demo or fictional rows, by category. Empty means none found."""
    demo_university = exists().where(
        University.id == EmailDomainInstitution.university_id,
        University.data_source == DataSource.DEMO_SEED,
    )
    checks: list[tuple[str, ColumnElement[bool], type]] = [
        ("demo_seed universities", University.data_source == DataSource.DEMO_SEED, University),
        ("domain associations of demo_seed universities", demo_university, EmailDomainInstitution),
        # Evidence-free fixtures (D2-6) and unreviewed pre-D2 domains (PD-15) never belong in a
        # deployed database.
        (
            "demo_seed email domains",
            EmailDomain.source == EmailDomainSource.DEMO_SEED,
            EmailDomain,
        ),
        (
            "unreviewed legacy email domains",
            EmailDomain.source == EmailDomainSource.LEGACY,
            EmailDomain,
        ),
        (
            "demo_seed programmes",
            UniversityMajor.data_source == DataSource.DEMO_SEED,
            UniversityMajor,
        ),
        ("demo_seed courses", Course.data_source == DataSource.DEMO_SEED, Course),
        ("demo accounts", User.is_demo.is_(True), User),
        ("accounts at reserved example or test domains", _reserved_email(), User),
        (
            "affiliations of demo or example accounts",
            _fictional_user_id(UniversityMembership.user_id),
            UniversityMembership,
        ),
        ("questions by demo or example accounts", _fictional_user_id(Question.author_id), Question),
        ("answers by demo or example accounts", _fictional_user_id(Answer.author_id), Answer),
        (
            "connections involving demo or example accounts",
            or_(
                _fictional_user_id(ConnectionRequest.sender_id),
                _fictional_user_id(ConnectionRequest.recipient_id),
            ),
            ConnectionRequest,
        ),
        (
            "messages sent by demo or example accounts",
            _fictional_user_id(Message.sender_id),
            Message,
        ),
    ]
    findings: list[DataFinding] = []
    for category, condition, model in checks:
        count = await db.scalar(select(func.count()).select_from(model).where(condition))
        if count:
            findings.append(DataFinding(category=category, count=int(count)))
    return findings


# Application settings the database triggers trust as authorization context. They must only ever
# be set per transaction by the service layer (``SELECT set_config(..., true)``), never as a
# database, role or connection default: a default would make every transaction look like an
# administrator (or a maintenance job) to the triggers.
AUTHORIZATION_SETTINGS = (
    "unibridge.actor_role",
    "unibridge.audit_maintenance",
    "unibridge.test_clock",
)
# Disposable test databases by name; a deployed database must never be named like one, or the
# D4d test clock (app.models.membership) could be enabled there by a connection that forges both
# markers.
TEST_DATABASE_NAME = r"_(test|e2e)($|_)"


async def security_setting_findings(
    db: AsyncSession, *, deployed: bool | None = None
) -> list[DataFinding]:
    """Persistent defaults for the authorization settings (``ALTER DATABASE/ROLE ... SET``), and
    values already present when this transaction started (e.g. a ``-c`` option in
    DATABASE_URL). Call before anything in the transaction sets them. On a deployed connection
    (D4d), also: the deployed marker is present, the database isn't named like a test database,
    and the verification test clock is off (fails closed if its function is missing)."""
    if deployed is None:
        deployed = get_settings().is_deployed
    findings: list[DataFinding] = []
    if deployed:
        findings += await _deployed_test_clock_findings(db)
    defaults = await db.scalar(
        text(
            "SELECT count(*) FROM pg_db_role_setting s, unnest(s.setconfig) AS c(entry) "
            "WHERE split_part(c.entry, '=', 1) = ANY(:names)"
        ),
        {"names": list(AUTHORIZATION_SETTINGS)},
    )
    if defaults:
        findings.append(
            DataFinding(
                category="database or role defaults for authorization settings", count=int(defaults)
            )
        )
    preset = 0
    for name in AUTHORIZATION_SETTINGS:
        value = await db.scalar(text("SELECT current_setting(:n, true)"), {"n": name})
        if value not in (None, ""):
            preset += 1
    if preset:
        findings.append(
            DataFinding(
                category="authorization settings already set on a new connection", count=preset
            )
        )
    return findings


async def _deployed_test_clock_findings(db: AsyncSession) -> list[DataFinding]:
    findings: list[DataFinding] = []
    # Stage D2: the owner-written marker, never a session setting, says whether it's deployed.
    if await db.scalar(text("SELECT to_regprocedure('unibridge_is_deployed()')")) is None:
        findings.append(DataFinding(category="deployment marker missing (0015)", count=1))
    elif not await db.scalar(text("SELECT unibridge_is_deployed()")):
        findings.append(DataFinding(category="deployed database not marked deployed", count=1))
    name = await db.scalar(text("SELECT current_database()"))
    if name is not None and re.search(TEST_DATABASE_NAME, name):
        findings.append(
            DataFinding(category="deployed database named like a test database", count=1)
        )
    function = await db.scalar(text("SELECT to_regprocedure('unibridge_test_clock_allowed()')"))
    if function is None:
        findings.append(
            DataFinding(category="verification lifecycle rules missing (0013)", count=1)
        )
    elif await db.scalar(text("SELECT unibridge_test_clock_allowed()")):
        findings.append(DataFinding(category="verification test clock enabled", count=1))
    return findings
