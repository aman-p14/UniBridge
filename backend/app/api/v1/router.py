"""Aggregates every v1 router under the /api/v1 prefix."""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    catalog,
    connections,
    discovery,
    health,
    memberships,
    messages,
    notifications,
    profiles,
    questions,
    safety,
    saved,
    universities,
    users,
)

api_router = APIRouter()
for module in (
    health,
    auth,
    users,
    catalog,
    universities,
    memberships,
    profiles,
    discovery,
    connections,
    messages,
    questions,
    saved,
    notifications,
    safety,
    admin,
):
    api_router.include_router(module.router)
