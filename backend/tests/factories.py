"""Factories for arranging test data directly in the database.

All helpers flush (so IDs exist) but do not commit. The calling test's ``db`` session commits
implicitly when it creates an authenticated client, or call ``await db.commit()`` yourself
before making requests that must see the data.
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    CourseStatus,
    DataSource,
    DomainAssociationScope,
    DomainAssociationStatus,
    EmailDomainSource,
    EmailDomainStatus,
    MembershipRelationship,
    ProfileVisibility,
    PublicationStatus,
    UserRole,
    UserStatus,
    VerificationMethod,
    VerificationScope,
    VerificationState,
)
from app.models.domains import EmailDomain, EmailDomainInstitution
from app.models.membership import UniversityMembership
from app.models.profile import Interest, Skill, StudentProfile, UserCourse, UserInterest, UserSkill
from app.models.university import Course, Major, University, UniversityMajor
from app.models.user import User, UserPreferences
from app.services.accounts import create_user_account

_seq = itertools.count(1)
DEFAULT_PASSWORD = "correct-horse-battery-staple"


def unique(prefix: str) -> str:
    return f"{prefix}{next(_seq)}"


async def create_user(
    db: AsyncSession,
    *,
    email: str | None = None,
    password: str = DEFAULT_PASSWORD,
    display_name: str | None = None,
    verified: bool = True,
    role: UserRole = UserRole.USER,
    onboarded: bool = True,
    preferences: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
) -> User:
    """Create a user (+profile, +preferences). ``preferences``/``profile`` override columns."""
    user = await create_user_account(
        db,
        email=email or f"{unique('user')}@example.com",
        password=password,
        display_name=display_name or unique("Student "),
        role=role,
        email_verified=verified,
    )
    if onboarded:
        user.onboarding_completed_at = datetime.now(UTC)
    if preferences:
        prefs = await db.get(UserPreferences, user.id)
        assert prefs is not None
        for key, value in preferences.items():
            setattr(prefs, key, value)
    if profile:
        prof = await db.get(StudentProfile, user.id)
        assert prof is not None
        for key, value in profile.items():
            setattr(prof, key, value)
    await db.flush()
    return user


async def create_discoverable_user(db: AsyncSession, **kwargs: Any) -> User:
    prefs = {"discoverable": True, "profile_visibility": ProfileVisibility.MEMBERS}
    prefs.update(kwargs.pop("preferences", {}) or {})
    return await create_user(db, preferences=prefs, **kwargs)


async def create_university(
    db: AsyncSession,
    *,
    name: str | None = None,
    slug: str | None = None,
    short_name: str | None = None,
    domains: tuple[str, ...] | None = None,
    city: str = "Testville",
    state: str = "TX",
    country: str = "US",
    data_source: DataSource = DataSource.DEMO_SEED,
) -> University:
    n = next(_seq)
    university = University(
        name=name or f"Test University {n}",
        slug=slug or f"test-university-{n}",
        short_name=short_name or f"TU{n}",
        city=city,
        state=state,
        country=country,
        website_url=f"https://tu{n}.example.edu",
        overview="Demo university used in tests.",
        data_source=data_source,
        publication_status=PublicationStatus.PUBLISHED,
        published_at=datetime.now(UTC),
    )
    if data_source is DataSource.OFFICIAL:  # an official record is published only once validated
        university.source_release = "Test release"
        university.source_validated_at = datetime.now(UTC)
    # A published institution is directory data an import or administrator creates (stage C:
    # the public role may only suggest unpublished ones).
    async with arranged_by_owner(db):
        db.add(university)
    for domain in domains if domains is not None else (f"tu{n}.example.edu",):
        await add_domain(db, university, domain)
    return university


async def add_domain(
    db: AsyncSession,
    university: University,
    domain: str,
    *,
    allow_subdomains: bool = False,
    status: EmailDomainStatus = EmailDomainStatus.APPROVED,
    association: DomainAssociationStatus = DomainAssociationStatus.APPROVED,
    scope: DomainAssociationScope = DomainAssociationScope.INSTITUTION,
    group_id: Any = None,
    source: EmailDomainSource = EmailDomainSource.DEMO_SEED,
) -> EmailDomain:
    """A domain and its association with ``university`` (both approved by default). Test domains
    are marked ``demo_seed`` fixtures: the database lets only those be approved without evidence.
    Reuses a live record of the same name, so a shared domain can serve several institutions."""
    async with arranged_by_owner(db):  # stage D3: members only propose domains and links
        return await _add_domain(
            db, university, domain, allow_subdomains, status, association, scope, group_id, source
        )


async def _add_domain(
    db: AsyncSession,
    university: University,
    domain: str,
    allow_subdomains: bool,
    status: EmailDomainStatus,
    association: DomainAssociationStatus,
    scope: DomainAssociationScope,
    group_id: Any,
    source: EmailDomainSource,
) -> EmailDomain:
    now = datetime.now(UTC)
    record = await db.scalar(
        select(EmailDomain).where(
            EmailDomain.domain == domain,
            EmailDomain.status.not_in([EmailDomainStatus.RETIRED, EmailDomainStatus.REVOKED]),
        )
    )
    if record is None:
        record = EmailDomain(
            domain=domain,
            status=status,
            source=source,
            allow_subdomains=allow_subdomains,
            approved_at=now if status is EmailDomainStatus.APPROVED else None,
            status_reason="test" if status in (EmailDomainStatus.REJECTED,) else None,
        )
        db.add(record)
        await db.flush()
    db.add(
        EmailDomainInstitution(
            domain_id=record.id,
            university_id=university.id,
            scope=scope,
            group_id=group_id,
            status=association,
            approved_at=now if association is DomainAssociationStatus.APPROVED else None,
        )
    )
    await db.flush()
    return record


async def create_major(
    db: AsyncSession, name: str | None = None, *, university: University | None = None
) -> Major:
    # Majors are directory data (stage C: read-only for the public role).
    async with arranged_by_owner(db):
        if name is not None:
            existing = (
                await db.execute(select(Major).where(Major.name == name))
            ).scalar_one_or_none()
            if existing is not None:
                major = existing
            else:
                major = Major(name=name, slug=f"{name.lower().replace(' ', '-')}-{next(_seq)}")
                db.add(major)
        else:
            n = next(_seq)
            major = Major(name=f"Major {n}", slug=f"major-{n}")
            db.add(major)
        await db.flush()
        if university is not None:
            db.add(UniversityMajor(university_id=university.id, major_id=major.id))
    return major


async def create_course(
    db: AsyncSession,
    university: University,
    *,
    subject: str = "CS",
    number: str | None = None,
    title: str | None = None,
) -> Course:
    n = next(_seq)
    course = Course(
        university_id=university.id,
        subject=subject,
        number=number or str(1000 + n),
        title=title or f"Course {n}",
        data_source=DataSource.DEMO_SEED,
    )
    db.add(course)
    await db.flush()
    return course


async def create_membership(
    db: AsyncSession,
    user: User,
    university: University,
    *,
    relationship: MembershipRelationship = MembershipRelationship.ENROLLED,
    major: Major | None = None,
    verified: bool = False,
    is_primary: bool = True,
    is_public: bool = True,
    is_transfer: bool = False,
    graduation_year: int | None = None,
    verified_domain: str | None = None,
    verification_state: VerificationState = VerificationState.TRUSTED,
    verification_scope: VerificationScope = VerificationScope.INSTITUTION,
) -> UniversityMembership:
    now = datetime.now(UTC)
    membership = UniversityMembership(
        user_id=user.id,
        university_id=university.id,
        relationship_type=relationship,
        major_id=major.id if major else None,
        is_primary=is_primary,
        is_public=is_public,
        is_transfer=is_transfer,
        graduation_year=graduation_year,
    )
    if verified:
        membership.verified_at = now
        membership.verification_expires_at = now + timedelta(days=365)
        membership.verification_method = VerificationMethod.INSTITUTIONAL_EMAIL
        membership.verified_domain = verified_domain or "example.edu"
        membership.verification_state = verification_state
        membership.verification_scope = verification_scope
    db.add(membership)
    await db.flush()
    return membership


async def create_interest(db: AsyncSession, name: str | None = None) -> Interest:
    label = name or unique("Interest ")
    interest = Interest(
        name=label, slug=f"{label.lower().replace(' ', '-')}-{next(_seq)}", category="Tech"
    )
    db.add(interest)
    await db.flush()
    return interest


async def create_skill(db: AsyncSession, name: str | None = None) -> Skill:
    label = name or unique("Skill ")
    skill = Skill(
        name=label, slug=f"{label.lower().replace(' ', '-')}-{next(_seq)}", is_curated=True
    )
    db.add(skill)
    await db.flush()
    return skill


async def add_interests(db: AsyncSession, user: User, *interests: Interest) -> None:
    for interest in interests:
        db.add(UserInterest(user_id=user.id, interest_id=interest.id))
    await db.flush()


async def add_skills(db: AsyncSession, user: User, *skills: Skill) -> None:
    for skill in skills:
        db.add(UserSkill(user_id=user.id, skill_id=skill.id))
    await db.flush()


async def add_courses(
    db: AsyncSession, user: User, *courses: Course, status: CourseStatus = CourseStatus.COMPLETED
) -> None:
    for course in courses:
        db.add(UserCourse(user_id=user.id, course_id=course.id, status=status))
    await db.flush()


@asynccontextmanager
async def arranged_by_owner(db: AsyncSession) -> AsyncIterator[None]:
    """Arrange state no runtime role may write (a suspended account, a raw role change) as the
    schema owner, then return to the public runtime role. Test setup only."""
    await db.flush()
    await db.execute(text("SET LOCAL ROLE unibridge_owner"))
    try:
        yield
        await db.flush()
    finally:
        await db.execute(text("SET LOCAL ROLE unibridge_app"))


async def set_status(
    db: AsyncSession, user: User, status: UserStatus, until: datetime | None = None
) -> None:
    """Moderation state for a test account (as a moderator's decision would leave it)."""
    async with arranged_by_owner(db):
        await db.execute(
            update(User).where(User.id == user.id).values(status=status, status_until=until)
        )
    await db.refresh(user)
