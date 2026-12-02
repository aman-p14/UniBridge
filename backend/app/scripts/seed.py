"""Idempotent seed script.

    python -m app.scripts.seed                  # demo catalog: universities, majors, courses, ...
    python -m app.scripts.seed --demo           # + clearly-labelled demo accounts and questions
    python -m app.scripts.seed --taxonomy-only  # only the neutral lists (majors, interests, skills)

The demo catalog and demo accounts are sample data (``data_source = demo_seed``, ``is_demo``).
They are written only in development or test, to a database on this machine; staging and
production refuse them (``app.services.production_data``). ``--taxonomy-only`` writes no
institutions, people or activity, so it is the only mode allowed there.

Demo accounts have ``is_demo = true`` (shown with a "Demo" badge) and *unverified*
memberships: we never fabricate verification badges.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    AcademicYear,
    CourseStatus,
    DataSource,
    MembershipRelationship,
    MentorshipPreference,
    ProfileVisibility,
    PublicationStatus,
    QuestionCategory,
)
from app.db.session import get_engine
from app.models.membership import UniversityMembership
from app.models.profile import Interest, Skill, StudentProfile, UserCourse, UserInterest, UserSkill
from app.models.qa import Question
from app.models.university import Course, Major, University, UniversityMajor
from app.models.user import UserPreferences
from app.scripts.seed_data import ALL_MAJORS, COURSES, INTERESTS, SKILLS, UNIVERSITIES
from app.services.accounts import create_user_account, get_user_by_email
from app.services.domains import approve_demo_fixture
from app.services.production_data import DemoDataRefusedError, assert_demo_data_allowed
from app.utilities.slugs import slugify

DEMO_PASSWORD = "demo-password-123"  # noqa: S105 - development-only demo accounts


def _assert_demo_target(db: AsyncSession) -> None:
    """Defence in depth: the functions that write demo rows check their own target too."""
    bind = db.get_bind()
    url = getattr(bind, "url", None) or bind.engine.url  # an Engine, or a Connection in tests
    assert_demo_data_allowed(get_settings(), url.render_as_string(hide_password=True))


async def seed_taxonomy(db: AsyncSession) -> dict[str, int]:
    """Neutral reference lists (major names, interests, skills): no institutions or people."""
    counts = {"majors": 0, "interests": 0, "skills": 0}
    existing_majors = set((await db.execute(select(Major.name))).scalars())
    for name, field in ALL_MAJORS.items():
        if name not in existing_majors:
            db.add(Major(name=name, slug=slugify(name), field=field))
            counts["majors"] += 1

    existing_interests = set((await db.execute(select(Interest.slug))).scalars())
    for category, names in INTERESTS.items():
        for name in names:
            if slugify(name) not in existing_interests:
                db.add(Interest(slug=slugify(name), name=name, category=category))
                counts["interests"] += 1

    existing_skills = set((await db.execute(select(Skill.slug))).scalars())
    for name in SKILLS:
        if slugify(name) not in existing_skills:
            db.add(Skill(slug=slugify(name), name=name, is_curated=True))
            counts["skills"] += 1
    await db.flush()
    return counts


async def seed_reference(db: AsyncSession) -> dict[str, int]:
    """The taxonomy plus the demo catalog (sample universities, domains, programmes, courses)."""
    _assert_demo_target(db)
    counts = {"universities": 0, "courses": 0, **await seed_taxonomy(db)}
    majors: dict[str, Major] = {
        m.name: m for m in (await db.execute(select(Major))).scalars().all()
    }

    for seed in UNIVERSITIES:
        university = (
            await db.execute(select(University).where(University.slug == seed["slug"]))
        ).scalar_one_or_none()
        if university is None:
            university = University(
                slug=seed["slug"],
                name=seed["name"],
                short_name=seed["short_name"],
                city=seed["city"],
                state=seed["state"],
                country="US",
                website_url=seed["website_url"],
                overview=seed["overview"],
                data_source=DataSource.DEMO_SEED,
                publication_status=PublicationStatus.PUBLISHED,
                published_at=datetime.now(UTC),
            )
            db.add(university)
            await db.flush()
            counts["universities"] += 1
        # Evidence-free approved fixtures, marked demo_seed (D2-6): refused outside a local
        # development/test database, and flagged by the launch gate.
        for domain in seed["domains"]:
            await approve_demo_fixture(db, domain, university.id)
        offered = set(
            (
                await db.execute(
                    select(UniversityMajor.major_id).where(
                        UniversityMajor.university_id == university.id
                    )
                )
            ).scalars()
        )
        for major_name in seed["majors"]:
            major = majors[major_name]
            if major.id not in offered:
                db.add(
                    UniversityMajor(
                        university_id=university.id,
                        major_id=major.id,
                        data_source=DataSource.DEMO_SEED,
                    )
                )
        for subject, number, title in COURSES.get(seed["slug"], []):
            exists = (
                await db.execute(
                    select(Course.id).where(
                        Course.university_id == university.id,
                        Course.subject == subject,
                        Course.number == number,
                    )
                )
            ).scalar_one_or_none()
            if exists is None:
                db.add(
                    Course(
                        university_id=university.id,
                        subject=subject,
                        number=number,
                        title=title,
                        data_source=DataSource.DEMO_SEED,
                    )
                )
                counts["courses"] += 1
        await db.flush()
    return counts


DEMO_USERS = [
    # email, name, university slug, relationship, major, year, transfer, interests, skills, courses
    (
        "demo.maya@example.com",
        "Maya (Demo)",
        "ut-dallas",
        MembershipRelationship.ENROLLED,
        "Computer Science",
        AcademicYear.JUNIOR,
        True,
        ["Artificial Intelligence", "Machine Learning", "Hackathons"],
        ["Python", "PyTorch", "SQL"],
        ["3345", "4375", "2336"],
    ),
    (
        "demo.jordan@example.com",
        "Jordan (Demo)",
        "ut-dallas",
        MembershipRelationship.ENROLLED,
        "Software Engineering",
        AcademicYear.SENIOR,
        False,
        ["Software Engineering", "Web Development", "Internships"],
        ["TypeScript", "React", "Docker"],
        ["3354", "3345", "4347"],
    ),
    (
        "demo.priya@example.com",
        "Priya (Demo)",
        "ut-arlington",
        MembershipRelationship.ENROLLED,
        "Computer Science",
        AcademicYear.SOPHOMORE,
        False,
        ["Cybersecurity", "Competitive Programming", "Gaming"],
        ["C++", "Linux", "Python"],
        ["1325", "2315", "3318"],
    ),
    (
        "demo.sam@example.com",
        "Sam (Demo)",
        "ut-arlington",
        MembershipRelationship.ALUMNI,
        "Computer Engineering",
        AcademicYear.OTHER,
        True,
        ["Entrepreneurship", "Internships", "Robotics"],
        ["C", "MATLAB", "Project Management"],
        ["2312", "3320"],
    ),
]


async def seed_demo(db: AsyncSession) -> int:
    _assert_demo_target(db)
    created = 0
    universities = {u.slug: u for u in (await db.execute(select(University))).scalars().all()}
    majors = {m.name: m for m in (await db.execute(select(Major))).scalars().all()}
    interests = {i.name: i for i in (await db.execute(select(Interest))).scalars().all()}
    skills = {s.name: s for s in (await db.execute(select(Skill))).scalars().all()}
    for (
        email,
        name,
        uni_slug,
        relationship,
        major_name,
        year,
        transfer,
        interest_names,
        skill_names,
        course_numbers,
    ) in DEMO_USERS:
        if await get_user_by_email(db, email) is not None:
            continue
        user = await create_user_account(
            db,
            email=email,
            password=DEMO_PASSWORD,
            display_name=name,
            email_verified=True,
            is_demo=True,
        )
        user.onboarding_completed_at = datetime.now(UTC)
        profile = await db.get(StudentProfile, user.id)
        prefs = await db.get(UserPreferences, user.id)
        assert profile is not None and prefs is not None
        profile.headline = f"{major_name} · demo account for local development"
        profile.bio = "This is a demo account created by the seed script. It is not a real student."
        profile.academic_year = year
        profile.mentorship = MentorshipPreference.OFFERING
        profile.available_to_help = True
        profile.connection_goals = ["advise_prospective", "study_partners"]
        prefs.discoverable = True
        prefs.profile_visibility = ProfileVisibility.MEMBERS
        university = universities[uni_slug]
        db.add(
            UniversityMembership(
                user_id=user.id,
                university_id=university.id,
                relationship_type=relationship,
                major_id=majors[major_name].id,
                is_primary=True,
                is_public=True,  # primary enrolled/alumni affiliation is public by default
                is_transfer=transfer,
            )
        )
        for interest_name in interest_names:
            db.add(UserInterest(user_id=user.id, interest_id=interests[interest_name].id))
        for skill_name in skill_names:
            db.add(UserSkill(user_id=user.id, skill_id=skills[skill_name].id))
        for number in course_numbers:
            course = (
                await db.execute(
                    select(Course).where(
                        Course.university_id == university.id, Course.number == number
                    )
                )
            ).scalar_one_or_none()
            if course is not None:
                db.add(
                    UserCourse(user_id=user.id, course_id=course.id, status=CourseStatus.COMPLETED)
                )
        created += 1
    await db.flush()

    maya = await get_user_by_email(db, "demo.maya@example.com")
    utd = universities.get("ut-dallas")
    if maya is not None and utd is not None:
        exists = (
            await db.execute(select(Question.id).where(Question.author_id == maya.id))
        ).first()
        if exists is None:
            db.add(
                Question(
                    author_id=maya.id,
                    university_id=utd.id,
                    major_id=majors["Computer Science"].id,
                    category=QuestionCategory.TRANSFER,
                    title="(Demo) What should transfer students know about CS prerequisites?",
                    body="Demo question created by the seed script so local developers can "
                    "see the Q&A experience. Replace with real community content.",
                )
            )
    return created


async def main(demo: bool, taxonomy_only: bool = False) -> None:
    if demo and taxonomy_only:
        sys.exit("--demo and --taxonomy-only can't be combined.")
    if not taxonomy_only:
        # Before connecting: refuse on configuration alone, so nothing is written at all.
        try:
            assert_demo_data_allowed(get_settings())
        except DemoDataRefusedError as exc:
            sys.exit(f"{exc} Use --taxonomy-only for the neutral reference lists.")
    from app.scripts.create_admin import owner_session

    try:
        # Reference and directory data are written by the migration identity (stage C: the
        # runtime roles can't write majors or institutions).
        async with owner_session() as db:
            counts = await (seed_taxonomy(db) if taxonomy_only else seed_reference(db))
            demo_count = await seed_demo(db) if demo else 0
            await db.commit()
    except DemoDataRefusedError as exc:
        sys.exit(str(exc))
    finally:
        await get_engine().dispose()
    print(f"Seeded {'taxonomy' if taxonomy_only else 'reference data'}: {counts}")
    if demo:
        print(f"Demo accounts created: {demo_count} (password: {DEMO_PASSWORD})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed UniBridge reference/demo data.")
    parser.add_argument("--demo", action="store_true", help="also create demo accounts (dev only)")
    parser.add_argument(
        "--taxonomy-only",
        action="store_true",
        help="only majors, interests and skills (no institutions, people or activity)",
    )
    args = parser.parse_args()
    asyncio.run(main(args.demo, args.taxonomy_only))
