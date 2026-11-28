"""Discovery SQL: eligibility, filters and match scoring over the whole eligible set.

Every statement selects from ``users`` joined with ``user_preferences`` and
``student_profiles`` and applies:

* ``eligibility.discoverable_member_clause`` (active, email verified, visible profile, opted in);
* ``visibility.visible_to_viewer_clause`` (profile visibility, suspensions, blocks either way);
* all membership filters inside ONE ``EXISTS`` over the same *public* membership row, so
  "enrolled Math at A + prospective CS at B" never matches ``relationship=enrolled&major=CS``.

The score mirrors ``app.services.matching.raw_score`` with weights bound as parameters, and
ordering always ends with ``users.id`` so pages are deterministic.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Select, and_, case, exists, func, literal, literal_column, or_, select
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import (
    AcademicYear,
    ConnectionGoal,
    ConnectionRequestStatus,
    ContentStatus,
    MembershipRelationship,
    MentorshipPreference,
    ProfileVisibility,
)
from app.models.membership import UniversityMembership
from app.models.networking import Connection, ConnectionRequest
from app.models.profile import StudentProfile, UserCourse, UserInterest, UserSkill
from app.models.university import Course
from app.models.user import User, UserPreferences
from app.services import matching
from app.services.eligibility import discoverable_member_clause
from app.services.trust import verified_filter_clause
from app.services.visibility import (
    _community_clause,  # the "university" visibility rule; single source of truth
    visible_to_viewer_clause,
)

MENTORSHIP_FILTER_VALUES: dict[MentorshipPreference, tuple[MentorshipPreference, ...]] = {
    MentorshipPreference.OFFERING: (MentorshipPreference.OFFERING, MentorshipPreference.BOTH),
    MentorshipPreference.SEEKING: (MentorshipPreference.SEEKING, MentorshipPreference.BOTH),
}


@dataclass(frozen=True)
class MembershipFilter:
    """Conditions that must all hold on the *same* public membership row."""

    university_ids: tuple[uuid.UUID, ...] | None = None
    major_id: uuid.UUID | None = None
    relationships: tuple[MembershipRelationship, ...] | None = None
    is_transfer: bool | None = None
    verified_only: bool = False


@dataclass(frozen=True)
class DiscoveryFilters:
    q: str | None = None
    membership: MembershipFilter = field(default_factory=MembershipFilter)
    academic_year: AcademicYear | None = None
    course_id: uuid.UUID | None = None
    interest_ids: tuple[uuid.UUID, ...] = ()
    skill_ids: tuple[uuid.UUID, ...] = ()
    goals: tuple[ConnectionGoal, ...] = ()
    mentorship: MentorshipPreference | None = None
    available_to_help: bool | None = None
    # Recommendations only.
    accepting_requests_only: bool = False
    exclude_connected_and_pending: bool = False


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def connected_clause(viewer_id: uuid.UUID) -> ColumnElement[bool]:
    return exists().where(
        or_(
            and_(Connection.user_a_id == viewer_id, Connection.user_b_id == User.id),
            and_(Connection.user_b_id == viewer_id, Connection.user_a_id == User.id),
        )
    )


def pending_request_clause(viewer_id: uuid.UUID) -> ColumnElement[bool]:
    return exists().where(
        ConnectionRequest.status == ConnectionRequestStatus.PENDING,
        or_(
            and_(
                ConnectionRequest.sender_id == viewer_id, ConnectionRequest.recipient_id == User.id
            ),
            and_(
                ConnectionRequest.sender_id == User.id, ConnectionRequest.recipient_id == viewer_id
            ),
        ),
    )


def courses_visible_clause(viewer_id: uuid.UUID) -> ColumnElement[bool]:
    """SQL mirror of ``matching.courses_visible_to_viewer`` for the candidate ``User``."""
    return or_(
        UserPreferences.course_visibility == ProfileVisibility.MEMBERS,
        connected_clause(viewer_id),
        and_(
            UserPreferences.course_visibility == ProfileVisibility.UNIVERSITY,
            _community_clause(viewer_id, User.id),
        ),
    )


def membership_filter_clause(membership_filter: MembershipFilter) -> ColumnElement[bool] | None:
    m = aliased(UniversityMembership)
    conditions: list[ColumnElement[bool]] = []
    if membership_filter.university_ids:
        conditions.append(m.university_id.in_(membership_filter.university_ids))
    if membership_filter.major_id is not None:
        conditions.append(m.major_id == membership_filter.major_id)
    if membership_filter.relationships:
        conditions.append(m.relationship_type.in_(membership_filter.relationships))
    if membership_filter.is_transfer is not None:
        conditions.append(m.is_transfer.is_(membership_filter.is_transfer))
    if membership_filter.verified_only:
        # Campus-specific when a campus is selected; a shared district/system domain otherwise
        # counts as a verified school email (app.services.trust).
        conditions.append(
            verified_filter_clause(m, campus_selected=bool(membership_filter.university_ids))
        )
    if not conditions:
        return None
    return exists().where(m.user_id == User.id, m.is_public.is_(True), *conditions)


def _text_clause(q: str) -> ColumnElement[bool]:
    tsquery = func.websearch_to_tsquery(literal_column("'simple'::regconfig"), q).op("||")(
        func.websearch_to_tsquery(literal_column("'english'::regconfig"), q)
    )
    return or_(
        StudentProfile.search_vector.op("@@")(tsquery),
        StudentProfile.display_name.ilike(f"%{escape_like(q)}%", escape="\\"),
        StudentProfile.display_name.op("%")(q),
    )


def _lists_course_clause(viewer_id: uuid.UUID, course_id: uuid.UUID) -> ColumnElement[bool]:
    """Candidate completed/is taking ``course_id`` and shows their courses to the viewer."""
    uc = aliased(UserCourse)
    course = aliased(Course)
    listed = (
        select(literal(1))
        .select_from(uc)
        .join(course, course.id == uc.course_id)
        .where(
            uc.user_id == User.id,
            uc.course_id == course_id,
            uc.status.in_(sorted(matching.TAKEN_COURSE_STATUSES)),
            course.status == ContentStatus.VISIBLE,
        )
        .exists()
    )
    return and_(listed, courses_visible_clause(viewer_id))


def candidate_conditions(
    viewer_id: uuid.UUID, filters: DiscoveryFilters, now: datetime
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [
        discoverable_member_clause(now),
        visible_to_viewer_clause(viewer_id),
    ]
    membership = membership_filter_clause(filters.membership)
    if membership is not None:
        conditions.append(membership)
    if filters.q:
        conditions.append(_text_clause(filters.q))
    if filters.academic_year is not None:
        conditions.append(StudentProfile.academic_year == filters.academic_year)
    if filters.course_id is not None:
        conditions.append(_lists_course_clause(viewer_id, filters.course_id))
    if filters.interest_ids:
        ui = aliased(UserInterest)
        conditions.append(
            exists().where(ui.user_id == User.id, ui.interest_id.in_(filters.interest_ids))
        )
    if filters.skill_ids:
        us = aliased(UserSkill)
        conditions.append(exists().where(us.user_id == User.id, us.skill_id.in_(filters.skill_ids)))
    if filters.goals:
        conditions.append(
            StudentProfile.connection_goals.overlap(
                sa.cast(
                    [goal.value for goal in filters.goals], StudentProfile.connection_goals.type
                )
            )
        )
    if filters.mentorship is not None:
        values = MENTORSHIP_FILTER_VALUES.get(filters.mentorship, (filters.mentorship,))
        conditions.append(StudentProfile.mentorship.in_(values))
    if filters.available_to_help is not None:
        conditions.append(StudentProfile.available_to_help.is_(filters.available_to_help))
    if filters.accepting_requests_only:
        conditions.append(UserPreferences.accepts_connection_requests.is_(True))
    if filters.exclude_connected_and_pending:
        conditions.append(~connected_clause(viewer_id))
        conditions.append(~pending_request_clause(viewer_id))
    return conditions


@dataclass(frozen=True)
class ScoreColumns:
    major_match: ColumnElement[Any]
    overlap: ColumnElement[Any]
    shared: ColumnElement[Any]
    journey: ColumnElement[Any]
    score: ColumnElement[Any]


def _points(condition: ColumnElement[bool], points: int) -> ColumnElement[Any]:
    return case((condition, literal(points)), else_=literal(0))


def score_columns(
    viewer_id: uuid.UUID, signals: matching.ViewerSignals, weights: matching.Weights
) -> ScoreColumns:
    """Per-candidate components and score (see ``app.services.matching`` for the formula)."""
    zero: ColumnElement[Any] = literal(0)
    context = sorted(signals.context_university_ids or ())

    major_match = zero
    if signals.major_ids:
        m = aliased(UniversityMembership)
        conditions = [
            m.user_id == User.id,
            m.is_public.is_(True),
            m.major_id.in_(sorted(signals.major_ids)),
        ]
        if context:
            conditions.append(m.university_id.in_(context))
        major_match = _points(exists().where(*conditions), 1)

    overlap = zero
    if signals.course_ids:
        uc = aliased(UserCourse)
        course = aliased(Course)
        count = (
            select(func.count())
            .select_from(uc)
            .join(course, course.id == uc.course_id)
            .where(
                uc.user_id == User.id,
                uc.status.in_(sorted(matching.TAKEN_COURSE_STATUSES)),
                course.status == ContentStatus.VISIBLE,
                uc.course_id.in_(sorted(signals.course_ids)),
            )
            .scalar_subquery()
        )
        overlap = case((courses_visible_clause(viewer_id), count), else_=literal(0))

    shared = zero
    if signals.interest_ids:
        ui = aliased(UserInterest)
        shared = (
            select(func.count())
            .select_from(ui)
            .where(ui.user_id == User.id, ui.interest_id.in_(sorted(signals.interest_ids)))
            .scalar_subquery()
        )

    journey_terms: list[ColumnElement[Any]] = []
    if signals.has_transfer:
        mt = aliased(UniversityMembership)
        journey_terms.append(
            _points(
                exists().where(
                    mt.user_id == User.id, mt.is_public.is_(True), mt.is_transfer.is_(True)
                ),
                matching.BOTH_TRANSFER_POINTS,
            )
        )
    if signals.current_university_ids:
        mf = aliased(UniversityMembership)
        journey_terms.append(
            _points(
                exists().where(
                    mf.user_id == User.id,
                    mf.is_public.is_(True),
                    mf.transferred_from_university_id.in_(sorted(signals.current_university_ids)),
                ),
                matching.TRANSFERRED_FROM_POINTS,
            )
        )
    mentorship_conditions: list[ColumnElement[bool]] = []
    if signals.seeks_mentorship:
        mentorship_conditions.append(
            StudentProfile.mentorship.in_(sorted(matching.OFFERS_MENTORSHIP))
        )
    if signals.offers_mentorship:
        mentorship_conditions.append(
            StudentProfile.mentorship.in_(sorted(matching.SEEKS_MENTORSHIP))
        )
    if mentorship_conditions:
        journey_terms.append(_points(or_(*mentorship_conditions), matching.MENTORSHIP_POINTS))
    if signals.academic_year is not None:
        journey_terms.append(
            _points(
                StudentProfile.academic_year == signals.academic_year, matching.SAME_YEAR_POINTS
            )
        )
    journey = zero
    for term in journey_terms:
        journey = term if journey is zero else journey + term

    score = (
        literal(weights.major) * major_match
        + literal(weights.courses)
        * func.least(literal(1.0), sa.cast(overlap, sa.Float) / matching.COURSE_SATURATION)
        + literal(weights.interests)
        * func.least(literal(1.0), sa.cast(shared, sa.Float) / matching.INTEREST_SATURATION)
        + func.least(literal(weights.journey), journey)
    )
    return ScoreColumns(
        major_match=major_match, overlap=overlap, shared=shared, journey=journey, score=score
    )


def _from_candidates(*columns: Any) -> Select[Any]:
    return (
        select(*columns)
        .select_from(User)
        .join(UserPreferences, UserPreferences.user_id == User.id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
    )


def count_statement(conditions: list[ColumnElement[bool]]) -> Select[Any]:
    return _from_candidates(func.count()).where(*conditions)


def name_match_rank(q: str) -> ColumnElement[int]:
    """0: the display name is the query; 1: the name contains it; 2: any other match (fuzzy
    name, headline, bio, clubs, projects). Someone who types a full name finds that person
    first, even among many similar names."""
    return case(
        (func.lower(StudentProfile.display_name) == q.lower(), literal(0)),
        (StudentProfile.display_name.ilike(f"%{escape_like(q)}%", escape="\\"), literal(1)),
        else_=literal(2),
    )


def scored_statement(
    viewer_id: uuid.UUID,
    signals: matching.ViewerSignals,
    weights: matching.Weights,
    conditions: list[ColumnElement[bool]],
    *,
    recent: bool = False,
    q: str | None = None,
) -> Select[Any]:
    """``(user_id, score, major_match, overlap, shared, journey)`` for every eligible candidate,
    ordered by ``score DESC, id`` (or ``created_at DESC, id`` when ``recent``). In relevance
    order a text query ``q`` puts name matches first (see ``name_match_rank``)."""
    cols = score_columns(viewer_id, signals, weights)
    score = cols.score.label("score")
    stmt = _from_candidates(
        User.id.label("user_id"),
        score,
        cols.major_match.label("major_match"),
        cols.overlap.label("overlap"),
        cols.shared.label("shared"),
        cols.journey.label("journey"),
    ).where(*conditions)
    if recent:
        return stmt.order_by(User.created_at.desc(), User.id)
    first = [name_match_rank(q)] if q else []
    return stmt.order_by(*first, score.desc(), User.id)
