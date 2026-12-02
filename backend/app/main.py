"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1 import dev
from app.api.v1.health import root_router as health_root_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    BodySizeLimitMiddleware,
    OriginCheckMiddleware,
    RequestContextMiddleware,
)
from app.db.session import get_engine
from app.schemas.common import ErrorResponse

logger = logging.getLogger("app")

ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    "4XX": {"model": ErrorResponse, "description": "Client error"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    worker_task: asyncio.Task[None] | None = None
    if settings.run_email_worker and not settings.is_test:
        from app.workers.email_worker import run_worker

        worker_task = asyncio.create_task(run_worker(), name="email-worker")
        logger.info("email_worker_started_in_process")
    try:
        yield
    finally:
        if worker_task is not None:
            worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker_task
        await get_engine().dispose()


def create_app() -> FastAPI:
    """The public API (and, in development, the in-process email worker)."""
    app = build_app(
        title="UniBridge API",
        summary="University discovery and student networking.",
        router=api_router,
        lifespan=lifespan,
    )
    # Development/test helpers are mounted only when explicitly enabled (decided at startup).
    if get_settings().dev_endpoints_enabled:
        app.include_router(dev.router, prefix="/api/v1")
    return app


def build_app(*, title: str, summary: str, router: APIRouter, lifespan: Any = None) -> FastAPI:
    """Shared stack for the public API and the staff service: error handlers, CORS, origin
    check, body size limit, trusted hosts, request context and health."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    docs = settings.api_docs_enabled
    app = FastAPI(
        title=title,
        version="0.1.0",
        summary=summary,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    register_exception_handlers(app)
    # Order matters: the last middleware added is the outermost.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            settings.csrf_header_name,
            settings.staff_csrf_header_name,
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID", "Retry-After"],
        max_age=600,
    )
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health_root_router)
    app.include_router(router, prefix="/api/v1", responses=ERROR_RESPONSES)
    return app


app = create_app()
