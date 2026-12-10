"""University directory: typeahead search, detail, user suggestions and saving.

Only active universities are listed. A pending (inactive) user suggestion is visible, through
detail and membership creation, to its suggester only.
"""

from __future__ import annotations

import re
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import ARRAY, String, and_, any_, delete, exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import (
    ContentStatus,
    DataSource,
    InstitutionControl,
    InstitutionLevel,
    OfficialIndicator,
)
from app.core.exceptions import ConflictError, NotAuthenticatedError, NotFoundError
from app.models.directory import InstitutionGroup
from app.models.membership import UniversityMembership
from app.models.qa import Question
from app.models.saved import SavedUniversity
from app.models.university import Course, Major, University, UniversityMajor
from app.models.user import User
from app.schemas.common import Page
from app.schemas.refs import MajorRef
from app.schemas.universities import (
    InstitutionGroupRef,
    InstitutionSource,
    UniversityCard,
    UniversityCounts,
    UniversityDetail,
    UniversitySuggestionCreate,
)
from app.services.domains import accepted_domain_names
from app.services.eligibility import verified_contributor_count_stmt, verified_contributor_counts
from app.services.ipeds_sample_check import NAVIGATOR_URL, STATE_NAMES
from app.services.membership_reads import (
    membership_load_options,
    to_membership_out,
    verification_explanations,
)
from app.utilities.pagination import PageParams, paginate_scalars
from app.utilities.slugs import slugify

UniversitySort = Literal["relevance", "name", "contributors"]

_SLUG_BASE_LENGTH = 70  # leaves room for a "-n" suffix within universities.slug (80)


class UniversityNotFoundError(NotFoundError):
    message = "This university isn't available."


