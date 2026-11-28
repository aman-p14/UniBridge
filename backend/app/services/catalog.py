"""Catalog reads (majors, interests, skills, courses), user course submissions and the
institutional email-domain hint."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import groupby

from sqlalchemy import Select, and_, case, exists, func, or_, select
from sqlalchemy import true as sa_true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.core.db_errors import conflict_from_integrity_error
from app.core.enums import (
    EXPERIENCED_RELATIONSHIPS,
    ContentStatus,
    DataSource,
    DomainAssociationStatus,
    EmailDomainSource,
    EmailDomainStatus,
    ProfileVisibility,
)
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models.domains import EmailDomain, EmailDomainInstitution
from app.models.membership import UniversityMembership
from app.models.profile import Interest, Skill, StudentProfile, UserCourse, UserSkill
from app.models.qa import Question
from app.models.university import Course, Major, University
from app.models.user import User, UserPreferences
from app.schemas.catalog import (
    CourseCard,
    CourseCreate,
    CourseDetail,
    CourseOut,
    EmailDomainCheck,
    InterestGroup,
)
from app.schemas.common import Page
from app.schemas.refs import InterestRef, MajorRef, SkillRef, UniversityRef
from app.services.eligibility import discoverable_member_clause, suppress_small_count
from app.services.identity import domain_matches
from app.services.universities import (
    contains_pattern,
    escape_like,
    get_visible_university,
    university_visible_clause,
)
from app.utilities.pagination import PageParams, paginate_scalars

# Non-curated skills are suggested to others only once this many members use them (a rare
# skill can identify a person).
SKILL_SUGGESTION_MIN_MEMBERS = 3

_DOMAIN_RE = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


class CourseNotFoundError(NotFoundError):
    message = "This course isn't available."


# --- Majors, interests, skills --------------------------------------------------------------


async def list_majors(db: AsyncSession, *, q: str | None, params: PageParams) -> Page[MajorRef]:
    stmt = select(Major)
    if q:
        stmt = stmt.where(Major.name.ilike(contains_pattern(q), escape="\\")).order_by(
            func.similarity(Major.name, q).desc(), Major.name, Major.id
        )
    else:
        stmt = stmt.order_by(Major.name, Major.id)
    rows, total = await paginate_scalars(db, stmt, params)
    return Page[MajorRef](
        items=[MajorRef.model_validate(m) for m in rows],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


async def list_interest_groups(db: AsyncSession) -> list[InterestGroup]:
    rows = (
        (await db.execute(select(Interest).order_by(Interest.category, Interest.name, Interest.id)))
        .scalars()
        .all()
    )
    return [
        InterestGroup(
            category=category, interests=[InterestRef.model_validate(i) for i in interests]
        )
        for category, interests in groupby(rows, key=lambda i: i.category)
    ]


async def list_skills(
    db: AsyncSession, *, viewer_id: uuid.UUID | None, q: str | None, params: PageParams
) -> Page[SkillRef]:
    """Curated skills, skills used by several members, and skills the viewer uses."""
    popular = (
        select(UserSkill.skill_id)
        .group_by(UserSkill.skill_id)
        .having(func.count() >= SKILL_SUGGESTION_MIN_MEMBERS)
    )
    allowed: list[ColumnElement[bool]] = [Skill.is_curated.is_(True), Skill.id.in_(popular)]
    if viewer_id is not None:
        # skills has no created_by column: "the viewer's own" are the skills they list.
        allowed.append(
            Skill.id.in_(select(UserSkill.skill_id).where(UserSkill.user_id == viewer_id))
        )
    stmt = select(Skill).where(or_(*allowed))
    if q:
        stmt = stmt.where(Skill.name.ilike(contains_pattern(q), escape="\\")).order_by(
            func.similarity(Skill.name, q).desc(), Skill.name, Skill.id
        )
    else:
        stmt = stmt.order_by(Skill.name, Skill.id)
    rows, total = await paginate_scalars(db, stmt, params)
    return Page[SkillRef](
        items=[SkillRef.model_validate(s) for s in rows],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


# --- Courses --------------------------------------------------------------------------------


def course_visible_clause(viewer_id: uuid.UUID | None) -> ColumnElement[bool]:
    """Approved courses, plus the viewer's own submissions awaiting review."""
    visible = Course.status == ContentStatus.VISIBLE
    if viewer_id is None:
        return visible
    return or_(
        visible, and_(Course.status == ContentStatus.HIDDEN, Course.created_by_id == viewer_id)
    )


