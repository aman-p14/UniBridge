"""Pure-ASGI middleware: request context/access logging, security headers, Origin checks,
request body size limits."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.logging import get_request_id, set_request_id

access_logger = logging.getLogger("app.access")

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-site",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"
# Routes that take a file as their body, and their own limit (the global one is 64 KB). Only the
# staff service serves them; the route still checks the size as the body arrives.
_LARGE_BODY_ROUTES = (
    (
        re.compile(
            r"^/api/v1/admin/directory/(?:program-)?imports/(?:dry-run|[0-9a-f-]{36}/apply)$"
        ),
        20 * 1024 * 1024,
    ),
)


def body_limit(method: str, path: str) -> int:
    if method == "POST":
        for pattern, limit in _LARGE_BODY_ROUTES:
            if pattern.match(path):
                return limit
    return get_settings().max_request_body_bytes


async def _send_json_error(send: Send, status: int, code: str, message: str) -> None:
    body = json.dumps(
        {
            "error": {
                "code": code,
                "message": message,
                "details": None,
                "request_id": get_request_id(),
            }
        }
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class RequestContextMiddleware:
    """Assigns a request id, adds security headers and emits one structured access log line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = Headers(scope=scope).get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        set_request_id(request_id)
        # Also on the request state: the catch-all error handler runs outside this middleware
        # (in Starlette's ServerErrorMiddleware), after the context variable has been reset.
        scope.setdefault("state", {})["request_id"] = request_id
        path: str = scope.get("path", "")
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for key, value in SECURITY_HEADERS.items():
                    headers.setdefault(key, value)
                if not path.startswith(_DOCS_PATHS):
                    headers.setdefault("Content-Security-Policy", API_CSP)
                if path.startswith("/api/"):
                    # Responses can depend on the session cookie: never cache in shared caches.
                    if "cache-control" not in headers:
                        headers["Cache-Control"] = "private, no-store"
                    headers.add_vary_header("Cookie")
                if get_settings().secure_cookies:
                    headers.setdefault(
                        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                    )
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            state = scope.get("state") or {}
            access_logger.info(
                "request",
                extra={
                    "method": scope.get("method"),
                    "path": path,  # path only: query strings may carry tokens
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    "user_id": state.get("user_id"),
                },
            )
            set_request_id(None)


class OriginCheckMiddleware:
    """CSRF backstop for every unsafe request (authenticated or not, incl. login/register).

    * ``Origin`` present → must exactly match the allow-list (``null`` is rejected).
    * ``Origin`` absent but ``Sec-Fetch-Site`` present → must be ``same-origin``/``none``.
    * Neither header → a non-browser client (browsers always send one of them), allowed.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("method") in _UNSAFE_METHODS:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            fetch_site = headers.get("sec-fetch-site")
            if origin is not None:
                if origin.rstrip("/") not in _allowed_origins():
                    await _send_json_error(
                        send, 403, "forbidden_origin", "Cross-origin request blocked."
                    )
                    return
            elif fetch_site is not None and fetch_site not in ("same-origin", "none"):
                await _send_json_error(send, 403, "forbidden_origin", "Cross-site request blocked.")
                return
        await self.app(scope, receive, send)


class BodySizeLimitMiddleware:
    """Reject request bodies above ``MAX_REQUEST_BODY_BYTES`` before they are buffered."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = body_limit(scope.get("method", ""), scope.get("path", ""))
        declared = Headers(scope=scope).get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await _send_json_error(send, 413, "payload_too_large", "The request is too large.")
            return

        received = 0
        too_large = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    raise _BodyTooLargeError
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLargeError:
            if too_large:
                await _send_json_error(send, 413, "payload_too_large", "The request is too large.")


class _BodyTooLargeError(Exception):
    pass


def _allowed_origins() -> set[str]:
    settings = get_settings()
    return {*settings.cors_origins, settings.frontend_url.rstrip("/")}
