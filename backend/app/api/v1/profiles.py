"""Profiles, saved profiles, preferences and onboarding."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession, VerifiedUser
from app.core import rate_limit
from app.schemas.common import Page, UserSummary
from app.schemas.onboarding import OnboardingComplete
from app.schemas.profiles import (
    CourseSelection,
    IntendedMajorSelection,
    InterestSelection,
    MyCourse,
    OwnProfile,
    PreferencesOut,
    PreferencesUpdate,
    ProfileUpdate,
    PublicProfile,
    SkillSelection,
)
from app.schemas.refs import InterestRef, MajorRef, SkillRef, UserCourseRef
from app.services import onboarding as onboarding_service
from app.services import profiles as profile_service
from app.utilities.pagination import PageParamsDep

router = APIRouter(tags=["profiles"])


@router.get("/profiles/me", response_model=OwnProfile, summary="Get my full profile")
async def get_my_profile(db: DbSession, user: CurrentUser) -> OwnProfile:
    """Everything about me, including private data and a completion checklist."""
    return await profile_service.build_own_profile(db, user)


@router.patch("/profiles/me", response_model=OwnProfile, summary="Update my profile")
async def update_my_profile(data: ProfileUpdate, db: DbSession, user: CurrentUser) -> OwnProfile:
    await profile_service.update_profile(db, user.id, data)
    await db.commit()
    return await profile_service.build_own_profile(db, user)


@router.put(
    "/profiles/me/interests", response_model=list[InterestRef], summary="Replace my interests"
)
async def replace_my_interests(
    data: InterestSelection, db: DbSession, user: CurrentUser
) -> list[InterestRef]:
    await profile_service.replace_interests(db, user.id, data.interest_ids)
    await db.commit()
    return await profile_service.list_interests(db, user.id)


@router.put("/profiles/me/skills", response_model=list[SkillRef], summary="Replace my skills")
async def replace_my_skills(
    data: SkillSelection, db: DbSession, user: CurrentUser
) -> list[SkillRef]:
    """Unknown names create non-curated skills (rate-limited)."""
    skill_ids = await profile_service.resolve_skill_ids(db, user.id, data.skills)
    await profile_service.replace_skills(db, user.id, skill_ids)
    await db.commit()
    return await profile_service.list_skills(db, user.id)


@router.put(
    "/profiles/me/courses", response_model=list[UserCourseRef], summary="Replace my courses"
)
async def replace_my_courses(
    data: CourseSelection, db: DbSession, user: CurrentUser
) -> list[UserCourseRef]:
    entries = {item.course_id: (item.status, item.term) for item in data.courses}
    await profile_service.replace_courses(db, user.id, entries)
    await db.commit()
    return await profile_service.list_courses(db, user.id)


@router.get("/profiles/me/courses", response_model=list[MyCourse], summary="List my courses")
async def list_my_courses(db: DbSession, user: CurrentUser) -> list[MyCourse]:
    """My courses with ``peer_count`` (other discoverable members listing them; null below 5)."""
    return await profile_service.list_my_courses(db, user.id)


@router.put(
    "/profiles/me/intended-majors",
    response_model=list[MajorRef],
    summary="Replace my intended majors",
)
async def replace_my_intended_majors(
    data: IntendedMajorSelection, db: DbSession, user: CurrentUser
) -> list[MajorRef]:
    await profile_service.replace_intended_majors(db, user.id, data.major_ids)
    await db.commit()
    return await profile_service.list_intended_majors(db, user.id)


@router.get(
    "/profiles/{user_id:uuid}", response_model=PublicProfile, summary="View a member's profile"
)
async def get_profile(user_id: uuid.UUID, db: DbSession, user: VerifiedUser) -> PublicProfile:
    """404 when the profile doesn't exist or isn't visible to you."""
    await rate_limit.check("profile_view_user", user.id)
    return await profile_service.get_public_profile(db, user, user_id)


@router.post(
    "/profiles/{user_id:uuid}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Save a profile",
)
async def save_profile(user_id: uuid.UUID, db: DbSession, user: VerifiedUser) -> Response:
    await profile_service.save_profile(db, user.id, user_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/profiles/{user_id:uuid}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a saved profile",
)
async def unsave_profile(user_id: uuid.UUID, db: DbSession, user: VerifiedUser) -> Response:
    await profile_service.unsave_profile(db, user.id, user_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/saved/profiles", response_model=Page[UserSummary], summary="List saved profiles")
async def list_saved_profiles(
    db: DbSession, user: VerifiedUser, params: PageParamsDep
) -> Page[UserSummary]:
    """Newest first. Profiles that are no longer visible to you are left out."""
    items, total = await profile_service.list_saved_profiles(db, user.id, params)
    return Page[UserSummary](items=items, total=total, limit=params.limit, offset=params.offset)


@router.get("/preferences", response_model=PreferencesOut, summary="Get my preferences")
async def get_preferences(db: DbSession, user: CurrentUser) -> PreferencesOut:
    return await profile_service.get_preferences(db, user.id)


@router.patch("/preferences", response_model=PreferencesOut, summary="Update my preferences")
async def update_preferences(
    data: PreferencesUpdate, db: DbSession, user: CurrentUser
) -> PreferencesOut:
    await profile_service.update_preferences(db, user.id, data)
    await db.commit()
    return await profile_service.get_preferences(db, user.id)


@router.post("/onboarding/complete", response_model=OwnProfile, summary="Complete onboarding")
async def complete_onboarding(
    data: OnboardingComplete, db: DbSession, user: CurrentUser
) -> OwnProfile:
    """All onboarding steps in one transaction; returns the full own profile."""
    await onboarding_service.complete_onboarding(db, user, data)
    await db.commit()
    return await profile_service.build_own_profile(db, user)
