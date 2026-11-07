"""Student discovery: search, recommendations, and university/course student lists."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DbSession, VerifiedUser
from app.core import rate_limit
from app.core.config import get_settings
from app.core.enums import (
    AcademicYear,
    ConnectionGoal,
    MembershipRelationship,
    MentorshipPreference,
)
from app.core.text import clean_single_line
from app.models.user import User
from app.repositories.discovery_queries import DiscoveryFilters, MembershipFilter
from app.schemas.common import Page
from app.schemas.discovery import Recommendations, RecommendationScope, SearchSort, StudentCard
from app.services import discovery as discovery_service
from app.utilities.pagination import PageParams, PageParamsDep

router = APIRouter(tags=["discovery"])


@dataclass(frozen=True)
class SearchParams:
    q: str | None
    major_id: uuid.UUID | None
    academic_year: AcademicYear | None
    relationships: tuple[MembershipRelationship, ...] | None
    interest_ids: tuple[uuid.UUID, ...]
    skill_ids: tuple[uuid.UUID, ...]
    goals: tuple[ConnectionGoal, ...]
    is_transfer: bool | None
    mentorship: MentorshipPreference | None
    available_to_help: bool | None
    sort: SearchSort

    def to_filters(
        self,
        *,
        university_id: uuid.UUID | None = None,
        verified_only: bool = False,
        course_id: uuid.UUID | None = None,
    ) -> DiscoveryFilters:
        return DiscoveryFilters(
            q=self.q,
            membership=MembershipFilter(
                university_ids=(university_id,) if university_id else None,
                major_id=self.major_id,
                relationships=self.relationships,
                is_transfer=self.is_transfer,
                verified_only=verified_only,
            ),
            academic_year=self.academic_year,
            course_id=course_id,
            interest_ids=self.interest_ids,
            skill_ids=self.skill_ids,
            goals=self.goals,
            mentorship=self.mentorship,
            available_to_help=self.available_to_help,
        )


def _search_params(
    q: Annotated[
        str | None, Query(max_length=100, description="Name, headline, bio, clubs, projects")
    ] = None,
    major_id: uuid.UUID | None = None,
    academic_year: AcademicYear | None = None,
    relationship: Annotated[list[MembershipRelationship] | None, Query(max_length=5)] = None,
    interest_ids: Annotated[
        list[uuid.UUID] | None, Query(max_length=20, description="Any of these")
    ] = None,
    skill_ids: Annotated[
        list[uuid.UUID] | None, Query(max_length=20, description="Any of these")
    ] = None,
    goals: Annotated[
        list[ConnectionGoal] | None, Query(max_length=7, description="Any of these")
    ] = None,
    is_transfer: bool | None = None,
    mentorship: Annotated[
        MentorshipPreference | None,
        Query(description="offering/seeking also match members who chose both"),
    ] = None,
    available_to_help: bool | None = None,
    sort: SearchSort = SearchSort.RELEVANCE,
) -> SearchParams:
    cleaned = clean_single_line(q) if q else ""
    return SearchParams(
        q=cleaned or None,
        major_id=major_id,
        academic_year=academic_year,
        relationships=tuple(dict.fromkeys(relationship)) if relationship else None,
        interest_ids=tuple(dict.fromkeys(interest_ids or ())),
        skill_ids=tuple(dict.fromkeys(skill_ids or ())),
        goals=tuple(dict.fromkeys(goals or ())),
        is_transfer=is_transfer,
        mentorship=mentorship,
        available_to_help=available_to_help,
        sort=sort,
    )


SearchParamsDep = Annotated[SearchParams, Depends(_search_params)]


async def _search_page(
    db: DbSession,
    user: User,
    filters: DiscoveryFilters,
    search: SearchParams,
    params: PageParams,
) -> Page[StudentCard]:
    offset = min(params.offset, get_settings().people_search_max_offset)
    cards, total = await discovery_service.search_students(
        db,
        user,
        filters,
        recent=search.sort is SearchSort.RECENT,
        limit=params.limit,
        offset=offset,
    )
    return Page[StudentCard](items=cards, total=total, limit=params.limit, offset=offset)


@router.get("/students/search", response_model=Page[StudentCard], summary="Search students")
async def search_students(
    db: DbSession,
    user: VerifiedUser,
    search: SearchParamsDep,
    params: PageParamsDep,
    university_id: uuid.UUID | None = None,
    course_id: uuid.UUID | None = None,
    verified_only: bool = False,
) -> Page[StudentCard]:
    """Discoverable members, scored and explained. All membership filters apply to the same
    public membership. The offset is capped (people endpoints)."""
    await rate_limit.check("people_search_user", user.id)
    filters = search.to_filters(
        university_id=university_id, verified_only=verified_only, course_id=course_id
    )
    return await _search_page(db, user, filters, search, params)


@router.get(
    "/students/recommendations",
    response_model=Recommendations,
    summary="Recommended students",
)
async def recommended_students(
    db: DbSession,
    user: VerifiedUser,
    university_id: uuid.UUID | None = None,
    scope: RecommendationScope | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> Recommendations:
    """Members accepting requests that you aren't connected to (or pending with), best first.
    ``university_id`` wins over ``scope``; without either, recommendations are overall."""
    await rate_limit.check("recommendations_user", user.id)
    if university_id is not None:
        await discovery_service.require_university(db, user.id, university_id)
    return await discovery_service.recommend_students(
        db, user, university_id=university_id, scope=scope, limit=limit
    )


@router.get(
    "/universities/{university_id:uuid}/students",
    response_model=Page[StudentCard],
    summary="Students at a university",
)
async def university_students(
    university_id: uuid.UUID,
    db: DbSession,
    user: VerifiedUser,
    search: SearchParamsDep,
    params: PageParamsDep,
    verified_only: bool = True,
) -> Page[StudentCard]:
    """Members with a public membership at this university (verified ones by default)."""
    await rate_limit.check("people_search_user", user.id)
    await discovery_service.require_university(db, user.id, university_id)
    filters = search.to_filters(university_id=university_id, verified_only=verified_only)
    return await _search_page(db, user, filters, search, params)


@router.get(
    "/courses/{course_id:uuid}/students",
    response_model=Page[StudentCard],
    summary="Students who took a course",
)
async def course_students(
    course_id: uuid.UUID,
    db: DbSession,
    user: VerifiedUser,
    search: SearchParamsDep,
    params: PageParamsDep,
    university_id: uuid.UUID | None = None,
    verified_only: bool = False,
) -> Page[StudentCard]:
    """Members who completed or are taking this course and show their courses to you."""
    await rate_limit.check("people_search_user", user.id)
    await discovery_service.require_course(db, user.id, course_id)
    filters = search.to_filters(
        university_id=university_id, verified_only=verified_only, course_id=course_id
    )
    return await _search_page(db, user, filters, search, params)
