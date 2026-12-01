"""Aggregates every v1 router under the /api/v1 prefix."""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    admin_domains,
    auth,
    catalog,
    connections,
    discovery,
    domain_requests,
    email_events,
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
    domain_requests,
    profiles,
    discovery,
    connections,
    messages,
    questions,
    saved,
    notifications,
    safety,
    admin,
    admin_domains,
    email_events,
):
    api_router.include_router(module.router)
