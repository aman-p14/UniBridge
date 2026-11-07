"""Pure-Python reference implementation of discovery scoring, reasons and explanations.

``app.repositories.discovery_queries`` scores the *whole* eligible set in SQL. This module
recomputes the same components for the returned page from plain, privacy-filtered facts and
turns them into ``match_reasons`` and a ``match_explanation``. A parity test
(``tests/test_matching.py``) keeps both implementations in step.

Score (weights bound from settings, docs/architecture.md section 5)::

    w_major     * major_match                 (candidate public major in the viewer's majors)
  + w_courses   * min(1, shared_courses / 2)  (candidate completed/current courses visible to
                                               the viewer, in the viewer's current/planned set)
  + w_interests * min(1, shared_interests / 3)
  + min(w_journey, journey_points)

    journey_points = 10 both transfer students
                   +  5 candidate transferred from a university the viewer attends
                   +  5 complementary mentorship (seeking/both <-> offering/both)
                   +  5 same academic year

The viewer's side may use the viewer's own private data (it only personalizes their results).
The candidate's side only uses what the viewer may see: public memberships, courses allowed by
the candidate's ``course_visibility`` (and visible in the catalog), interests, mentorship and
academic year. ``is_international`` is never used.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from app.core.config import Settings
from app.core.enums import (
    AcademicYear,
    CourseStatus,
    MembershipRelationship,
    MentorshipPreference,
    ProfileVisibility,
)

TAKEN_COURSE_STATUSES = frozenset({CourseStatus.COMPLETED, CourseStatus.CURRENT})
VIEWER_COURSE_STATUSES = frozenset({CourseStatus.CURRENT, CourseStatus.PLANNED})
SEEKS_MENTORSHIP = frozenset({MentorshipPreference.SEEKING, MentorshipPreference.BOTH})
OFFERS_MENTORSHIP = frozenset({MentorshipPreference.OFFERING, MentorshipPreference.BOTH})

COURSE_SATURATION = 2  # shared courses at which the course component is maxed out
INTEREST_SATURATION = 3
BOTH_TRANSFER_POINTS = 10
TRANSFERRED_FROM_POINTS = 5
MENTORSHIP_POINTS = 5
SAME_YEAR_POINTS = 5


class MatchReasonType(StrEnum):
    SAME_MAJOR = "same_major"
    SHARED_COURSES = "shared_courses"
    SHARED_INTERESTS = "shared_interests"
    SAME_ACADEMIC_YEAR = "same_academic_year"
    TRANSFER_EXPERIENCE = "transfer_experience"
    TRANSFERRED_FROM_YOUR_UNIVERSITY = "transferred_from_your_university"
    MENTORSHIP = "mentorship"


class MentorshipMatch(StrEnum):
    OFFERS = "offers"  # the candidate offers the mentorship the viewer is looking for
    SEEKS = "seeks"  # the candidate is looking for the mentorship the viewer offers


@dataclass(frozen=True)
class Weights:
    major: int
    courses: int
    interests: int
    journey: int

    @classmethod
    def from_settings(cls, settings: Settings) -> Weights:
        return cls(
            major=settings.match_weight_major,
            courses=settings.match_weight_courses,
            interests=settings.match_weight_interests,
            journey=settings.match_weight_journey,
        )


@dataclass(frozen=True)
class MembershipFacts:
    university_id: uuid.UUID
    relationship: MembershipRelationship
    major_id: uuid.UUID | None = None
    is_transfer: bool = False
    transferred_from_university_id: uuid.UUID | None = None
    is_public: bool = False


@dataclass(frozen=True)
class ViewerFacts:
    """Everything about the viewer that personalizes scoring (their own data, private too)."""

    user_id: uuid.UUID
    memberships: Sequence[MembershipFacts] = ()
    intended_major_ids: Collection[uuid.UUID] = frozenset()
    courses: Mapping[uuid.UUID, CourseStatus] = field(default_factory=dict)
    interest_ids: Collection[uuid.UUID] = frozenset()
    mentorship: MentorshipPreference = MentorshipPreference.NONE
    academic_year: AcademicYear | None = None


@dataclass(frozen=True)
class ViewerSignals:
    """Viewer-side sets derived once per request; SQL binds exactly these values."""

    major_ids: frozenset[uuid.UUID]
    course_ids: frozenset[uuid.UUID]
    interest_ids: frozenset[uuid.UUID]
    has_transfer: bool
    current_university_ids: frozenset[uuid.UUID]
    mentorship: MentorshipPreference
    academic_year: AcademicYear | None
    context_university_ids: frozenset[uuid.UUID] | None

    @property
    def seeks_mentorship(self) -> bool:
        return self.mentorship in SEEKS_MENTORSHIP

    @property
    def offers_mentorship(self) -> bool:
        return self.mentorship in OFFERS_MENTORSHIP


def derive_signals(
    viewer: ViewerFacts,
    *,
    context_university_ids: Collection[uuid.UUID] | None = None,
    course_filter: uuid.UUID | None = None,
) -> ViewerSignals:
    """Viewer majors are their membership majors (only those at the context universities when
    any of them has a major) plus intended majors. Viewer courses are their current/planned
    courses, or just the course being filtered on."""
    context = frozenset(context_university_ids) if context_university_ids else None
    all_majors = {m.major_id for m in viewer.memberships if m.major_id is not None}
    membership_majors = all_majors
    if context is not None:
        context_majors = {
            m.major_id
            for m in viewer.memberships
            if m.major_id is not None and m.university_id in context
        }
        membership_majors = context_majors or all_majors
    if course_filter is not None:
        course_ids = frozenset({course_filter})
    else:
        course_ids = frozenset(
            cid for cid, status in viewer.courses.items() if status in VIEWER_COURSE_STATUSES
        )
    return ViewerSignals(
        major_ids=frozenset(membership_majors | set(viewer.intended_major_ids)),
        course_ids=course_ids,
        interest_ids=frozenset(viewer.interest_ids),
        has_transfer=any(m.is_transfer for m in viewer.memberships),
        current_university_ids=frozenset(
            m.university_id
            for m in viewer.memberships
            if m.relationship == MembershipRelationship.ENROLLED
        ),
        mentorship=viewer.mentorship,
        academic_year=viewer.academic_year,
        context_university_ids=context,
    )


@dataclass(frozen=True)
class CandidateCourse:
    status: CourseStatus
    catalog_visible: bool  # courses.status = visible (pending submissions never count)


@dataclass(frozen=True)
class CandidateFacts:
    """A candidate as the viewer may see them (only public memberships are ever included)."""

    user_id: uuid.UUID
    public_memberships: Sequence[MembershipFacts] = ()
    courses: Mapping[uuid.UUID, CandidateCourse] = field(default_factory=dict)
    course_visibility: ProfileVisibility = ProfileVisibility.UNIVERSITY
    in_viewer_community: bool = False  # visibility "university" rule
    connected: bool = False
    interest_ids: Collection[uuid.UUID] = frozenset()
    mentorship: MentorshipPreference = MentorshipPreference.NONE
    academic_year: AcademicYear | None = None


def courses_visible_to_viewer(
    course_visibility: ProfileVisibility, *, connected: bool, in_community: bool
) -> bool:
    """Levels are ordered (members > university > connections); connections always qualify."""
    return (
        course_visibility == ProfileVisibility.MEMBERS
        or connected
        or (course_visibility == ProfileVisibility.UNIVERSITY and in_community)
    )


@dataclass(frozen=True)
class MatchComponents:
    matched_major_ids: frozenset[uuid.UUID]
    shared_course_ids: frozenset[uuid.UUID]
    shared_interest_ids: frozenset[uuid.UUID]
    both_transfer: bool
    transferred_from_ids: frozenset[uuid.UUID]
    mentorship: MentorshipMatch | None
    same_academic_year: AcademicYear | None

    @property
    def major_match(self) -> bool:
        return bool(self.matched_major_ids)

    @property
    def overlap(self) -> int:
        return len(self.shared_course_ids)

    @property
    def shared(self) -> int:
        return len(self.shared_interest_ids)

    @property
    def journey_points(self) -> int:
        return (
            (BOTH_TRANSFER_POINTS if self.both_transfer else 0)
            + (TRANSFERRED_FROM_POINTS if self.transferred_from_ids else 0)
            + (MENTORSHIP_POINTS if self.mentorship is not None else 0)
            + (SAME_YEAR_POINTS if self.same_academic_year is not None else 0)
        )


def compute_components(signals: ViewerSignals, candidate: CandidateFacts) -> MatchComponents:
    public = [m for m in candidate.public_memberships if m.is_public]
    context = signals.context_university_ids
    matched_majors = frozenset(
        m.major_id
        for m in public
        if m.major_id is not None
        and m.major_id in signals.major_ids
        and (context is None or m.university_id in context)
    )
    taken: set[uuid.UUID] = set()
    if courses_visible_to_viewer(
        candidate.course_visibility,
        connected=candidate.connected,
        in_community=candidate.in_viewer_community,
    ):
        taken = {
            cid
            for cid, course in candidate.courses.items()
            if course.status in TAKEN_COURSE_STATUSES and course.catalog_visible
        }
    mentorship: MentorshipMatch | None = None
    if signals.seeks_mentorship and candidate.mentorship in OFFERS_MENTORSHIP:
        mentorship = MentorshipMatch.OFFERS
    elif signals.offers_mentorship and candidate.mentorship in SEEKS_MENTORSHIP:
        mentorship = MentorshipMatch.SEEKS
    same_year = (
        candidate.academic_year
        if signals.academic_year is not None and candidate.academic_year == signals.academic_year
        else None
    )
    return MatchComponents(
        matched_major_ids=matched_majors,
        shared_course_ids=frozenset(taken & signals.course_ids),
        shared_interest_ids=frozenset(set(candidate.interest_ids) & signals.interest_ids),
        both_transfer=signals.has_transfer and any(m.is_transfer for m in public),
        transferred_from_ids=frozenset(
            m.transferred_from_university_id
            for m in public
            if m.transferred_from_university_id is not None
            and m.transferred_from_university_id in signals.current_university_ids
        ),
        mentorship=mentorship,
        same_academic_year=same_year,
    )


def raw_score(components: MatchComponents, weights: Weights) -> float:
    return (
        weights.major * (1 if components.major_match else 0)
        + weights.courses * min(1.0, components.overlap / COURSE_SATURATION)
        + weights.interests * min(1.0, components.shared / INTEREST_SATURATION)
        + min(weights.journey, components.journey_points)
    )


def display_score(raw: float) -> int:
    """Integer 0-100 shown on cards (round half up, so SQL and Python agree)."""
    return max(0, min(100, math.floor(raw + 0.5)))


# --- Reasons & explanations -------------------------------------------------------------


@dataclass(frozen=True)
class MatchLabels:
    """Display names for viewer-side ids (the shared items are always a subset of these)."""

    major_names: Mapping[uuid.UUID, str] = field(default_factory=dict)
    course_codes: Mapping[uuid.UUID, str] = field(default_factory=dict)
    interest_names: Mapping[uuid.UUID, str] = field(default_factory=dict)
    university_names: Mapping[uuid.UUID, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Reason:
    type: MatchReasonType
    label: str


YEAR_PLURALS: dict[AcademicYear, str] = {
    AcademicYear.FRESHMAN: "freshmen",
    AcademicYear.SOPHOMORE: "sophomores",
    AcademicYear.JUNIOR: "juniors",
    AcademicYear.SENIOR: "seniors",
    AcademicYear.GRADUATE: "graduate students",
    AcademicYear.DOCTORAL: "doctoral students",
}


def _names(ids: Collection[uuid.UUID], mapping: Mapping[uuid.UUID, str]) -> list[str]:
    return sorted((mapping[i] for i in ids if i in mapping), key=str.casefold)


def join_words(items: Sequence[str]) -> str:
    """ "A", "A and B", "A, B, and C"."""
    if len(items) <= 1:
        return "".join(items)
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _limited(names: Sequence[str], limit: int = 3) -> str:
    if len(names) <= limit:
        return join_words(names)
    return join_words([*names[:limit], f"{len(names) - limit} more"])


def build_reasons(components: MatchComponents, labels: MatchLabels) -> list[Reason]:
    reasons: list[Reason] = []
    majors = _names(components.matched_major_ids, labels.major_names)
    if majors:
        reasons.append(Reason(MatchReasonType.SAME_MAJOR, f"You both study {_limited(majors, 2)}"))
    courses = _names(components.shared_course_ids, labels.course_codes)
    if courses:
        label = (
            f"Shared course: {courses[0]}"
            if len(courses) == 1
            else f"{len(courses)} shared courses: {_limited(courses)}"
        )
        reasons.append(Reason(MatchReasonType.SHARED_COURSES, label))
    interests = _names(components.shared_interest_ids, labels.interest_names)
    if interests:
        label = (
            f"Shared interest: {interests[0]}"
            if len(interests) == 1
            else f"{len(interests)} shared interests: {_limited(interests)}"
        )
        reasons.append(Reason(MatchReasonType.SHARED_INTERESTS, label))
    if components.same_academic_year is not None:
        plural = YEAR_PLURALS.get(components.same_academic_year)
        label = f"You're both {plural}" if plural else "You're in the same academic year"
        reasons.append(Reason(MatchReasonType.SAME_ACADEMIC_YEAR, label))
    if components.both_transfer:
        reasons.append(Reason(MatchReasonType.TRANSFER_EXPERIENCE, "You're both transfer students"))
    if components.transferred_from_ids:
        schools = _names(components.transferred_from_ids, labels.university_names)
        label = (
            f"Transferred from {join_words(schools)}, where you study"
            if schools
            else "Transferred from a university you attend"
        )
        reasons.append(Reason(MatchReasonType.TRANSFERRED_FROM_YOUR_UNIVERSITY, label))
    if components.mentorship is MentorshipMatch.OFFERS:
        reasons.append(
            Reason(MatchReasonType.MENTORSHIP, "Offers the mentorship you're looking for")
        )
    elif components.mentorship is MentorshipMatch.SEEKS:
        reasons.append(Reason(MatchReasonType.MENTORSHIP, "Looking for the mentorship you offer"))
    return reasons


def build_explanation(components: MatchComponents, labels: MatchLabels) -> str | None:
    """One sentence, e.g. "Recommended because you both study Computer Science, share an
    interest in Robotics, and this student has transfer experience." None without reasons."""
    shared: list[str] = []  # clauses whose subject is "you"
    majors = _names(components.matched_major_ids, labels.major_names)
    if majors:
        shared.append(f"both study {_limited(majors, 2)}")
    courses = _names(components.shared_course_ids, labels.course_codes)
    if courses:
        shared.append(f"share {_limited(courses)}")
    interests = _names(components.shared_interest_ids, labels.interest_names)
    if interests:
        noun = "an interest" if len(interests) == 1 else "interests"
        shared.append(f"share {noun} in {_limited(interests)}")
    if components.same_academic_year is not None:
        plural = YEAR_PLURALS.get(components.same_academic_year)
        shared.append(f"are both {plural}" if plural else "are in the same academic year")
    theirs: list[str] = []  # clauses whose subject is "this student"
    if components.both_transfer:
        theirs.append("has transfer experience")
    if components.transferred_from_ids:
        schools = _names(components.transferred_from_ids, labels.university_names)
        theirs.append(
            f"transferred from {join_words(schools)}" if schools else "transferred from your school"
        )
    if components.mentorship is MentorshipMatch.OFFERS:
        theirs.append("offers mentorship")
    elif components.mentorship is MentorshipMatch.SEEKS:
        theirs.append("is looking for a mentor")
    clauses: list[str] = []
    if shared:
        clauses.append(f"you {shared[0]}")
        clauses.extend(shared[1:])
    if theirs:
        clauses.append(f"this student {join_words(theirs)}")
    if not clauses:
        return None
    return f"Recommended because {join_words(clauses)}."


@dataclass(frozen=True)
class MatchResult:
    components: MatchComponents
    score: float
    match_score: int
    reasons: list[Reason]
    explanation: str | None


def evaluate(
    signals: ViewerSignals,
    candidate: CandidateFacts,
    weights: Weights,
    labels: MatchLabels | None = None,
) -> MatchResult:
    labels = labels or MatchLabels()
    components = compute_components(signals, candidate)
    score = raw_score(components, weights)
    return MatchResult(
        components=components,
        score=score,
        match_score=display_score(score),
        reasons=build_reasons(components, labels),
        explanation=build_explanation(components, labels),
    )
