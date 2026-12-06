"""``python -m app``: run the API server with the settings it depends on.

Use this instead of calling ``uvicorn`` directly (locally, in the E2E suite and in production), so
the keep-alive setting below can't be forgotten.
"""

from __future__ import annotations

import argparse

import uvicorn

# Idle keep-alive connections must outlive the Next.js proxy's (about 5 s). With uvicorn's default
# of 5 s both sides race to close an idle connection, and a proxied request occasionally fails
# with ECONNRESET ("Something went wrong on our side"). See README.md (Running it locally).
KEEP_ALIVE_SECONDS = 75


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app", description="Run the UniBridge API.")
    parser.add_argument(
        "--host", default="127.0.0.1", help="Interface to bind (default: 127.0.0.1)"
    )
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument(
        "--service",
        choices=("public", "staff"),
        default="public",
        help="public API (default) or the staff service (security plan, stage C)",
    )
    parser.add_argument(
        "--reload", action="store_true", help="Restart on code changes (development)"
    )
    parser.add_argument(
        "--workers", type=int, default=1, help="Worker processes (not with --reload)"
    )
    args = parser.parse_args(argv)
    uvicorn.run(
        "app.staff_main:app" if args.service == "staff" else "app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        workers=None if args.reload else args.workers,
        timeout_keep_alive=KEEP_ALIVE_SECONDS,
        # Only the Next.js proxy reaches the APIs, and it sends the client address itself
        # (X-UB-Client-IP with the shared secret). Never take the peer from X-Forwarded-For, even
        # where the host sets FORWARDED_ALLOW_IPS=* (Render's Python default).
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
