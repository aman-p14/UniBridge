"""Provider delivery webhook (D4e-2): ``POST /api/v1/email/events/postmark``.

Postmark doesn't sign webhooks, so the endpoint relies on:

* **HTTP Basic credentials dedicated to this webhook** (``EMAIL_WEBHOOK_CREDENTIALS``, up to
  two pairs during rotation), compared in constant time against every configured pair;
* an **optional IP allowlist** (``EMAIL_WEBHOOK_ALLOWED_NETWORKS``);
* **strict size and schema validation** (64 KB; unknown record types refused);
* **durable deduplication and event-age rules** against replay (``app.services.email_events``);
* rate limits per network, and a tighter one for failed authentication.

Unconfigured (no credentials): 404, as if it didn't exist. Not in the public API schema. Logs
carry the outcome and record type only: never credentials, addresses or payloads.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import ipaddress
import logging
from functools import lru_cache

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.dependencies import DbSession
from app.core import rate_limit
from app.core.config import get_settings, parse_webhook_credentials
from app.services import email_events

logger = logging.getLogger("app.email_events")

router = APIRouter(prefix="/email/events", tags=["email"], include_in_schema=False)

REALM = 'Basic realm="email-events", charset="UTF-8"'


def _error(status: int, code: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code}}, headers=headers)


@lru_cache
def _networks(raw: str | None) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    if not raw or not raw.strip():
        return ()
    return tuple(ipaddress.ip_network(item.strip(), strict=False) for item in raw.split(","))


def _ip_allowed(request: Request, raw: str | None) -> bool:
    networks = _networks(raw)
    if not networks:
        return True
    source = rate_limit.client_ip(request)
    try:
        address = ipaddress.ip_network(source, strict=False)
    except ValueError:
        return False
    return any(
        address.version == network.version and address.subnet_of(network)  # type: ignore[arg-type]
        for network in networks
    )


def _authenticated(header: str | None, pairs: list[tuple[str, str]]) -> bool:
    if not header or not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    user, sep, password = decoded.partition(":")
    if not sep:
        return False
    ok = False
    for expected_user, expected_password in pairs:  # every pair, no early exit
        user_ok = hmac.compare_digest(user.encode(), expected_user.encode())
        password_ok = hmac.compare_digest(password.encode(), expected_password.encode())
        ok |= user_ok & password_ok
    return ok


async def _body(request: Request) -> bytes | None:
    declared = request.headers.get("content-length")
    if declared is not None and (
        not declared.isdigit() or int(declared) > email_events.MAX_PAYLOAD_BYTES
    ):
        return None
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > email_events.MAX_PAYLOAD_BYTES:
            return None
    return bytes(received)


@router.post("/postmark", include_in_schema=False)
async def postmark_event(request: Request, db: DbSession) -> JSONResponse:
    settings = get_settings()
    try:
        pairs = parse_webhook_credentials(settings.email_webhook_credentials)
    except ValueError:
        pairs = []  # deployed settings refuse this; locally, fail closed
    if not pairs:
        return _error(404, "not_found")
    ip = rate_limit.client_ip(request)
    await rate_limit.check("email_webhook_ip", ip)
    if not _ip_allowed(request, settings.email_webhook_allowed_networks):
        logger.warning("email_webhook_refused", extra={"reason": "network"})
        return _error(403, "forbidden")
    if not _authenticated(request.headers.get("authorization"), pairs):
        await rate_limit.check("email_webhook_auth_failure_ip", ip)
        logger.warning("email_webhook_refused", extra={"reason": "credentials"})
        return _error(401, "unauthorized", {"WWW-Authenticate": REALM})
    if "json" not in request.headers.get("content-type", "").lower():
        return _error(415, "unsupported_media_type")
    body = await _body(request)
    if body is None:
        logger.warning("email_webhook_refused", extra={"reason": "too_large"})
        return _error(413, "payload_too_large")
    try:
        event = email_events.parse(body)
    except email_events.InvalidEventError as exc:
        # 422: retrying won't help. Field locations only, never values.
        logger.warning(
            "email_webhook_invalid",
            extra={"record_type": exc.record_type, "fields": exc.locations},
        )
        return _error(422, "invalid_event")
    outcome = await email_events.record(db, event)
    await db.commit()
    logger.info("email_webhook_event", extra={"record_type": event.RecordType, "outcome": outcome})
    return JSONResponse(status_code=200, content={"status": "ok"})