def to_course_out(course: Course) -> CourseOut:
    return CourseOut(
        id=course.id,
        university_id=course.university_id,
        subject=course.subject,
        number=course.number,
        title=course.title,
        code=course.code,
        data_source=course.data_source,
        pending_review=course.status is not ContentStatus.VISIBLE,
    )


def _course_search(q: str) -> tuple[ColumnElement[bool], list[ColumnElement]]:
    """``q`` matches a code prefix ("cs 33" → CS33xx), a number prefix ("3345" → CS 3345) or
    anywhere in the title. Spaces are ignored on both sides, so catalogs with spaced subjects
    ("C S 314") match too."""
    compact = re.sub(r"\s+", "", q).upper()
    prefix = f"{escape_like(compact)}%"
    code_prefix = or_(
        func.replace(Course.code_compact, " ", "").ilike(prefix, escape="\\"),
        Course.number.ilike(prefix, escape="\\"),
    )
    title_match = Course.title.ilike(contains_pattern(q), escape="\\")
    order = [
        case((code_prefix, 0), else_=1),
        func.similarity(Course.title, q).desc(),
        Course.subject,
        Course.number,
        Course.id,
    ]
    return or_(code_prefix, title_match), order


def _ordered(stmt: Select[tuple[Course]], q: str | None) -> Select[tuple[Course]]:
    if q:
        match, order = _course_search(q)
        return stmt.where(match).order_by(*order)
    return stmt.order_by(Course.subject, Course.number, Course.id)


