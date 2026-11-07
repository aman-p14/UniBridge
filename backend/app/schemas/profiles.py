"""Profile, preference and saved-profile shapes (``/profiles``, ``/preferences``)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field, field_validator

from app.core.enums import (
    AcademicYear,
    ConnectionGoal,
    ContentStatus,
    CourseStatus,
    MentorshipPreference,
    OnboardingGoal,
    ProfileVisibility,
)
from app.schemas.common import (
    AffiliationBadge,
    APIModel,
    DisplayName,
    Headline,
    MultiLine,
    SafeUrl,
    SingleLine,
)
from app.schemas.membership import MembershipOut
from app.schemas.refs import CourseRef, InterestRef, MajorRef, SkillRef, UserCourseRef
from app.services.connection_rules import CannotRequestReason

MAX_INTERESTS = 20
MAX_SKILLS = 30
MAX_COURSES = 60
MAX_INTENDED_MAJORS = 5
MAX_CLUBS = 10
MAX_PROJECTS = 5

# Optional text accepts "" (stored as NULL) so clients can clear a field either way.
Bio = MultiLine(1000, min_length=0)
Pronouns = SingleLine(30, min_length=0)
AvailabilityNote = SingleLine(200, min_length=0)
CareerGoals = MultiLine(500, min_length=0)
ClubName = SingleLine(60)
ProjectName = SingleLine(80)
ProjectDescription = MultiLine(300, min_length=0)
CourseTerm = SingleLine(20, min_length=0)

_LINK_LIKE = re.compile(
    r"://|\bwww\.|@|\b[\w-]+\.(?:com|org|ly|gg|xyz|info|biz|ru|cn|top)\b", re.IGNORECASE
)


def _no_links(value: str) -> str:
    if _LINK_LIKE.search(value):
        raise ValueError("Skill names can't contain links or email addresses.")
    return value


SkillName = Annotated[SingleLine(40), AfterValidator(_no_links)]


def reject_null(value: Any) -> Any:
    """``mode="before"`` validator body: explicit ``null`` isn't allowed for this field."""
    if value is None:
        raise ValueError("This field can't be empty.")
    return value


# --- Own profile --------------------------------------------------------------------------


class ProjectIn(APIModel):
    name: ProjectName
    description: ProjectDescription | None = None
    url: SafeUrl | None = None


class ProjectOut(APIModel):
    name: str
    description: str | None = None
    url: str | None = None


class ProfileUpdate(APIModel):
    """PATCH semantics: omitted fields are unchanged; ``null`` (or "") clears optional text."""

    display_name: DisplayName | None = None
    headline: Headline | None = None
    bio: Bio | None = None
    pronouns: Pronouns | None = None
    academic_year: AcademicYear | None = None
    is_international: bool | None = None
    mentorship: MentorshipPreference | None = None
    available_to_help: bool | None = None
    availability_note: AvailabilityNote | None = None
    connection_goals: list[ConnectionGoal] | None = Field(
        default=None, max_length=len(ConnectionGoal)
    )
    clubs: list[ClubName] | None = Field(default=None, max_length=MAX_CLUBS)
    career_goals: CareerGoals | None = None
    projects: list[ProjectIn] | None = Field(default=None, max_length=MAX_PROJECTS)

    @field_validator(
        "display_name",
        "mentorship",
        "available_to_help",
        "connection_goals",
        "clubs",
        "projects",
        mode="before",
    )
    @classmethod
    def _not_null(cls, value: Any) -> Any:
        return reject_null(value)

    @field_validator("connection_goals", "clubs")
    @classmethod
    def _dedupe(cls, value: list[Any] | None) -> list[Any] | None:
        return list(dict.fromkeys(value)) if value is not None else None


class PreferencesOut(APIModel):
    discoverable: bool
    profile_visibility: ProfileVisibility
    course_visibility: ProfileVisibility
    accepts_connection_requests: bool
    accepts_prospective_questions: bool
    show_academic_context: bool
    email_connection_requests: bool
    email_connection_accepted: bool
    email_messages: bool
    email_answers: bool
    active_membership_id: uuid.UUID | None = None


