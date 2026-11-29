"""Own profile, replace-set lists, public profiles, saved profiles and preferences.

Privacy rules come from ``app.services.visibility`` (who may open a profile) and
``app.services.matching.courses_visible_to_viewer`` (who may see someone's courses). Public
profiles use a field allow-list: public affiliations only, ``is_international`` only when
true, courses only when the owner's ``course_visibility`` allows the viewer, never terms.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import rate_limit
from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    ConnectionRequestStatus,
    ContentStatus,
    CourseStatus,
    MembershipRelationship,
    ProfileVisibility,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.membership import UniversityMembership
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationParticipant,
)
from app.models.profile import (
    Interest,
    Skill,
    StudentProfile,
    UserCourse,
    UserIntendedMajor,
    UserInterest,
    UserSkill,
)
from app.models.saved import SavedProfile
from app.models.university import Course, Major
from app.models.user import User, UserPreferences
from app.schemas.common import UserSummary
from app.schemas.profiles import (
    CompletionItem,
    ConnectionStatus,
    MyCourse,
    OwnProfile,
    PreferencesOut,
    PreferencesUpdate,
    ProfileCompletion,
    ProfileUpdate,
    ProjectOut,
    PublicCourse,
    PublicProfile,
    RequestDirection,
    ViewerContext,
)
from app.schemas.refs import CourseRef, InterestRef, MajorRef, SkillRef, UserCourseRef
from app.services.blocks import is_blocked_between
from app.services.connection_rules import CannotRequestReason, evaluate_request
from app.services.eligibility import discoverable_member_clause, suppress_small_count
from app.services.matching import courses_visible_to_viewer
from app.services.membership_reads import (
    list_user_memberships,
    to_membership_out,
    verification_explanations,
)
from app.services.user_summaries import build_user_summaries, public_affiliations
from app.services.visibility import (
    can_view_profile,
    get_connection,
    in_university_community,
    ordered_pair,
    visible_to_viewer_clause,
)
from app.utilities.pagination import PageParams, paginate_scalars
from app.utilities.slugs import slugify

PROFILE_NOT_FOUND = "We couldn't find that profile."
MEMBERSHIP_NOT_FOUND = "We couldn't find that affiliation."

COMPLETION_ITEMS: dict[str, tuple[str, str]] = {
    "display_name": ("Add your name", "Use the name classmates know you by."),
    "headline": ("Add a headline", "One line about you, for example: CS junior into robotics."),
    "bio": ("Write a short bio", "Share what you study and how you can help other students."),
    "membership": (
        "Add a university",
        "Add the universities you attend, attended or are considering.",
    ),
    "major": (
        "Add your major",
        "Set a major on your primary university so students in your field can find you.",
    ),
    "academic_year": ("Add your academic year", "It helps students at the same stage find you."),
    "interests": ("Pick at least 3 interests", "Shared interests power your recommendations."),
    "skills": ("Add a skill", "Skills help classmates find study partners and teammates."),
    "courses": ("Add your courses", "Courses connect you with classmates and future students."),
    "verification": (
        "Verify your university email",
        "A verified badge helps students trust your experience.",
    ),
    "connection_goals": (
        "Choose your connection goals",
        "Tell others what kind of connections you're looking for.",
    ),
    "discovery": (
        "Choose whether students can find you",
        "Decide whether you appear in student search and recommendations.",
    ),
}


# --- Own profile -----------------------------------------------------------------------


def compute_completion(
    *,
    profile: StudentProfile,
    memberships: Sequence[UniversityMembership],
    interest_count: int,
    skill_count: int,
    course_count: int,
    discoverable: bool,
    onboarding_completed: bool,
    now: datetime,
) -> ProfileCompletion:
    """Server-side profile checklist; conditional items only count when they apply."""
    experienced = any(m.relationship_type in EXPERIENCED_RELATIONSHIPS for m in memberships)
    enrolled = any(m.relationship_type == MembershipRelationship.ENROLLED for m in memberships)
    primary = next(
        (m for m in memberships if m.is_primary), memberships[0] if memberships else None
    )
    checks: list[tuple[str, bool]] = [
        ("display_name", bool(profile.display_name and profile.display_name.strip())),
        ("headline", bool(profile.headline)),
        ("bio", bool(profile.bio)),
        ("membership", bool(memberships)),
        ("major", primary is not None and primary.major_id is not None),
    ]
    if experienced:
        checks.append(("academic_year", profile.academic_year is not None))
    checks += [("interests", interest_count >= 3), ("skills", skill_count >= 1)]
    if enrolled:
        checks.append(("courses", course_count >= 1))
    if experienced:
        checks.append(
            (
                "verification",
                any(
                    m.relationship_type in EXPERIENCED_RELATIONSHIPS
                    and m.has_trusted_verification(now)
                    for m in memberships
                ),
            )
        )
    checks += [
        ("connection_goals", bool(profile.connection_goals)),
        # No separate "chosen" flag exists: completing onboarding (which asks) or opting in counts.
        ("discovery", discoverable or onboarding_completed),
    ]
    done = sum(1 for _, ok in checks if ok)
    return ProfileCompletion(
        percent=done * 100 // len(checks),
        missing=[
            CompletionItem(key=key, label=COMPLETION_ITEMS[key][0], hint=COMPLETION_ITEMS[key][1])
            for key, ok in checks
            if not ok
        ],
    )


async def load_profile(db: AsyncSession, user_id: uuid.UUID) -> StudentProfile:
    # populate_existing refreshes server-generated values (updated_at) after an earlier flush.
    return (
        await db.execute(
            select(StudentProfile)
            .where(StudentProfile.user_id == user_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def load_preferences(db: AsyncSession, user_id: uuid.UUID) -> UserPreferences:
    return (
        await db.execute(
            select(UserPreferences)
            .where(UserPreferences.user_id == user_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def list_interests(db: AsyncSession, user_id: uuid.UUID) -> list[InterestRef]:
    rows = await db.execute(
        select(Interest)
        .join(UserInterest, UserInterest.interest_id == Interest.id)
        .where(UserInterest.user_id == user_id)
        .order_by(Interest.name, Interest.id)
    )
    return [InterestRef.model_validate(i) for i in rows.scalars()]


async def list_skills(db: AsyncSession, user_id: uuid.UUID) -> list[SkillRef]:
    rows = await db.execute(
        select(Skill)
        .join(UserSkill, UserSkill.skill_id == Skill.id)
        .where(UserSkill.user_id == user_id)
        .order_by(Skill.name, Skill.id)
    )
    return [SkillRef.model_validate(s) for s in rows.scalars()]


async def _course_rows(db: AsyncSession, user_id: uuid.UUID) -> list[Any]:
    return list(
        (
            await db.execute(
                select(UserCourse.status, UserCourse.term, Course)
                .join(Course, Course.id == UserCourse.course_id)
                .where(UserCourse.user_id == user_id)
                .order_by(Course.subject, Course.number, Course.id)
            )
        ).all()
    )


async def list_courses(db: AsyncSession, user_id: uuid.UUID) -> list[UserCourseRef]:
    return [
        UserCourseRef(course=CourseRef.model_validate(course), status=status, term=term)
        for status, term, course in await _course_rows(db, user_id)
    ]


async def list_intended_majors(db: AsyncSession, user_id: uuid.UUID) -> list[MajorRef]:
    rows = await db.execute(
        select(Major)
        .join(UserIntendedMajor, UserIntendedMajor.major_id == Major.id)
        .where(UserIntendedMajor.user_id == user_id)
        .order_by(Major.name, Major.id)
    )
    return [MajorRef.model_validate(m) for m in rows.scalars()]


async def build_own_profile(db: AsyncSession, user: User) -> OwnProfile:
    now = datetime.now(UTC)
    profile = await load_profile(db, user.id)
    prefs = await load_preferences(db, user.id)
    interests = await list_interests(db, user.id)
    skills = await list_skills(db, user.id)
    courses = await list_courses(db, user.id)
    majors = await list_intended_majors(db, user.id)
    memberships = await list_user_memberships(db, user.id)
    explained = await verification_explanations(db, memberships, now)
    onboarding_completed = user.onboarding_completed_at is not None
    return OwnProfile(
        user_id=user.id,
        display_name=profile.display_name,
        headline=profile.headline,
        bio=profile.bio,
        pronouns=profile.pronouns,
        academic_year=profile.academic_year,
        is_international=profile.is_international,
        mentorship=profile.mentorship,
        available_to_help=profile.available_to_help,
        availability_note=profile.availability_note,
        connection_goals=list(profile.connection_goals or []),
        clubs=list(profile.clubs or []),
        career_goals=profile.career_goals,
        projects=[ProjectOut.model_validate(p) for p in profile.projects or []],
        status=profile.status,
        interests=interests,
        skills=skills,
        courses=courses,
        intended_majors=majors,
        memberships=[to_membership_out(m, now, explained.get(m.id)) for m in memberships],
        preferences=PreferencesOut.model_validate(prefs),
        onboarding_completed=onboarding_completed,
        onboarding_goals=list(user.onboarding_goals or []),
        completion=compute_completion(
            profile=profile,
            memberships=memberships,
            interest_count=len(interests),
            skill_count=len(skills),
            course_count=len(courses),
            discoverable=prefs.discoverable,
            onboarding_completed=onboarding_completed,
            now=now,
        ),
        updated_at=profile.updated_at,
    )


async def update_profile(db: AsyncSession, user_id: uuid.UUID, data: ProfileUpdate) -> None:
    profile = await load_profile(db, user_id)
    for name in data.model_fields_set:
        value: Any = getattr(data, name)
        if name == "projects":
            value = [
                {
                    "name": project.name,
                    "description": project.description or None,
                    "url": str(project.url) if project.url else None,
                }
                for project in value
            ]
        elif name == "connection_goals":
            value = [goal.value for goal in value]
        elif value == "":
            value = None  # cleared optional text
        setattr(profile, name, value)
    await db.flush()


# --- Replace-set lists (insert ON CONFLICT DO NOTHING + delete the rest: idempotent) ------


async def _require_existing(
    db: AsyncSession, model: Any, ids: Sequence[uuid.UUID], message: str, code: str
) -> None:
    if not ids:
        return
    found = set((await db.execute(select(model.id).where(model.id.in_(ids)))).scalars())
    if len(found) != len(set(ids)):
        raise BadRequestError(message, code=code)


async def _replace_links(
    db: AsyncSession, model: Any, column_name: str, user_id: uuid.UUID, ids: Sequence[uuid.UUID]
) -> None:
    column = getattr(model, column_name)
    if ids:
        await db.execute(
            insert(model)
            .values([{"user_id": user_id, column_name: item} for item in ids])
            .on_conflict_do_nothing()
        )
        stmt = delete(model).where(model.user_id == user_id, column.not_in(list(ids)))
    else:
        stmt = delete(model).where(model.user_id == user_id)
    await db.execute(stmt.execution_options(synchronize_session=False))


async def replace_interests(
    db: AsyncSession, user_id: uuid.UUID, interest_ids: Sequence[uuid.UUID]
) -> None:
    ids = list(dict.fromkeys(interest_ids))
    await _require_existing(
        db, Interest, ids, "Some of the selected interests aren't available.", "unknown_interest"
    )
    await _replace_links(db, UserInterest, "interest_id", user_id, ids)


async def replace_intended_majors(
    db: AsyncSession, user_id: uuid.UUID, major_ids: Sequence[uuid.UUID]
) -> None:
    ids = list(dict.fromkeys(major_ids))
    await _require_existing(
        db, Major, ids, "Some of the selected majors aren't available.", "unknown_major"
    )
    await _replace_links(db, UserIntendedMajor, "major_id", user_id, ids)


async def resolve_skill_ids(
    db: AsyncSession, user_id: uuid.UUID, names: Sequence[str]
) -> list[uuid.UUID]:
    """Map names to skills by slug (then case-insensitive name, curated first); unknown names
    create non-curated skills, rate-limited per created skill. Race-safe via ON CONFLICT."""
    wanted: dict[str, str] = {}
    for name in names:
        wanted.setdefault(slugify(name), name)
    if not wanted:
        return []
    by_lower_name = {name.lower(): slug for slug, name in wanted.items()}
    rows = (
        await db.execute(
            select(Skill.id, Skill.slug, Skill.name, Skill.is_curated).where(
                or_(
                    Skill.slug.in_(list(wanted)),
                    func.lower(Skill.name).in_(list(by_lower_name)),
                )
            )
        )
    ).all()
    resolved: dict[str, uuid.UUID] = {row.slug: row.id for row in rows if row.slug in wanted}
    for row in sorted(rows, key=lambda r: (not r.is_curated, r.slug)):
        slug = by_lower_name.get(row.name.lower())
        if slug is not None and slug not in resolved:
            resolved[slug] = row.id
    missing = [slug for slug in wanted if slug not in resolved]
    for _ in missing:
        await rate_limit.check("skill_create_user", user_id)
    if missing:
        await db.execute(
            insert(Skill)
            .values([{"slug": slug, "name": wanted[slug], "is_curated": False} for slug in missing])
            .on_conflict_do_nothing(index_elements=[Skill.slug])
        )
        created = await db.execute(select(Skill.slug, Skill.id).where(Skill.slug.in_(missing)))
        resolved.update({slug: skill_id for slug, skill_id in created.all()})
    return list(dict.fromkeys(resolved[slug] for slug in wanted if slug in resolved))


async def replace_skills(
    db: AsyncSession, user_id: uuid.UUID, skill_ids: Sequence[uuid.UUID]
) -> None:
    await _replace_links(db, UserSkill, "skill_id", user_id, list(dict.fromkeys(skill_ids)))


async def replace_courses(
    db: AsyncSession,
    user_id: uuid.UUID,
    entries: Mapping[uuid.UUID, tuple[CourseStatus, str | None]],
    *,
    trusted_ids: Collection[uuid.UUID] = (),
    replace: bool = True,
) -> None:
    """Courses must be visible in the catalog, your own submission, or already on your list.
    Status and term are updated for courses you already list."""
    to_check = [cid for cid in entries if cid not in trusted_ids]
    if to_check:
        rows = (
            await db.execute(
                select(Course.id, Course.status, Course.created_by_id).where(
                    Course.id.in_(to_check)
                )
            )
        ).all()
        already_mine = set(
            (
                await db.execute(
                    select(UserCourse.course_id).where(
                        UserCourse.user_id == user_id, UserCourse.course_id.in_(to_check)
                    )
                )
            ).scalars()
        )
        allowed = {
            row.id
            for row in rows
            if row.status == ContentStatus.VISIBLE
            or row.created_by_id == user_id
            or row.id in already_mine
        }
        if len(allowed) != len(to_check):
            raise BadRequestError(
                "Some of the selected courses aren't available.", code="unknown_course"
            )
    ids = list(entries)
    if ids:
        stmt = insert(UserCourse).values(
            [
                {"user_id": user_id, "course_id": cid, "status": status, "term": term or None}
                for cid, (status, term) in entries.items()
            ]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[UserCourse.user_id, UserCourse.course_id],
                set_={"status": stmt.excluded.status, "term": stmt.excluded.term},
            )
        )
    if replace:
        await _delete_other_courses(db, user_id, ids)


async def _delete_other_courses(
    db: AsyncSession, user_id: uuid.UUID, keep: Sequence[uuid.UUID]
) -> None:
    stmt = delete(UserCourse).where(UserCourse.user_id == user_id)
    if keep:
        stmt = stmt.where(UserCourse.course_id.not_in(list(keep)))
    await db.execute(stmt.execution_options(synchronize_session=False))


async def list_my_courses(db: AsyncSession, user_id: uuid.UUID) -> list[MyCourse]:
    rows = await _course_rows(db, user_id)
    course_ids = [course.id for _, _, course in rows]
    counts: dict[uuid.UUID, int] = {}
    if course_ids:
        peer = aliased(UserCourse)
        result = await db.execute(
            select(peer.course_id, func.count(func.distinct(peer.user_id)))
            .select_from(peer)
            .join(User, User.id == peer.user_id)
            .join(UserPreferences, UserPreferences.user_id == User.id)
            .join(StudentProfile, StudentProfile.user_id == User.id)
            .where(
                peer.course_id.in_(course_ids),
                peer.user_id != user_id,
                discoverable_member_clause(datetime.now(UTC)),
                UserPreferences.course_visibility == ProfileVisibility.MEMBERS,
            )
            .group_by(peer.course_id)
        )
        counts = {course_id: int(count) for course_id, count in result.all()}
    return [
        MyCourse(
            course=CourseRef.model_validate(course),
            status=status,
            term=term,
            peer_count=suppress_small_count(counts.get(course.id, 0)),
        )
        for status, term, course in rows
    ]


# --- Someone else's profile ---------------------------------------------------------------


async def _viewer_context(
    db: AsyncSession, viewer: User, owner_id: uuid.UUID, connection: Connection | None
) -> ViewerContext:
    low, high = ordered_pair(viewer.id, owner_id)
    pending = (
        await db.execute(
            select(ConnectionRequest.id, ConnectionRequest.sender_id).where(
                ConnectionRequest.status == ConnectionRequestStatus.PENDING,
                ConnectionRequest.pair_low_id == low,
                ConnectionRequest.pair_high_id == high,
            )
        )
    ).first()
    is_saved = bool(
        (
            await db.execute(
                select(
                    exists().where(
                        SavedProfile.user_id == viewer.id, SavedProfile.saved_user_id == owner_id
                    )
                )
            )
        ).scalar()
    )
    conversation_id = (
        await db.execute(
            select(Conversation.id)
            .join(
                ConversationParticipant,
                and_(
                    ConversationParticipant.conversation_id == Conversation.id,
                    ConversationParticipant.user_id == viewer.id,
                ),
            )
            .where(Conversation.direct_key == f"{low}:{high}")
        )
    ).scalar_one_or_none()
    eligibility = await evaluate_request(db, viewer, owner_id)
    context = ViewerContext(
        is_saved=is_saved,
        can_request=eligibility.can_request,
        cannot_request_reason=eligibility.reason,
        can_ask_question=eligibility.can_ask_question,
        conversation_id=conversation_id,
    )
    if connection is not None:
        context.connection_status = ConnectionStatus.CONNECTED
        context.connection_id = connection.id
        context.can_message = not await is_blocked_between(db, viewer.id, owner_id)
    elif pending is not None:
        outgoing = pending.sender_id == viewer.id
        context.connection_status = (
            ConnectionStatus.PENDING_OUTGOING if outgoing else ConnectionStatus.PENDING_INCOMING
        )
        context.pending_request_id = pending.id
        context.request_direction = (
            RequestDirection.OUTGOING if outgoing else RequestDirection.INCOMING
        )
    return context


async def get_public_profile(db: AsyncSession, viewer: User, owner_id: uuid.UUID) -> PublicProfile:
    """404 (same response) for missing, blocked, hidden, suspended or not-visible profiles."""
    if not await can_view_profile(db, viewer.id, owner_id):
        raise NotFoundError(PROFILE_NOT_FOUND)
    row = (
        await db.execute(
            select(StudentProfile, UserPreferences.course_visibility, User.is_demo)
            .join(User, User.id == StudentProfile.user_id)
            .join(UserPreferences, UserPreferences.user_id == StudentProfile.user_id)
            .where(StudentProfile.user_id == owner_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError(PROFILE_NOT_FOUND)
    profile, course_visibility, is_demo = row
    is_self = viewer.id == owner_id
    connection = None if is_self else await get_connection(db, viewer.id, owner_id)

    show_courses = is_self or courses_visible_to_viewer(
        course_visibility, connected=connection is not None, in_community=False
    )
    if not show_courses and course_visibility == ProfileVisibility.UNIVERSITY:
        show_courses = await in_university_community(db, viewer.id, owner_id)
    courses: list[PublicCourse] | None = None
    if show_courses:
        stmt = (
            select(UserCourse.status, Course)
            .join(Course, Course.id == UserCourse.course_id)
            .where(UserCourse.user_id == owner_id)
            .order_by(Course.subject, Course.number, Course.id)
        )
        if not is_self:
            stmt = stmt.where(Course.status == ContentStatus.VISIBLE)
        courses = [
            PublicCourse(
                id=course.id,
                university_id=course.university_id,
                code=course.code,
                title=course.title,
                status=status,
            )
            for status, course in (await db.execute(stmt)).all()
        ]

    context = (
        ViewerContext(cannot_request_reason=CannotRequestReason.SELF)
        if is_self
        else await _viewer_context(db, viewer, owner_id, connection)
    )
    return PublicProfile(
        id=owner_id,
        display_name=profile.display_name,
        headline=profile.headline,
        bio=profile.bio,
        pronouns=profile.pronouns or None,
        academic_year=profile.academic_year,
        is_international=True if profile.is_international else None,
        mentorship=profile.mentorship,
        available_to_help=profile.available_to_help,
        availability_note=profile.availability_note,
        connection_goals=list(profile.connection_goals or []),
        clubs=list(profile.clubs or []),
        career_goals=profile.career_goals,
        projects=[ProjectOut.model_validate(p) for p in profile.projects or []],
        interests=await list_interests(db, owner_id),
        skills=await list_skills(db, owner_id),
        affiliations=(await public_affiliations(db, [owner_id])).get(owner_id, []),
        courses=courses,
        is_demo=is_demo,
        viewer_context=context,
    )


# --- Saved profiles -------------------------------------------------------------------------


async def save_profile(db: AsyncSession, viewer_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    """Idempotent. Only profiles the viewer may open can be saved."""
    if viewer_id == owner_id:
        raise BadRequestError("You can't save your own profile.", code="cannot_save_self")
    if not await can_view_profile(db, viewer_id, owner_id):
        raise NotFoundError(PROFILE_NOT_FOUND)
    try:
        async with db.begin_nested():
            await db.execute(
                insert(SavedProfile)
                .values(user_id=viewer_id, saved_user_id=owner_id)
                .on_conflict_do_nothing()
            )
    except IntegrityError as exc:  # the account was deleted in the meantime
        raise NotFoundError(PROFILE_NOT_FOUND) from exc


async def unsave_profile(db: AsyncSession, viewer_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    await db.execute(
        delete(SavedProfile)
        .where(SavedProfile.user_id == viewer_id, SavedProfile.saved_user_id == owner_id)
        .execution_options(synchronize_session=False)
    )


async def list_saved_profiles(
    db: AsyncSession, viewer_id: uuid.UUID, params: PageParams
) -> tuple[list[UserSummary], int]:
    """Visibility is re-applied at read time: blocked/hidden/no-longer-visible members drop out."""
    stmt = (
        select(SavedProfile.saved_user_id)
        .join(User, User.id == SavedProfile.saved_user_id)
        .join(UserPreferences, UserPreferences.user_id == User.id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .where(SavedProfile.user_id == viewer_id, visible_to_viewer_clause(viewer_id))
        .order_by(SavedProfile.created_at.desc(), SavedProfile.saved_user_id)
    )
    ids, total = await paginate_scalars(db, stmt, params)
    summaries = await build_user_summaries(db, ids, viewer_id=viewer_id)
    return [summaries[i] for i in ids if i in summaries], total


# --- Preferences ----------------------------------------------------------------------------


async def get_preferences(db: AsyncSession, user_id: uuid.UUID) -> PreferencesOut:
    return PreferencesOut.model_validate(await load_preferences(db, user_id))


async def update_preferences(db: AsyncSession, user_id: uuid.UUID, data: PreferencesUpdate) -> None:
    fields = data.model_fields_set
    if "active_membership_id" in fields and data.active_membership_id is not None:
        owned = (
            await db.execute(
                select(UniversityMembership.id).where(
                    UniversityMembership.id == data.active_membership_id,
                    UniversityMembership.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if owned is None:
            raise NotFoundError(MEMBERSHIP_NOT_FOUND)
    prefs = await load_preferences(db, user_id)
    for name in fields:
        setattr(prefs, name, getattr(data, name))
    try:
        await db.flush()
    except IntegrityError as exc:  # composite FK: the membership was deleted meanwhile
        raise NotFoundError(MEMBERSHIP_NOT_FOUND) from exc