async def course_question_counts(
    db: AsyncSession, course_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not course_ids:
        return {}
    rows = await db.execute(
        select(Question.course_id, func.count())
        .where(
            Question.course_id.in_(list(course_ids)),
            Question.status == ContentStatus.VISIBLE,
            Question.deleted_at.is_(None),
        )
        .group_by(Question.course_id)
    )
    return {course_id: int(count) for course_id, count in rows.all()}


async def course_student_counts(
    db: AsyncSession, course_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, int | None]:
    """Discoverable members who list each course and share courses with all members,
    suppressed below 5. Members with stricter course visibility are never counted."""
    if not course_ids:
        return {}
    rows = await db.execute(
        select(UserCourse.course_id, func.count(func.distinct(User.id)))
        .join(User, User.id == UserCourse.user_id)
        .join(UserPreferences, UserPreferences.user_id == User.id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .where(
            UserCourse.course_id.in_(list(course_ids)),
            discoverable_member_clause(datetime.now(UTC)),
            UserPreferences.course_visibility == ProfileVisibility.MEMBERS,
        )
        .group_by(UserCourse.course_id)
    )
    counts = {course_id: int(count) for course_id, count in rows.all()}
    return {course_id: suppress_small_count(counts.get(course_id, 0)) for course_id in course_ids}


async def list_courses(
    db: AsyncSession,
    *,
    viewer_id: uuid.UUID | None,
    params: PageParams,
    university_id: uuid.UUID | None = None,
    q: str | None = None,
) -> Page[CourseOut]:
    stmt = (
        select(Course)
        .join(University, University.id == Course.university_id)
        .where(course_visible_clause(viewer_id), university_visible_clause(viewer_id))
    )
    if university_id is not None:
        stmt = stmt.where(Course.university_id == university_id)
    rows, total = await paginate_scalars(db, _ordered(stmt, q), params)
    return Page[CourseOut](
        items=[to_course_out(c) for c in rows],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


async def get_course_detail(
    db: AsyncSession, course_id: uuid.UUID, viewer_id: uuid.UUID | None
) -> CourseDetail:
    row = (
        await db.execute(
            select(Course, University)
            .join(University, University.id == Course.university_id)
            .where(
                Course.id == course_id,
                course_visible_clause(viewer_id),
                university_visible_clause(viewer_id),
            )
        )
    ).first()
    if row is None:
        raise CourseNotFoundError()
    course, university = row
    questions = await course_question_counts(db, [course.id])
    students = await course_student_counts(db, [course.id])
    return CourseDetail(
        course=to_course_out(course),
        university=UniversityRef.model_validate(university),
        question_count=questions.get(course.id, 0),
        student_count=students.get(course.id),
    )


async def list_university_courses(
    db: AsyncSession,
    university_id: uuid.UUID,
    *,
    viewer_id: uuid.UUID | None,
    params: PageParams,
    q: str | None = None,
) -> Page[CourseCard]:
    await get_visible_university(db, university_id, viewer_id)
    stmt = select(Course).where(
        Course.university_id == university_id, course_visible_clause(viewer_id)
    )
    rows, total = await paginate_scalars(db, _ordered(stmt, q), params)
    ids = [c.id for c in rows]
    questions = await course_question_counts(db, ids)
    students = await course_student_counts(db, ids)
    return Page[CourseCard](
        items=[
            CourseCard(
                course=to_course_out(c),
                question_count=questions.get(c.id, 0),
                student_count=students.get(c.id),
            )
            for c in rows
        ],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


async def _find_course(
    db: AsyncSession, university_id: uuid.UUID, subject: str, number: str
) -> Course | None:
    return await db.scalar(
        select(Course).where(
            Course.university_id == university_id,
            Course.subject == subject,
            func.upper(Course.number) == number.upper(),
        )
    )


def _existing_course(course: Course) -> CourseOut:
    if course.status is ContentStatus.REMOVED:
        raise ConflictError(
            "This course can't be added. Contact support if you think this is a mistake.",
            code="course_unavailable",
        )
    return to_course_out(course)


async def create_course(
    db: AsyncSession, user: User, payload: CourseCreate
) -> tuple[CourseOut, bool]:
    """Submit a course (hidden until a moderator approves it). Returns ``(course, created)``;
    an existing course with the same code is returned instead of a duplicate."""
    university = await get_visible_university(db, payload.university_id, user.id)
    attends = await db.scalar(
        select(
            exists().where(
                UniversityMembership.user_id == user.id,
                UniversityMembership.university_id == university.id,
                UniversityMembership.relationship_type.in_(EXPERIENCED_RELATIONSHIPS),
            )
        )
    )
    if not attends:
        raise ForbiddenError(
            "Add this university as a current student or alum to add its courses.",
            code="membership_required",
        )

    existing = await _find_course(db, university.id, payload.subject, payload.number)
    if existing is not None:
        return _existing_course(existing), False

    course = Course(
        university_id=university.id,
        subject=payload.subject,
        number=payload.number,
        title=payload.title,
        data_source=DataSource.USER_SUBMITTED,
        status=ContentStatus.HIDDEN,
        created_by_id=user.id,
    )
    try:
        async with db.begin_nested():
            db.add(course)
            await db.flush()
    except IntegrityError as exc:
        # Someone submitted the same course concurrently: return theirs.
        existing = await _find_course(db, university.id, payload.subject, payload.number)
        if existing is None:
            raise conflict_from_integrity_error(exc) from exc
        return _existing_course(existing), False
    return to_course_out(course), True


# --- Email domains --------------------------------------------------------------------------


def _email_host(email: str) -> str | None:
    _, at, domain = email.strip().rpartition("@")
    if not at:
        return None
    domain = domain.strip().lower().rstrip(".")
    try:
        domain = domain.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if len(domain) > 253 or not _DOMAIN_RE.fullmatch(domain):
        return None
    return domain


async def check_email_domain(db: AsyncSession, email: str) -> EmailDomainCheck:
    """Is this an institutional address, and whose? Any subdomain of a university's accepted
    domain counts for this hint (verification itself applies each domain's subdomain rule).
    The longest matching domain wins. Unknown ``.edu`` hosts are institutional too."""
    host = _email_host(email)
    if host is None:
        return EmailDomainCheck(institutional=False)
    labels = host.split(".")
    candidates = [".".join(labels[i:]) for i in range(len(labels) - 1)]
    rows = (
        await db.execute(
            select(EmailDomain.domain, University)
            .join(EmailDomainInstitution, EmailDomainInstitution.domain_id == EmailDomain.id)
            .join(University, University.id == EmailDomainInstitution.university_id)
            .where(
                EmailDomain.domain.in_(candidates),
                EmailDomain.status == EmailDomainStatus.APPROVED,
                EmailDomainInstitution.status == DomainAssociationStatus.APPROVED,
                University.is_active.is_(True),
                # Demo fixtures never count in staging or production (see domains._usable).
                EmailDomain.source != EmailDomainSource.DEMO_SEED
                if get_settings().is_deployed
                else sa_true(),
            )
        )
    ).all()
    matches = [
        (domain, university)
        for domain, university in rows
        if domain_matches(host, domain, allow_subdomains=True)
    ]
    if matches:
        _, university = max(matches, key=lambda match: len(match[0]))
        return EmailDomainCheck(
            institutional=True, university=UniversityRef.model_validate(university)
        )
    return EmailDomainCheck(institutional=host.endswith(".edu"))