class PreferencesUpdate(APIModel):
    """PATCH semantics. ``active_membership_id`` must be one of your memberships (or null)."""

    discoverable: bool | None = None
    profile_visibility: ProfileVisibility | None = None
    course_visibility: ProfileVisibility | None = None
    accepts_connection_requests: bool | None = None
    accepts_prospective_questions: bool | None = None
    show_academic_context: bool | None = None
    email_connection_requests: bool | None = None
    email_connection_accepted: bool | None = None
    email_messages: bool | None = None
    email_answers: bool | None = None
    active_membership_id: uuid.UUID | None = None

    @field_validator(
        "discoverable",
        "profile_visibility",
        "course_visibility",
        "accepts_connection_requests",
        "accepts_prospective_questions",
        "show_academic_context",
        "email_connection_requests",
        "email_connection_accepted",
        "email_messages",
        "email_answers",
        mode="before",
    )
    @classmethod
    def _not_null(cls, value: Any) -> Any:
        return reject_null(value)


class CompletionItem(APIModel):
    key: str
    label: str
    hint: str


class ProfileCompletion(APIModel):
    percent: int = Field(ge=0, le=100)
    missing: list[CompletionItem]


class OwnProfile(APIModel):
    """The owner's full view of their profile (``GET /profiles/me``)."""

    user_id: uuid.UUID
    display_name: str
    headline: str | None = None
    bio: str | None = None
    pronouns: str | None = None
    academic_year: AcademicYear | None = None
    is_international: bool | None = None
    mentorship: MentorshipPreference
    available_to_help: bool
    availability_note: str | None = None
    connection_goals: list[ConnectionGoal]
    clubs: list[str]
    career_goals: str | None = None
    projects: list[ProjectOut]
    status: ContentStatus  # "hidden" when a moderator hid the profile
    interests: list[InterestRef]
    skills: list[SkillRef]
    courses: list[UserCourseRef]
    intended_majors: list[MajorRef]
    memberships: list[MembershipOut]
    preferences: PreferencesOut
    onboarding_completed: bool
    onboarding_goals: list[OnboardingGoal]
    completion: ProfileCompletion
    updated_at: datetime


# --- Replace-set inputs -----------------------------------------------------------------


class InterestSelection(APIModel):
    interest_ids: list[uuid.UUID] = Field(max_length=MAX_INTERESTS)


class SkillSelection(APIModel):
    skills: list[SkillName] = Field(max_length=MAX_SKILLS)


class CourseSelectionItem(APIModel):
    course_id: uuid.UUID
    status: CourseStatus
    term: CourseTerm | None = None


class CourseSelection(APIModel):
    courses: list[CourseSelectionItem] = Field(max_length=MAX_COURSES)


class IntendedMajorSelection(APIModel):
    major_ids: list[uuid.UUID] = Field(max_length=MAX_INTENDED_MAJORS)


class MyCourse(APIModel):
    course: CourseRef
    status: CourseStatus
    term: str | None = None
    # Other discoverable members who list this course and show courses to all members;
    # null when fewer than 5 (privacy).
    peer_count: int | None = None


# --- Someone else's profile -------------------------------------------------------------


class ConnectionStatus(StrEnum):
    NONE = "none"
    PENDING_OUTGOING = "pending_outgoing"
    PENDING_INCOMING = "pending_incoming"
    CONNECTED = "connected"


class RequestDirection(StrEnum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"


class ViewerContext(APIModel):
    connection_status: ConnectionStatus = ConnectionStatus.NONE
    connection_id: uuid.UUID | None = None
    pending_request_id: uuid.UUID | None = None
    request_direction: RequestDirection | None = None
    is_saved: bool = False
    can_request: bool = False
    cannot_request_reason: CannotRequestReason | None = None
    can_ask_question: bool = False
    can_message: bool = False
    conversation_id: uuid.UUID | None = None


class PublicCourse(APIModel):
    """A course on another member's profile. The term is never included."""

    id: uuid.UUID
    university_id: uuid.UUID
    code: str
    title: str
    status: CourseStatus


class PublicProfile(APIModel):
    """Field allow-list for viewing a member. Only public affiliations; ``is_international``
    only when true; ``courses`` is null when the owner's course visibility excludes you."""

    id: uuid.UUID
    display_name: str
    headline: str | None = None
    bio: str | None = None
    pronouns: str | None = None
    academic_year: AcademicYear | None = None
    is_international: Literal[True] | None = None
    mentorship: MentorshipPreference
    available_to_help: bool
    availability_note: str | None = None
    connection_goals: list[ConnectionGoal]
    clubs: list[str]
    career_goals: str | None = None
    projects: list[ProjectOut]
    interests: list[InterestRef]
    skills: list[SkillRef]
    affiliations: list[AffiliationBadge]
    courses: list[PublicCourse] | None = None
    is_demo: bool = False
    viewer_context: ViewerContext
