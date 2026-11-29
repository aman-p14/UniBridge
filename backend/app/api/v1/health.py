"""Health checks: liveness at /health, readiness (DB round-trip) at /api/v1/health.

In staging and production, readiness also fails while the database holds demo or fictional data
(``app.services.production_data``), so a deployment with sample universities or people never
becomes ready. The response shape is unchanged; the categories found are logged as counts.
"""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.dependencies import DbSession
from app.core.config import get_settings
from app.schemas.common import APIModel
from app.services.production_data import demo_data_findings, security_setting_findings

logger = logging.getLogger("app.readiness")

# A clean result is reused briefly so frequent probes don't repeat the scan. A failing one isn't:
# the probe keeps failing (and logging) until the data is gone.
CLEAN_RESULT_TTL_SECONDS = 60.0
_clean_until = 0.0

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
    global _clean_until
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "down"})
    if get_settings().is_deployed and time.monotonic() >= _clean_until:
        findings = await security_setting_findings(db) + await demo_data_findings(db)
        if findings:
            logger.error(
                "Not ready: demo or fictional data in a deployed database: %s",
                "; ".join(f"{f.category}: {f.count}" for f in findings),
            )
            return JSONResponse(status_code=503, content={"status": "degraded", "database": "ok"})
        _clean_until = time.monotonic() + CLEAN_RESULT_TTL_SECONDS
    return HealthOut(status="ok", database="ok")
