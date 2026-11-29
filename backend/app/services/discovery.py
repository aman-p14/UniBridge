"""Student discovery: search, recommendations, and university/course student lists.

The SQL in ``app.repositories.discovery_queries`` filters and scores the whole eligible set.
This module loads the viewer once, runs the page query, then builds ``StudentCard``s for the
page with a fixed number of batched queries (no N+1), using the pure-Python reference scorer
(``app.services.matching``) for reasons and explanations.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import ContentStatus
from app.core.exceptions import NotFoundError
from app.models.membership import UniversityMembership
from app.models.networking import Connection
from app.models.profile import (
    Interest,
    StudentProfile,
    UserCourse,
    UserIntendedMajor,
    UserInterest,
)
from app.models.saved import SavedUniversity
from app.models.university import Course, Major, University
from app.models.user import User, UserPreferences
from app.repositories.discovery_queries import (
    DiscoveryFilters,
    MembershipFilter,
    candidate_conditions,
    count_statement,
    scored_statement,
)
from app.schemas.common import AffiliationBadge
from app.schemas.discovery import MatchReason, Recommendations, RecommendationScope, StudentCard
from app.schemas.refs import CourseRef, InterestRef, UniversityRef
from app.services import matching
from app.services.connection_rules import evaluate_requests
from app.services.connections import state_from_eligibility
from app.services.trust import matches_verified_filter
from app.services.user_summaries import (
    RELATIONSHIP_PRIORITY,
    build_affiliation_badge,
    build_user_summaries,
)
from app.services.verification_groups import shared_group_names
from app.services.visibility import _community_clause

UM = UniversityMembership
MembershipRow = tuple[UniversityMembership, University, Major | None]


@dataclass(frozen=True)
class ViewerMembership:
    id: uuid.UUID
    university_id: uuid.UUID
    is_primary: bool


@dataclass(frozen=True)
class ViewerData:
    facts: matching.ViewerFacts
    memberships: tuple[ViewerMembership, ...]
    university_names: dict[uuid.UUID, str]
    active_membership_id: uuid.UUID | None


async def load_viewer(db: AsyncSession, viewer_id: uuid.UUID) -> ViewerData:
    rows = (
        await db.execute(
            select(
                UM.id,
                UM.university_id,
                UM.relationship_type,
                UM.major_id,
                UM.is_transfer,
                UM.transferred_from_university_id,
                UM.is_public,
                UM.is_primary,
                University.name,
            )
            .join(University, University.id == UM.university_id)
            .where(UM.user_id == viewer_id)
        )
    ).all()
    intended = frozenset(
        (
            await db.execute(
                select(UserIntendedMajor.major_id).where(UserIntendedMajor.user_id == viewer_id)
            )
        ).scalars()
    )
    courses = {
        course_id: status
        for course_id, status in (
            await db.execute(
                select(UserCourse.course_id, UserCourse.status).where(
                    UserCourse.user_id == viewer_id
                )
            )
        ).all()
    }
    interests = frozenset(
        (
            await db.execute(
                select(UserInterest.interest_id).where(UserInterest.user_id == viewer_id)
            )
        ).scalars()
    )
    profile = (
        await db.execute(
            select(
                StudentProfile.mentorship,
                StudentProfile.academic_year,
                UserPreferences.active_membership_id,
            )
            .join(UserPreferences, UserPreferences.user_id == StudentProfile.user_id)
            .where(StudentProfile.user_id == viewer_id)
        )
    ).one()
    facts = matching.ViewerFacts(
        user_id=viewer_id,
        memberships=tuple(
            matching.MembershipFacts(
                university_id=row.university_id,
                relationship=row.relationship_type,
                major_id=row.major_id,
                is_transfer=row.is_transfer,
                transferred_from_university_id=row.transferred_from_university_id,
                is_public=row.is_public,
            )
            for row in rows
        ),
        intended_major_ids=intended,
        courses=courses,
        interest_ids=interests,
        mentorship=profile.mentorship,
        academic_year=profile.academic_year,
    )
    return ViewerData(
        facts=facts,
        memberships=tuple(
            ViewerMembership(row.id, row.university_id, row.is_primary) for row in rows
        ),
        university_names={row.university_id: row.name for row in rows},
        active_membership_id=profile.active_membership_id,
    )


@dataclass(frozen=True)
class CandidatePage:
    facts: dict[uuid.UUID, matching.CandidateFacts] = field(default_factory=dict)
    memberships: dict[uuid.UUID, list[MembershipRow]] = field(default_factory=dict)


async def load_candidate_facts(
    db: AsyncSession,
    viewer_id: uuid.UUID,
    candidate_ids: Sequence[uuid.UUID],
    signals: matching.ViewerSignals,
) -> CandidatePage:
    """Facts the viewer may use about each candidate, in a fixed number of queries."""
    ids = list(dict.fromkeys(candidate_ids))
    if not ids:
        return CandidatePage()
    base = (
        await db.execute(
            select(
                User.id,
                StudentProfile.mentorship,
                StudentProfile.academic_year,
                UserPreferences.course_visibility,
            )
            .join(StudentProfile, StudentProfile.user_id == User.id)
            .join(UserPreferences, UserPreferences.user_id == User.id)
            .where(User.id.in_(ids))
        )
    ).all()
    memberships: dict[uuid.UUID, list[MembershipRow]] = defaultdict(list)
    for membership, university, major in (
        await db.execute(
            select(UM, University, Major)
            .join(University, University.id == UM.university_id)
            .outerjoin(Major, Major.id == UM.major_id)
            .where(UM.user_id.in_(ids), UM.is_public.is_(True))
        )
    ).all():
        memberships[membership.user_id].append((membership, university, major))
    interests: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    if signals.interest_ids:
        for user_id, interest_id in (
            await db.execute(
                select(UserInterest.user_id, UserInterest.interest_id).where(
                    UserInterest.user_id.in_(ids),
                    UserInterest.interest_id.in_(sorted(signals.interest_ids)),
                )
            )
        ).all():
            interests[user_id].add(interest_id)
    courses: dict[uuid.UUID, dict[uuid.UUID, matching.CandidateCourse]] = defaultdict(dict)
    if signals.course_ids:
        for user_id, course_id, status, course_status in (
            await db.execute(
                select(UserCourse.user_id, UserCourse.course_id, UserCourse.status, Course.status)
                .join(Course, Course.id == UserCourse.course_id)
                .where(
                    UserCourse.user_id.in_(ids),
                    UserCourse.course_id.in_(sorted(signals.course_ids)),
                )
            )
        ).all():
            courses[user_id][course_id] = matching.CandidateCourse(
                status=status, catalog_visible=course_status == ContentStatus.VISIBLE
            )
    community = set(
        (
            await db.execute(
                select(User.id).where(User.id.in_(ids), _community_clause(viewer_id, User.id))
            )
        ).scalars()
    )
    connected: set[uuid.UUID] = set()
    for user_a, user_b in (
        await db.execute(
            select(Connection.user_a_id, Connection.user_b_id).where(
                or_(
                    and_(Connection.user_a_id == viewer_id, Connection.user_b_id.in_(ids)),
                    and_(Connection.user_b_id == viewer_id, Connection.user_a_id.in_(ids)),
                )
            )
        )
    ).all():
        connected.add(user_b if user_a == viewer_id else user_a)

    facts = {
        user_id: matching.CandidateFacts(
            user_id=user_id,
            public_memberships=tuple(
                matching.MembershipFacts(
                    university_id=m.university_id,
                    relationship=m.relationship_type,
                    major_id=m.major_id,
                    is_transfer=m.is_transfer,
                    transferred_from_university_id=m.transferred_from_university_id,
                    is_public=m.is_public,
                )
                for m, _, _ in memberships.get(user_id, [])
            ),
            courses=courses.get(user_id, {}),
            course_visibility=course_visibility,
            in_viewer_community=user_id in community,
            connected=user_id in connected,
            interest_ids=frozenset(interests.get(user_id, set())),
            mentorship=mentorship,
            academic_year=academic_year,
        )
        for user_id, mentorship, academic_year, course_visibility in base
    }
    return CandidatePage(facts=facts, memberships=dict(memberships))


def _membership_matches(
    membership: UniversityMembership, membership_filter: MembershipFilter, now: datetime
) -> bool:
    f = membership_filter
    if f.university_ids and membership.university_id not in f.university_ids:
        return False
    if f.major_id is not None and membership.major_id != f.major_id:
        return False
    if f.relationships and membership.relationship_type not in f.relationships:
        return False
    if f.is_transfer is not None and membership.is_transfer != f.is_transfer:
        return False
    return not (
        f.verified_only
        and not matches_verified_filter(membership, now, campus_selected=bool(f.university_ids))
    )


def matched_affiliation(
    rows: Sequence[MembershipRow],
    membership_filter: MembershipFilter,
    now: datetime,
    group_names: dict[uuid.UUID, str] | None = None,
) -> AffiliationBadge | None:
    """Badge of the public membership that satisfied the filters (best one if several)."""
    candidates = [row for row in rows if _membership_matches(row[0], membership_filter, now)]
    if not candidates:
        return None
    membership, university, major = min(
        candidates,
        key=lambda row: (
            not row[0].is_primary,
            RELATIONSHIP_PRIORITY[row[0].relationship_type],
            not matches_verified_filter(
                row[0], now, campus_selected=bool(membership_filter.university_ids)
            ),
            row[1].name,
            row[0].id,
        ),
    )
    return build_affiliation_badge(membership, university, major, now, group_names)


@dataclass(frozen=True)
class _Lookups:
    labels: matching.MatchLabels
    courses: dict[uuid.UUID, CourseRef]
    interests: dict[uuid.UUID, InterestRef]


async def _load_lookups(
    db: AsyncSession, signals: matching.ViewerSignals, viewer: ViewerData
) -> _Lookups:
    major_names: dict[uuid.UUID, str] = {}
    if signals.major_ids:
        rows = await db.execute(
            select(Major.id, Major.name).where(Major.id.in_(sorted(signals.major_ids)))
        )
        major_names = {major_id: name for major_id, name in rows.all()}
    courses: dict[uuid.UUID, CourseRef] = {}
    if signals.course_ids:
        result = await db.execute(select(Course).where(Course.id.in_(sorted(signals.course_ids))))
        courses = {c.id: CourseRef.model_validate(c) for c in result.scalars()}
    interests: dict[uuid.UUID, InterestRef] = {}
    if signals.interest_ids:
        result = await db.execute(
            select(Interest).where(Interest.id.in_(sorted(signals.interest_ids)))
        )
        interests = {i.id: InterestRef.model_validate(i) for i in result.scalars()}
    labels = matching.MatchLabels(
        major_names=major_names,
        course_codes={course_id: ref.code for course_id, ref in courses.items()},
        interest_names={interest_id: ref.name for interest_id, ref in interests.items()},
        university_names={
            uid: viewer.university_names[uid]
            for uid in signals.current_university_ids
            if uid in viewer.university_names
        },
    )
    return _Lookups(labels=labels, courses=courses, interests=interests)


async def _build_cards(
    db: AsyncSession,
    viewer: User,
    viewer_data: ViewerData,
    signals: matching.ViewerSignals,
    weights: matching.Weights,
    filters: DiscoveryFilters,
    rows: Sequence[Any],
    now: datetime,
) -> list[StudentCard]:
    ids = [row.user_id for row in rows]
    if not ids:
        return []
    context = sorted(signals.context_university_ids or ())
    page = await load_candidate_facts(db, viewer.id, ids, signals)
    lookups = await _load_lookups(db, signals, viewer_data)
    summaries = await build_user_summaries(
        db, ids, viewer_id=viewer.id, university_id=context[0] if len(context) == 1 else None
    )
    eligibility = await evaluate_requests(db, viewer, ids, now=now)
    group_names = await shared_group_names(
        db, [row[0] for rows_ in page.memberships.values() for row in rows_]
    )
    cards: list[StudentCard] = []
    for row in rows:
        summary = summaries.get(row.user_id)
        facts = page.facts.get(row.user_id)
        allowed = eligibility.get(row.user_id)
        if summary is None or facts is None or allowed is None:
            continue  # deleted while the page was being built
        result = matching.evaluate(signals, facts, weights, lookups.labels)
        state = state_from_eligibility(row.user_id, allowed)
        shared_interests = [
            lookups.interests[i]
            for i in result.components.shared_interest_ids
            if i in lookups.interests
        ]
        shared_courses = [
            lookups.courses[c] for c in result.components.shared_course_ids if c in lookups.courses
        ]
        cards.append(
            StudentCard(
                user=summary,
                academic_year=facts.academic_year,
                affiliation=matched_affiliation(
                    page.memberships.get(row.user_id, []), filters.membership, now, group_names
                ),
                shared_interests=sorted(shared_interests, key=lambda r: (r.name.casefold(), r.id)),
                shared_courses=sorted(shared_courses, key=lambda r: (r.code, r.id)),
                match_score=matching.display_score(float(row.score)),
                match_reasons=[MatchReason(type=r.type, label=r.label) for r in result.reasons],
                match_explanation=result.explanation,
                can_request=allowed.can_request,
                cannot_request_reason=allowed.reason,
                can_ask_question=allowed.can_ask_question,
                connection_status=state.connection_status,
                pending_request_id=state.pending_request_id,
                connection_id=state.connection_id,
            )
        )
    return cards


async def _discover(
    db: AsyncSession,
    viewer: User,
    viewer_data: ViewerData,
    filters: DiscoveryFilters,
    *,
    context: Sequence[uuid.UUID] | None,
    recent: bool,
    limit: int,
    offset: int,
    with_total: bool = True,
) -> tuple[list[StudentCard], int]:
    now = datetime.now(UTC)
    weights = matching.Weights.from_settings(get_settings())
    signals = matching.derive_signals(
        viewer_data.facts, context_university_ids=context, course_filter=filters.course_id
    )
    conditions = candidate_conditions(viewer.id, filters, now)
    total = int((await db.execute(count_statement(conditions))).scalar_one()) if with_total else 0
    stmt = scored_statement(viewer.id, signals, weights, conditions, recent=recent, q=filters.q)
    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()
    cards = await _build_cards(db, viewer, viewer_data, signals, weights, filters, rows, now)
    return cards, total


async def search_students(
    db: AsyncSession,
    viewer: User,
    filters: DiscoveryFilters,
    *,
    recent: bool = False,
    limit: int,
    offset: int,
) -> tuple[list[StudentCard], int]:
    """Search (also university and course student lists). A university filter is also the
    scoring context (majors compared at that university)."""
    viewer_data = await load_viewer(db, viewer.id)
    return await _discover(
        db,
        viewer,
        viewer_data,
        filters,
        context=filters.membership.university_ids,
        recent=recent,
        limit=limit,
        offset=offset,
    )


async def resolve_context(
    db: AsyncSession,
    viewer_data: ViewerData,
    *,
    university_id: uuid.UUID | None,
    scope: RecommendationScope | None,
) -> list[uuid.UUID] | None:
    """Recommendation context: an explicit university; ``active`` = the active (else primary)
    membership's university; ``considered`` = memberships + saved universities; else overall."""
    if university_id is not None:
        return [university_id]
    if scope is RecommendationScope.ACTIVE:
        active = next(
            (m for m in viewer_data.memberships if m.id == viewer_data.active_membership_id), None
        ) or next((m for m in viewer_data.memberships if m.is_primary), None)
        return [active.university_id] if active else None
    if scope is RecommendationScope.CONSIDERED:
        saved = (
            await db.execute(
                select(SavedUniversity.university_id).where(
                    SavedUniversity.user_id == viewer_data.facts.user_id
                )
            )
        ).scalars()
        ids = sorted({m.university_id for m in viewer_data.memberships} | set(saved))
        return ids or None
    return None


