"""University directory endpoints: search, suggestions, detail, courses and saving.

Static ``/universities/...`` routes are declared before ``/universities/{slug}``.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Path, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession, OptionalUser, VerifiedUser
from app.api.v1.catalog import SearchQuery, clean_query
from app.core import rate_limit
from app.core.enums import InstitutionControl, InstitutionLevel
from app.core.exceptions import NotFoundError
from app.models.university import University
from app.schemas.catalog import CourseCard
from app.schemas.common import Page
from app.schemas.universities import (
    ProgramOut,
    UniversityCard,
    UniversityDetail,
    UniversityProgramsOut,
    UniversitySuggestionCreate,
)
from app.services import catalog as catalog_service
from app.services import ipeds_programs
from app.services import universities as universities_service
from app.services.universities import UniversitySort
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["universities"])


@router.get("/universities", summary="Search universities")
async def search_universities(
    db: DbSession,
    user: OptionalUser,
    params: PageParamsDep,
    q: SearchQuery = None,
    country: Annotated[str | None, Query(pattern=r"^[A-Za-z]{2}$")] = None,
    state: Annotated[str | None, Query(max_length=100)] = None,
    major_id: uuid.UUID | None = None,
    has_contributors: bool = False,
    exclude_saved: Annotated[
        bool, Query(description="Hide universities I saved (requires sign-in)")
    ] = False,
    sort: UniversitySort = "relevance",
    level: Annotated[
        InstitutionLevel | None, Query(description="Highest level offered (official data)")
    ] = None,
    control: Annotated[
        InstitutionControl | None, Query(description="Public or private (official data)")
    ] = None,
) -> Page[UniversityCard]:
    """Active universities. ``q`` matches partial names, short names and aliases ("dal" finds
    Dallas) and full-text terms; ``relevance`` falls back to name order without ``q``. ``state``
    takes a postal code or a name. ``level`` and ``control`` match official (IPEDS) attributes
    only, so records without them are left out when either is set."""
    return await universities_service.search_universities(
        db,
        viewer_id=user.id if user else None,
        params=params,
        q=clean_query(q),
        country=country,
        state=clean_query(state),
        major_id=major_id,
        has_contributors=has_contributors,
        exclude_saved=exclude_saved,
        sort=sort,
        level=level,
        control=control,
    )


@router.post(
    "/universities/suggestions",
    status_code=status.HTTP_201_CREATED,
    summary="Suggest a missing university",
)
async def suggest_university(
    payload: UniversitySuggestionCreate, db: DbSession, user: VerifiedUser
) -> UniversityDetail:
    """Creates a pending university for admin review; the suggester can add an affiliation
    with it right away. Nobody else sees it until it is approved."""
    await rate_limit.check("university_suggestion_user", user.id)
    university = await universities_service.suggest_university(db, user, payload)
    await db.commit()
    return await universities_service.build_university_detail(db, university, user.id)


@router.get("/saved/universities", summary="List my saved universities")
async def list_saved_universities(
    db: DbSession, user: CurrentUser, params: PageParamsDep
) -> Page[UniversityCard]:
    """Most recently saved first. Universities deactivated since are left out."""
    return await universities_service.list_saved_universities(db, user.id, params)


@router.get("/universities/{university_id:uuid}/courses", summary="List a university's courses")
async def list_university_courses(
    university_id: uuid.UUID,
    db: DbSession,
    user: OptionalUser,
    params: PageParamsDep,
    q: SearchQuery = None,
) -> Page[CourseCard]:
    """Approved courses (plus the viewer's own pending submissions) with question counts and
    student counts (null when fewer than 5)."""
    return await catalog_service.list_university_courses(
        db, university_id, viewer_id=user.id if user else None, params=params, q=clean_query(q)
    )


@router.get(
    "/universities/{university_id:uuid}/programs",
    response_model=UniversityProgramsOut,
    summary="Official programs the university reported to IPEDS",
)
async def list_university_programs(
    university_id: uuid.UUID, db: DbSession
) -> UniversityProgramsOut:
    """Published programs from IPEDS Completions: awards reported for one award year, by CIP
    2020 program and award level. Not a statement that a program admits students now."""
    university = await db.get(University, university_id)
    if university is None or not university.is_active:
        raise NotFoundError("This university isn't available.")
    programs = await ipeds_programs.published_programs(db, university_id)
    releases = sorted({(p.source_release, p.award_year) for p in programs})
    return UniversityProgramsOut(
        source_release=releases[-1][0] if releases else None,
        award_year=releases[-1][1] if releases else None,
        total=len(programs),
        items=[
            ProgramOut(
                cip_code=p.cip_code,
                title=p.cip_title,
                award_level=p.award_level,
                award=p.award_label,
                undergraduate=p.undergraduate,
                completions=p.first_major_completions,
            )
            for p in programs
        ],
    )


@router.post(
    "/universities/{university_id:uuid}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Save a university",
)
async def save_university(university_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Idempotent."""
    await universities_service.save_university(db, user.id, university_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/universities/{university_id:uuid}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unsave a university",
)
async def unsave_university(university_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Idempotent."""
    await universities_service.unsave_university(db, user.id, university_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/universities/{slug}", summary="Get a university")
async def get_university(
    slug: Annotated[str, Path(max_length=80)], db: DbSession, user: OptionalUser
) -> UniversityDetail:
    """Detail with majors, counts, and (when signed in) ``is_saved`` and the viewer's own
    affiliation. ``data_source`` tells the UI to label demo data."""
    return await universities_service.get_university_detail(db, slug, user.id if user else None)
