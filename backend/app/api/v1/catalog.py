"""Catalog endpoints: majors, interests, skills, courses and the email-domain hint."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import DbSession, OptionalUser, VerifiedUser
from app.core import rate_limit
from app.core.text import clean_single_line
from app.schemas.catalog import (
    CourseCreate,
    CourseDetail,
    CourseOut,
    EmailDomainCheck,
    InterestGroup,
)
from app.schemas.common import Page
from app.schemas.refs import MajorRef, SkillRef
from app.services import catalog as catalog_service
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["catalog"])

SearchQuery = Annotated[str | None, Query(max_length=100, description="Typeahead text")]


def clean_query(q: str | None) -> str | None:
    """Normalize a typeahead query; blank means "no query"."""
    if q is None:
        return None
    return clean_single_line(q) or None


@router.get("/majors", summary="Search majors")
async def list_majors(
    db: DbSession, params: PageParamsDep, q: SearchQuery = None
) -> Page[MajorRef]:
    """Paged majors; ``q`` matches anywhere in the name, best matches first."""
    return await catalog_service.list_majors(db, q=clean_query(q), params=params)


@router.get("/interests", summary="List interests by category")
async def list_interests(db: DbSession) -> list[InterestGroup]:
    """The curated interest list, grouped by category."""
    return await catalog_service.list_interest_groups(db)


@router.get("/skills", summary="Search skills")
async def list_skills(
    db: DbSession, user: OptionalUser, params: PageParamsDep, q: SearchQuery = None
) -> Page[SkillRef]:
    """Curated skills and skills used by several members (plus the viewer's own)."""
    return await catalog_service.list_skills(
        db, viewer_id=user.id if user else None, q=clean_query(q), params=params
    )


@router.get("/courses", summary="Search courses")
async def list_courses(
    db: DbSession,
    user: OptionalUser,
    params: PageParamsDep,
    university_id: uuid.UUID | None = None,
    q: SearchQuery = None,
) -> Page[CourseOut]:
    """``q`` matches a course code prefix ("cs3345", "CS 33") or the title. Only approved
    courses, plus the viewer's own submissions awaiting review."""
    return await catalog_service.list_courses(
        db,
        viewer_id=user.id if user else None,
        params=params,
        university_id=university_id,
        q=clean_query(q),
    )


@router.get("/courses/{course_id:uuid}", summary="Get a course")
async def get_course(course_id: uuid.UUID, db: DbSession, user: OptionalUser) -> CourseDetail:
    """Course detail with its question count and (when at least 5) student count."""
    return await catalog_service.get_course_detail(db, course_id, user.id if user else None)


@router.post("/courses", status_code=status.HTTP_201_CREATED, summary="Submit a missing course")
async def create_course(
    payload: CourseCreate, response: Response, db: DbSession, user: VerifiedUser
) -> CourseOut:
    """Requires an enrolled or alumni affiliation with the university. New courses stay hidden
    from others until a moderator approves them; an existing course is returned with 200."""
    await rate_limit.check("course_create_user", user.id)
    course, created = await catalog_service.create_course(db, user, payload)
    await db.commit()
    if not created:
        response.status_code = status.HTTP_200_OK
    return course


@router.get("/email-domains/check", summary="Check whether an email is institutional")
async def check_email_domain(
    db: DbSession, email: Annotated[str, Query(min_length=1, max_length=320)]
) -> EmailDomainCheck:
    """Registration hint: suggest a personal address when this one belongs to a university."""
    return await catalog_service.check_email_domain(db, email)
