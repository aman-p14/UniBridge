"""Postgres-backed fixed-window rate limiting, shared by every API instance.

    await rate_limit.check("login_ip", client_ip(request))
    await rate_limit.check("login_email", email_digest)

Each increment runs in its *own* short transaction (atomic ``INSERT ... ON CONFLICT DO
UPDATE ... RETURNING``) and commits immediately, independent of the request transaction. A
failed login or wrong code therefore still counts, wherever in the handler the check runs.
Always check limits *before* expensive work (password hashing, emails).
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import RateLimitedError
from app.core.security import constant_time_equals
from app.db.session import get_sessionmaker
from app.models.ops import RateLimitBucket


@dataclass(frozen=True)
class RateLimit:
    limit: int
    window_seconds: int


HOUR = 3600
DAY = 86400

# Central catalogue so limits are easy to review and tune. Keys are "<name>:<subject>".
LIMITS: dict[str, RateLimit] = {
    # Authentication (per IP and per account identifier; same key whether or not it exists)
    "register_ip": RateLimit(10, HOUR),
    "login_ip": RateLimit(30, 900),
    "login_email": RateLimit(10, 900),
    "forgot_password_ip": RateLimit(10, HOUR),
    "forgot_password_email": RateLimit(3, HOUR),
    "reset_password_ip": RateLimit(20, HOUR),
    "verify_email_ip": RateLimit(30, HOUR),
    "resend_verification_user": RateLimit(5, HOUR),
    "change_password_user": RateLimit(5, 900),
    "change_email_user": RateLimit(5, HOUR),
    "delete_account_user": RateLimit(5, 900),
    "reauth_user": RateLimit(10, 900),
    "confirm_email_change_ip": RateLimit(20, HOUR),
    # Institutional verification
    "staff_domain_write": RateLimit(600, HOUR),  # staff review actions (runaway-script guard)
    "staff_directory_write": RateLimit(600, HOUR),  # directory review and publication
    "staff_directory_import": RateLimit(30, HOUR),  # IPEDS uploads (dry runs, applies)
    "membership_verification_user": RateLimit(6, HOUR),
    "membership_verification_address": RateLimit(3, DAY),
    "verification_confirm_user": RateLimit(20, HOUR),
    "verification_delivery_user": RateLimit(600, HOUR),  # D4e-5: the dialog polls
    "domain_request_user": RateLimit(5, DAY),  # D4c-1: review requests per member
    "domain_request_ip": RateLimit(20, DAY),  # and per network (sock-puppet bursts)
    # Staff passkeys (stage C): sign-in and enrollment per network, ceremonies per staff member.
    "staff_sign_in_ip": RateLimit(30, 900),
    "staff_ceremony_user": RateLimit(60, 900),
    # People data (anti-scraping)
    "people_search_user": RateLimit(60, HOUR),
    "profile_view_user": RateLimit(200, DAY),
    "recommendations_user": RateLimit(120, HOUR),
    # Social writes
    "connection_request_user": RateLimit(40, DAY),
    "message_user": RateLimit(120, HOUR),
    "message_burst_user": RateLimit(20, 60),  # flooding: at most 20 messages a minute
    "conversation_open_user": RateLimit(60, HOUR),
    "question_user": RateLimit(10, HOUR),
    "answer_user": RateLimit(30, HOUR),
    "vote_user": RateLimit(120, HOUR),
    "content_edit_user": RateLimit(60, HOUR),  # editing questions and answers
    "report_user": RateLimit(15, HOUR),
    "block_user": RateLimit(60, HOUR),
    "course_create_user": RateLimit(20, DAY),
    "skill_create_user": RateLimit(50, DAY),
    "university_suggestion_user": RateLimit(5, DAY),
    # D4e-2: provider delivery webhooks (bursts of bounces are normal; guessing isn't)
    "email_webhook_ip": RateLimit(1200, 60),
    "email_webhook_auth_failure_ip": RateLimit(10, 900),
}

# Tests replace this with a factory bound to the test transaction (see tests/conftest.py).
session_factory: Callable[[], AsyncSession] | None = None


def _new_session() -> AsyncSession:
    if session_factory is not None:
        return session_factory()
    return get_sessionmaker()()


def client_ip(request: Request) -> str:
    """The end user's IP, normalized for keying (IPv6 grouped by /64).

    The Next.js proxy forwards the real client address in ``X-UB-Client-IP`` together with
    ``X-UB-Proxy-Secret``; the header is trusted only when the secret matches. Otherwise the
    socket peer is used (never a client-controlled ``X-Forwarded-For``).
    """
    settings = get_settings()
    raw = request.client.host if request.client else "unknown"
    secret = settings.proxy_shared_secret
    if secret and constant_time_equals(request.headers.get("x-ub-proxy-secret"), secret):
        raw = request.headers.get("x-ub-client-ip", raw).strip() or raw
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:64]
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


async def enforce_rate_limit(key: str, *, limit: int, window_seconds: int) -> None:
    if not get_settings().rate_limit_enabled:
        return
    now = datetime.now(UTC)
    epoch = int(now.timestamp())
    window_start = datetime.fromtimestamp(epoch - epoch % window_seconds, tz=UTC)
    stmt = (
        insert(RateLimitBucket)
        .values(key=key[:200], window_start=window_start, count=1)
        .on_conflict_do_update(
            index_elements=[RateLimitBucket.key, RateLimitBucket.window_start],
            set_={"count": RateLimitBucket.count + 1},
        )
        .returning(RateLimitBucket.count)
    )
    async with _new_session() as session:
        count = (await session.execute(stmt)).scalar_one()
        await session.commit()
    if count > limit:
        reset_at = window_start + timedelta(seconds=window_seconds)
        raise RateLimitedError(retry_after_seconds=int((reset_at - now).total_seconds()) + 1)


async def check(name: str, subject: str | object) -> None:
    """Apply the named limit from ``LIMITS`` to ``subject`` (an IP, user id or digest)."""
    rule = LIMITS[name]
    await enforce_rate_limit(
        f"{name}:{subject}", limit=rule.limit, window_seconds=rule.window_seconds
    )