async def recommend_students(
    db: AsyncSession,
    viewer: User,
    *,
    university_id: uuid.UUID | None,
    scope: RecommendationScope | None,
    limit: int,
) -> Recommendations:
    """Eligible members accepting requests, not already connected or pending, with a trusted
    verified public membership in context (when ``recommendations_require_verified``)."""
    viewer_data = await load_viewer(db, viewer.id)
    context = await resolve_context(db, viewer_data, university_id=university_id, scope=scope)
    filters = DiscoveryFilters(
        membership=MembershipFilter(
            university_ids=tuple(context) if context else None,
            verified_only=get_settings().recommendations_require_verified,
        ),
        accepting_requests_only=True,
        exclude_connected_and_pending=True,
    )
    cards, _ = await _discover(
        db,
        viewer,
        viewer_data,
        filters,
        context=context,
        recent=False,
        limit=limit,
        offset=0,
        with_total=False,
    )
    universities: list[UniversityRef] = []
    if context:
        result = await db.execute(
            select(University)
            .where(University.id.in_(context))
            .order_by(University.name, University.id)
        )
        universities = [UniversityRef.model_validate(u) for u in result.scalars()]
    return Recommendations(items=cards, scope=scope, universities=universities)


async def require_university(
    db: AsyncSession, viewer_id: uuid.UUID, university_id: uuid.UUID
) -> University:
    university = await db.get(University, university_id)
    if university is None or (not university.is_active and university.created_by_id != viewer_id):
        raise NotFoundError("We couldn't find that university.")
    return university


async def require_course(db: AsyncSession, viewer_id: uuid.UUID, course_id: uuid.UUID) -> Course:
    course = await db.get(Course, course_id)
    if course is None or (
        course.status != ContentStatus.VISIBLE and course.created_by_id != viewer_id
    ):
        raise NotFoundError("We couldn't find that course.")
    return course
