"""Health checks: liveness at /health, readiness (DB round-trip) at /api/v1/health."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.dependencies import DbSession
from app.schemas.common import APIModel

root_router = APIRouter(tags=["health"])
router = APIRouter(tags=["health"])


class HealthOut(APIModel):
    status: str
    database: str | None = None


@root_router.get("/health", response_model=HealthOut, summary="Liveness probe")
async def liveness() -> HealthOut:
    return HealthOut(status="ok")


@router.get(
    "/health",
    response_model=HealthOut,
    summary="Readiness probe (checks the database)",
    responses={503: {"model": HealthOut}},
)
async def readiness(db: DbSession) -> HealthOut | JSONResponse:
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "down"})
    return HealthOut(status="ok", database="ok")
