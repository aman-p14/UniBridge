"""Aggregates the v1 routers under the /api/v1 prefix: ``api_router`` for the public API and
``staff_router`` for the staff service (security plan, stage C). The public API serves no
staff route."""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    admin_directory,
    admin_domains,
    admin_programs,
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
    staff_auth,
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
    email_events,
):
    api_router.include_router(module.router)

staff_router = APIRouter()
for module in (staff_auth, admin, admin_domains, admin_directory, admin_programs):
    staff_router.include_router(module.router)
