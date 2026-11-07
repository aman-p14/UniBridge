"""``POST /onboarding/complete``: every onboarding step applied in one transaction.

* Memberships are upserted per (user, university); "considered" universities (prospective,
  applied, admitted) are also saved. The primary is the explicit choice, else the current
  primary, else the first enrolled/alumni affiliation, else the first one. New memberships
  are public only when they are the primary enrolled/alumni affiliation (D12) unless the
  request says otherwise. The active context becomes the primary membership.
* New courses (only at universities where the user is enrolled/alumni after this request)
  are created hidden and user-submitted, like ``POST /courses``; an existing course is reused.
* Lists left out of the request keep their current values; ``[]`` clears them.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import rate_limit
from app.core.db_errors import conflict_from_integrity_error
from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    PRE_ENROLLMENT_RELATIONSHIPS,
    ContentStatus,
    CourseStatus,
    DataSource,
)
from app.core.exceptions import BadRequestError
from app.models.membership import UniversityMembership
from app.models.saved import SavedUniversity
from app.models.university import Course, Major, University
from app.models.user import User
from app.schemas.onboarding import OnboardingComplete, OnboardingMembership
from app.services import profiles as profile_service

UM = UniversityMembership


def _choose_primary(
    memberships: list[OnboardingMembership], existing_primary_university: uuid.UUID | None
) -> uuid.UUID | None:
    explicit = next((m.university_id for m in memberships if m.is_primary), None)
    if explicit is not None:
        return explicit
    if existing_primary_university is not None:
        return existing_primary_university
    experienced = next(
        (m.university_id for m in memberships if m.relationship in EXPERIENCED_RELATIONSHIPS),
        None,
    )
    if experienced is not None:
        return experienced
    return memberships[0].university_id if memberships else None


async def _validate_references(db: AsyncSession, user: User, payload: OnboardingComplete) -> None:
    university_ids = {m.university_id for m in payload.memberships}
    transfer_ids = {
        m.transferred_from_university_id
        for m in payload.memberships
        if m.transferred_from_university_id is not None
    }
    rows = (
        await db.execute(
            select(University.id, University.is_active, University.created_by_id).where(
                University.id.in_(university_ids | transfer_ids)
            )
        )
    ).all()
    usable = {row.id for row in rows if row.is_active or row.created_by_id == user.id}
    known = {row.id for row in rows}
    if not university_ids <= usable or not transfer_ids <= known:
        raise BadRequestError(
            "One of the selected universities isn't available.", code="unknown_university"
        )
    major_ids = {m.major_id for m in payload.memberships if m.major_id is not None}
    if major_ids:
        found = set((await db.execute(select(Major.id).where(Major.id.in_(major_ids)))).scalars())
        if found != major_ids:
            raise BadRequestError(
                "Some of the selected majors aren't available.", code="unknown_major"
            )


async def complete_onboarding(db: AsyncSession, user: User, payload: OnboardingComplete) -> None:
    """Apply onboarding. Services never commit: the route commits once."""
    now = datetime.now(UTC)
    await _validate_references(db, user, payload)
    # Plain column reads (no ORM identities), so later reads see fresh rows.
    existing = (
        await db.execute(
            select(UM.id, UM.university_id, UM.relationship_type, UM.is_primary).where(
                UM.user_id == user.id
            )
        )
    ).all()
    payload_universities = {m.university_id for m in payload.memberships}
    experienced_universities = {
        m.university_id for m in payload.memberships if m.relationship in EXPERIENCED_RELATIONSHIPS
    } | {
        row.university_id
        for row in existing
        if row.relationship_type in EXPERIENCED_RELATIONSHIPS
        and row.university_id not in payload_universities
    }
    if any(c.university_id not in experienced_universities for c in payload.new_courses):
        raise BadRequestError(
            "You can only add new courses at universities you attend or attended.",
            code="course_university_not_allowed",
        )

    # Rate limits before any write.
    for _ in payload.new_courses:
        await rate_limit.check("course_create_user", user.id)
    skill_ids = (
        await profile_service.resolve_skill_ids(db, user.id, payload.skills)
        if payload.skills is not None
        else None
    )

    # 1. Memberships (+ considered universities saved).
    existing_primary = next((row for row in existing if row.is_primary), None)
    primary_university = _choose_primary(
        payload.memberships, existing_primary.university_id if existing_primary else None
    )
    membership_ids = {row.university_id: row.id for row in existing}
    for item in payload.memberships:
        values = {
            "relationship_type": item.relationship,
            "major_id": item.major_id,
            "start_year": item.start_year,
            "graduation_year": item.graduation_year,
            "is_transfer": item.is_transfer,
            "transferred_from_university_id": item.transferred_from_university_id,
        }
        default_public = (
            item.university_id == primary_university
            and item.relationship in EXPERIENCED_RELATIONSHIPS
        )
        updates = {**values, "updated_at": func.now()}
        if item.is_public is not None:
            updates["is_public"] = item.is_public
        stmt = (
            insert(UM)
            .values(
                user_id=user.id,
                university_id=item.university_id,
                is_primary=False,
                is_public=item.is_public if item.is_public is not None else default_public,
                **values,
            )
            .on_conflict_do_update(index_elements=[UM.user_id, UM.university_id], set_=updates)
            .returning(UM.id)
        )
        membership_ids[item.university_id] = (await db.execute(stmt)).scalar_one()
    considered = [
        m.university_id
        for m in payload.memberships
        if m.relationship in PRE_ENROLLMENT_RELATIONSHIPS
    ]
    if considered:
        await db.execute(
            insert(SavedUniversity)
            .values([{"user_id": user.id, "university_id": uid} for uid in considered])
            .on_conflict_do_nothing()
        )
    primary_id = membership_ids.get(primary_university) if primary_university else None
    if primary_id is not None:
        try:
            async with db.begin_nested():
                await db.execute(
                    update(UM)
                    .where(UM.user_id == user.id, UM.is_primary.is_(True), UM.id != primary_id)
                    .values(is_primary=False)
                    .execution_options(synchronize_session=False)
                )
                await db.execute(
                    update(UM)
                    .where(UM.id == primary_id, UM.user_id == user.id)
                    .values(is_primary=True)
                    .execution_options(synchronize_session=False)
                )
        except IntegrityError as exc:  # a concurrent request changed the primary
            raise conflict_from_integrity_error(exc) from exc

    # 2. Courses (new submissions are hidden until a moderator approves them).
    new_entries: dict[uuid.UUID, tuple[CourseStatus, str | None]] = {}
    for new in payload.new_courses:
        created = (
            await db.execute(
                insert(Course)
                .values(
                    university_id=new.university_id,
                    subject=new.subject,
                    number=new.number,
                    title=new.title,
                    data_source=DataSource.USER_SUBMITTED,
                    status=ContentStatus.HIDDEN,
                    created_by_id=user.id,
                )
                .on_conflict_do_nothing(
                    index_elements=[Course.university_id, Course.subject, Course.number]
                )
                .returning(Course.id)
            )
        ).scalar_one_or_none()
        if created is None:  # already in the catalog: reuse it
            created = (
                await db.execute(
                    select(Course.id).where(
                        Course.university_id == new.university_id,
                        Course.subject == new.subject,
                        Course.number == new.number,
                    )
                )
            ).scalar_one()
        new_entries[created] = (new.status, new.term)
    if payload.courses is not None or new_entries:
        entries = {c.course_id: (c.status, c.term) for c in payload.courses or []}
        entries.update(new_entries)
        await profile_service.replace_courses(
            db,
            user.id,
            entries,
            trusted_ids=set(new_entries),
            replace=payload.courses is not None,
        )

    # 3. Majors, interests, skills.
    if payload.intended_major_ids is not None:
        await profile_service.replace_intended_majors(db, user.id, payload.intended_major_ids)
    if payload.interest_ids is not None:
        await profile_service.replace_interests(db, user.id, payload.interest_ids)
    if skill_ids is not None:
        await profile_service.replace_skills(db, user.id, skill_ids)

    # 4. Profile, preferences, account.
    profile = await profile_service.load_profile(db, user.id)
    if payload.academic_year is not None:
        profile.academic_year = payload.academic_year
    if payload.connection_goals is not None:
        profile.connection_goals = [g.value for g in dict.fromkeys(payload.connection_goals)]
    if payload.mentorship is not None:
        profile.mentorship = payload.mentorship
    if payload.available_to_help is not None:
        profile.available_to_help = payload.available_to_help
    prefs = await profile_service.load_preferences(db, user.id)
    for name, value in payload.preferences.model_dump(exclude_none=True).items():
        setattr(prefs, name, value)
    if primary_id is not None:
        prefs.active_membership_id = primary_id
    user.onboarding_goals = [g.value for g in dict.fromkeys(payload.goals)]
    if user.onboarding_completed_at is None:
        user.onboarding_completed_at = now
    await db.flush()