def escape_like(value: str) -> str:
    """Escape LIKE/ILIKE wildcards so user input matches literally (use ``escape="\\\\"``)."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains_pattern(value: str) -> str:
    return f"%{escape_like(value)}%"


def university_visible_clause(viewer_id: uuid.UUID | None) -> ColumnElement[bool]:
    """Active universities, plus pending suggestions for their own suggester."""
    if viewer_id is None:
        return University.is_active.is_(True)
    return or_(University.is_active.is_(True), University.created_by_id == viewer_id)


async def get_visible_university(
    db: AsyncSession, university_id: uuid.UUID, viewer_id: uuid.UUID | None
) -> University:
    university = await db.scalar(
        select(University).where(
            University.id == university_id, university_visible_clause(viewer_id)
        )
    )
    if university is None:
        raise UniversityNotFoundError()
    return university


# --- Directory ------------------------------------------------------------------------------


def _relevance_order(q: str) -> tuple[ColumnElement[bool], list[ColumnElement]]:
    """Typeahead match (trigram ILIKE on name/short name, or full-text) and its ordering."""
    pattern = contains_pattern(q)
    tsquery = func.websearch_to_tsquery("english", q)
    match = or_(
        University.name.ilike(pattern, escape="\\"),
        University.short_name.ilike(pattern, escape="\\"),
        University.search_vector.bool_op("@@")(tsquery),
    )
    similarity = func.greatest(
        func.similarity(University.name, q),
        func.similarity(func.coalesce(University.short_name, ""), q),
    )
    # An exact name, then an exact official alias ("MIT"), comes first. IPEDS separates aliases
    # with "|", ",", ";" or "/"; each is compared whole, case-insensitively. A campus whose alias
    # is another institution's name ("Galen College of Nursing") stays behind that institution.
    wanted = q.strip().lower()
    exact_name = func.lower(University.name) == wanted
    alias_list = func.regexp_split_to_array(
        func.lower(func.coalesce(University.aliases, "")), r"\s*[|,;/]\s*", type_=ARRAY(String)
    )
    exact_alias = literal(wanted) == any_(alias_list)
    order = [
        exact_name.desc(),
        exact_alias.desc(),
        similarity.desc(),
        func.ts_rank(University.search_vector, tsquery).desc(),
        University.name,
        University.id,
    ]
    return match, order


def state_forms(value: str) -> list[str]:
    """Lower-case spellings of a U.S. state or territory: its postal code and its name."""
    wanted = value.strip().lower()
    for code, name in STATE_NAMES.items():
        if wanted in (code.lower(), name.lower()):
            return [code.lower(), name.lower()]
    return [wanted]


async def saved_university_ids(
    db: AsyncSession, viewer_id: uuid.UUID | None, university_ids: Sequence[uuid.UUID]
) -> set[uuid.UUID]:
    if viewer_id is None or not university_ids:
        return set()
    rows = await db.execute(
        select(SavedUniversity.university_id).where(
            SavedUniversity.user_id == viewer_id,
            SavedUniversity.university_id.in_(list(university_ids)),
        )
    )
    return set(rows.scalars())


async def build_university_cards(
    db: AsyncSession,
    universities: Sequence[University],
    viewer_id: uuid.UUID | None,
    *,
    all_saved: bool = False,
) -> list[UniversityCard]:
    ids = [u.id for u in universities]
    counts = await verified_contributor_counts(db, datetime.now(UTC), ids)
    saved = set(ids) if all_saved else await saved_university_ids(db, viewer_id, ids)
    majors, courses, questions = await _catalog_counts(db, ids)
    return [
        UniversityCard(
            id=u.id,
            slug=u.slug,
            name=u.name,
            short_name=u.short_name,
            city=u.city,
            state=u.state,
            country=u.country,
            data_source=u.data_source,
            verified_contributor_count=counts.get(u.id, 0),
            overview=u.overview,
            website_url=u.website_url,
            logo_url=u.logo_url,
            major_count=majors.get(u.id, 0),
            course_count=courses.get(u.id, 0),
            question_count=questions.get(u.id, 0),
            is_saved=u.id in saved,
            institution_level=u.institution_level,
            control=u.control,
            operating_status=u.operating_status,
        )
        for u in universities
    ]


async def _catalog_counts(
    db: AsyncSession, ids: Sequence[uuid.UUID]
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """Majors, visible courses and visible questions per university: one query each per page,
    counted exactly as the detail page counts them."""
    if not ids:
        return {}, {}, {}
    majors = await db.execute(
        select(UniversityMajor.university_id, func.count())
        .where(UniversityMajor.university_id.in_(ids))
        .group_by(UniversityMajor.university_id)
    )
    courses = await db.execute(
        select(Course.university_id, func.count())
        .where(Course.university_id.in_(ids), Course.status == ContentStatus.VISIBLE)
        .group_by(Course.university_id)
    )
    questions = await db.execute(
        select(Question.university_id, func.count())
        .where(
            Question.university_id.in_(ids),
            Question.status == ContentStatus.VISIBLE,
            Question.deleted_at.is_(None),
        )
        .group_by(Question.university_id)
    )
    return (
        {uid: n for uid, n in majors.all()},
        {uid: n for uid, n in courses.all()},
        {uid: n for uid, n in questions.all() if uid is not None},
    )


async def search_universities(
    db: AsyncSession,
    *,
    viewer_id: uuid.UUID | None,
    params: PageParams,
    q: str | None = None,
    country: str | None = None,
    state: str | None = None,
    major_id: uuid.UUID | None = None,
    has_contributors: bool = False,
    exclude_saved: bool = False,
    sort: UniversitySort = "relevance",
    level: InstitutionLevel | None = None,
    control: InstitutionControl | None = None,
) -> Page[UniversityCard]:
    """Paged directory of active universities (typeahead + filters)."""
    now = datetime.now(UTC)
    stmt = select(University).where(University.is_active.is_(True))
    relevance: list[ColumnElement] = []
    if q:
        match, relevance = _relevance_order(q)
        stmt = stmt.where(match)
    if country:
        stmt = stmt.where(University.country == country.upper())
    if state:
        # Official records store the postal code ("TX"), others may spell it out ("Texas"):
        # either form finds both.
        names = state_forms(state)
        stmt = stmt.where(func.lower(University.state).in_(names))
    if level is not None:
        stmt = stmt.where(University.institution_level == level)
    if control is not None:
        stmt = stmt.where(University.control == control)
    if major_id is not None:
        stmt = stmt.where(
            exists().where(
                UniversityMajor.university_id == University.id,
                UniversityMajor.major_id == major_id,
            )
        )
    if has_contributors:
        contributors = verified_contributor_count_stmt(now).subquery()
        stmt = stmt.where(University.id.in_(select(contributors.c.university_id)))
    if exclude_saved:
        if viewer_id is None:
            raise NotAuthenticatedError("Sign in to hide the universities you've saved.")
        stmt = stmt.where(
            ~exists().where(
                SavedUniversity.user_id == viewer_id,
                SavedUniversity.university_id == University.id,
            )
        )

    if sort == "contributors":
        counts = verified_contributor_count_stmt(now).subquery()
        count_column = list(counts.c)[1]
        stmt = stmt.outerjoin(counts, counts.c.university_id == University.id).order_by(
            func.coalesce(count_column, 0).desc(), University.name, University.id
        )
    elif sort == "relevance" and relevance:
        stmt = stmt.order_by(*relevance)
    else:
        stmt = stmt.order_by(University.name, University.id)

    rows, total = await paginate_scalars(db, stmt, params)
    items = await build_university_cards(db, rows, viewer_id)
    return Page[UniversityCard](items=items, total=total, limit=params.limit, offset=params.offset)


async def build_university_detail(
    db: AsyncSession, university: University, viewer_id: uuid.UUID | None
) -> UniversityDetail:
    now = datetime.now(UTC)
    majors = (
        (
            await db.execute(
                select(Major)
                .join(UniversityMajor, UniversityMajor.major_id == Major.id)
                .where(UniversityMajor.university_id == university.id)
                .order_by(Major.name, Major.id)
            )
        )
        .scalars()
        .all()
    )
    # Only domains approved for this institution (domain and association): what verification
    # accepts. Discovered or pending candidates are never shown as accepted.
    domains = await accepted_domain_names(db, university.id)
    contributors = (await verified_contributor_counts(db, now, [university.id])).get(
        university.id, 0
    )
    questions = await db.scalar(
        select(func.count())
        .select_from(Question)
        .where(
            Question.university_id == university.id,
            Question.status == ContentStatus.VISIBLE,
            Question.deleted_at.is_(None),
        )
    )
    courses = await db.scalar(
        select(func.count())
        .select_from(Course)
        .where(Course.university_id == university.id, Course.status == ContentStatus.VISIBLE)
    )

    is_saved = False
    my_membership = None
    if viewer_id is not None:
        is_saved = bool(await saved_university_ids(db, viewer_id, [university.id]))
        membership = await db.scalar(
            select(UniversityMembership)
            .where(
                UniversityMembership.user_id == viewer_id,
                UniversityMembership.university_id == university.id,
            )
            .options(*membership_load_options())
        )
        if membership is not None:
            explained = await verification_explanations(db, [membership], now)
            my_membership = to_membership_out(membership, now, explained.get(membership.id))

    return UniversityDetail(
        id=university.id,
        slug=university.slug,
        name=university.name,
        short_name=university.short_name,
        city=university.city,
        state=university.state,
        country=university.country,
        website_url=university.website_url,
        overview=university.overview,
        logo_url=university.logo_url,
        data_source=university.data_source,
        source_url=university.source_url,
        is_active=university.is_active,
        accepted_email_domains=list(domains),
        majors=[MajorRef.model_validate(m) for m in majors],
        counts=UniversityCounts(
            verified_contributors=contributors, questions=questions or 0, courses=courses or 0
        ),
        is_saved=is_saved,
        my_membership=my_membership,
        institution_level=university.institution_level,
        control=university.control,
        operating_status=university.operating_status,
        closed_on=university.closed_on,
        aliases=_split_names(university.aliases),
        designations=[
            label
            for label, indicator in (
                ("hbcu", university.hbcu_indicator),
                ("tribal", university.tribal_indicator),
            )
            if indicator is OfficialIndicator.YES
        ],
        group=await _group_ref(db, university.group_id),
        source=_official_source(university),
    )


def _split_names(value: str | None) -> list[str]:
    """IPEDS separates aliases with pipes or semicolons, or, when neither is used, commas. A
    comma beside a pipe or semicolon is part of a name ("Rutgers, The State University...")."""
    separator = r"[|;]" if re.search(r"[|;]", value or "") else ","
    return [name.strip() for name in re.split(separator, value or "") if name.strip()]


async def _group_ref(db: AsyncSession, group_id: uuid.UUID | None) -> InstitutionGroupRef | None:
    if group_id is None:
        return None
    group = await db.get(InstitutionGroup, group_id)
    return InstitutionGroupRef(name=group.name, kind=group.kind) if group else None


def _official_source(university: University) -> InstitutionSource | None:
    if university.data_source is not DataSource.OFFICIAL or university.ipeds_unitid is None:
        return None
    return InstitutionSource(
        provider="IPEDS (NCES)",
        release=university.source_release,
        unitid=university.ipeds_unitid,
        imported_at=university.source_imported_at,
        validated_at=university.source_validated_at,
        profile_url=NAVIGATOR_URL.format(unitid=university.ipeds_unitid),
    )


async def get_university_detail(
    db: AsyncSession, slug: str, viewer_id: uuid.UUID | None
) -> UniversityDetail:
    university = await db.scalar(
        select(University).where(University.slug == slug, university_visible_clause(viewer_id))
    )
    if university is None:
        raise UniversityNotFoundError()
    return await build_university_detail(db, university, viewer_id)


# --- Suggestions ----------------------------------------------------------------------------


async def _available_slug(db: AsyncSession, base: str) -> str:
    taken = set(
        (
            await db.execute(
                select(University.slug).where(
                    or_(
                        University.slug == base,
                        University.slug.like(f"{escape_like(base)}-%", escape="\\"),
                    )
                )
            )
        ).scalars()
    )
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


async def suggest_university(
    db: AsyncSession, user: User, payload: UniversitySuggestionCreate
) -> University:
    """Create an inactive, user-submitted university for admin review."""
    duplicate = await db.scalar(
        select(University.id)
        .where(
            func.lower(University.name) == payload.name.lower(),
            or_(University.is_active.is_(True), University.created_by_id == user.id),
        )
        .limit(1)
    )
    if duplicate is not None:
        raise ConflictError(
            "This university is already listed. Search for it instead of suggesting it.",
            code="university_exists",
        )

    base = slugify(payload.name, max_length=_SLUG_BASE_LENGTH)
    slug = await _available_slug(db, base)
    for _ in range(3):
        university = University(
            slug=slug,
            name=payload.name,
            city=payload.city,
            state=payload.state,
            country=payload.country,
            website_url=str(payload.website_url) if payload.website_url else None,
            data_source=DataSource.USER_SUBMITTED,
            is_active=False,
            created_by_id=user.id,
        )
        try:
            async with db.begin_nested():
                db.add(university)
                await db.flush()
        except IntegrityError:
            # Another suggestion took the slug concurrently: retry with a random suffix.
            slug = f"{base}-{secrets.token_hex(3)}"
            continue
        return university
    raise ConflictError("We couldn't save this suggestion. Please try again.")


# --- Saving ---------------------------------------------------------------------------------


async def save_university(db: AsyncSession, user_id: uuid.UUID, university_id: uuid.UUID) -> None:
    """Idempotent bookmark of an active university."""
    active = await db.scalar(
        select(exists().where(University.id == university_id, University.is_active.is_(True)))
    )
    if not active:
        raise UniversityNotFoundError()
    await db.execute(
        insert(SavedUniversity)
        .values(user_id=user_id, university_id=university_id)
        .on_conflict_do_nothing(
            index_elements=[SavedUniversity.user_id, SavedUniversity.university_id]
        )
    )


async def unsave_university(db: AsyncSession, user_id: uuid.UUID, university_id: uuid.UUID) -> None:
    """Idempotent removal (also works for a university deactivated since it was saved)."""
    known = await db.scalar(select(exists().where(University.id == university_id)))
    if not known:
        raise UniversityNotFoundError()
    await db.execute(
        delete(SavedUniversity).where(
            SavedUniversity.user_id == user_id, SavedUniversity.university_id == university_id
        )
    )


async def list_saved_universities(
    db: AsyncSession, user_id: uuid.UUID, params: PageParams
) -> Page[UniversityCard]:
    stmt = (
        select(University)
        .join(
            SavedUniversity,
            and_(
                SavedUniversity.university_id == University.id,
                SavedUniversity.user_id == user_id,
            ),
        )
        .where(University.is_active.is_(True))
        .order_by(SavedUniversity.created_at.desc(), University.id)
    )
    rows, total = await paginate_scalars(db, stmt, params)
    items = await build_university_cards(db, rows, user_id, all_saved=True)
    return Page[UniversityCard](items=items, total=total, limit=params.limit, offset=params.offset)
