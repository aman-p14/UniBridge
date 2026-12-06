"""The staff service (security plan, stage C): every moderator and administrator route, behind
passkey-authenticated staff sessions, on its own database credential (``unibridge_staff``).

Run it with ``python -m app --service staff``. The admin routes are the same code the public API
used to serve; here ``get_auth_context`` (and so ``ModeratorUser``, ``AdminUser``,
``StepUpAdmin`` and ``CurrentAuth``) comes from the staff session instead of the public one.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.dependencies import get_auth_context
from app.api.staff_dependencies import get_staff_auth_context
from app.api.v1.router import staff_router
from app.db.session import get_engine
from app.main import build_app
from app.services import directory_jobs
from app.services.staff_context import current_staff_session

SHUTDOWN_GRACE_SECONDS = 20.0


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        # A deploy or restart: let a running import job finish briefly, then cancel it (its
        # transaction rolls back; the job then reads as interrupted and can be started again).
        await directory_jobs.shutdown(grace=SHUTDOWN_GRACE_SECONDS)
        await get_engine().dispose()


class StaffProofScope:
    """Each request starts with no staff session proof and leaves none behind."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        token = current_staff_session.set(None)
        try:
            await self.app(scope, receive, send)
        finally:
            current_staff_session.reset(token)


def create_staff_app() -> FastAPI:
    app = build_app(
        title="UniBridge staff API",
        summary="Moderation and administration, for staff signed in with a passkey.",
        router=staff_router,
        lifespan=lifespan,
    )
    app.dependency_overrides[get_auth_context] = get_staff_auth_context
    app.add_middleware(StaffProofScope)
    return app


app = create_staff_app()
