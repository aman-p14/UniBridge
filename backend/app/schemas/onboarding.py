"""``POST /onboarding/complete``: all six onboarding steps in one request."""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Self

from pydantic import AfterValidator, Field, model_validator

from app.core.enums import (
    AcademicYear,
    ConnectionGoal,
    CourseStatus,
    MembershipRelationship,
    MentorshipPreference,
    OnboardingGoal,
    ProfileVisibility,
)
from app.schemas.common import APIModel, SingleLine
from app.schemas.profiles import (
    MAX_COURSES,
    MAX_INTENDED_MAJORS,
    MAX_INTERESTS,
    MAX_SKILLS,
    CourseTerm,
    SkillName,
)

MAX_MEMBERSHIPS = 6
MAX_NEW_COURSES = 10

_SUBJECT = re.compile(r"[A-Z][A-Z0-9 &-]{0,11}")
_NUMBER = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\- ]{0,11}")


def _subject(value: str) -> str:
    value = value.upper()
    if not _SUBJECT.fullmatch(value):
        raise ValueError("Use the subject code, e.g. CS or MATH.")
    return value


def _number(value: str) -> str:
    if not _NUMBER.fullmatch(value):
        raise ValueError("Use the course number, e.g. 3345.")
    return value


CourseSubject = Annotated[SingleLine(12), AfterValidator(_subject)]
CourseNumber = Annotated[SingleLine(12), AfterValidator(_number)]
CourseTitle = SingleLine(200, min_length=2)


class OnboardingMembership(APIModel):
    university_id: uuid.UUID
    relationship: MembershipRelationship
    major_id: uuid.UUID | None = None
    graduation_year: int | None = Field(default=None, ge=1950, le=2100)
    start_year: int | None = Field(default=None, ge=1950, le=2100)
    is_transfer: bool = False
    transferred_from_university_id: uuid.UUID | None = None
    # Default: public for the primary enrolled/alumni affiliation, private otherwise.
    is_public: bool | None = None
    is_primary: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.transferred_from_university_id is not None:
            if not self.is_transfer:
                raise ValueError("Mark the affiliation as a transfer to add where you came from.")
            if self.transferred_from_university_id == self.university_id:
                raise ValueError("A university can't be the one you transferred from.")
        if (
            self.start_year is not None
            and self.graduation_year is not None
            and self.graduation_year < self.start_year
        ):
            raise ValueError("The graduation year can't be before the start year.")
        return self


class OnboardingCourse(APIModel):
    course_id: uuid.UUID
    status: CourseStatus
    term: CourseTerm | None = None


class OnboardingNewCourse(APIModel):
    """A course missing from the catalog (created hidden until a moderator approves it).
    Only for universities you attend or attended; it's added to your courses."""

    university_id: uuid.UUID
    subject: CourseSubject
    number: CourseNumber
    title: CourseTitle
    status: CourseStatus = CourseStatus.COMPLETED
    term: CourseTerm | None = None


class OnboardingPreferences(APIModel):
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


class OnboardingComplete(APIModel):
    """Lists left out (null) keep their current values; ``[]`` clears them."""

    goals: list[OnboardingGoal] = Field(default_factory=list, max_length=len(OnboardingGoal))
    memberships: list[OnboardingMembership] = Field(
        default_factory=list, max_length=MAX_MEMBERSHIPS
    )
    intended_major_ids: list[uuid.UUID] | None = Field(default=None, max_length=MAX_INTENDED_MAJORS)
    academic_year: AcademicYear | None = None
    courses: list[OnboardingCourse] | None = Field(default=None, max_length=MAX_COURSES)
    new_courses: list[OnboardingNewCourse] = Field(default_factory=list, max_length=MAX_NEW_COURSES)
    interest_ids: list[uuid.UUID] | None = Field(default=None, max_length=MAX_INTERESTS)
    skills: list[SkillName] | None = Field(default=None, max_length=MAX_SKILLS)
    connection_goals: list[ConnectionGoal] | None = Field(
        default=None, max_length=len(ConnectionGoal)
    )
    mentorship: MentorshipPreference | None = None
    available_to_help: bool | None = None
    preferences: OnboardingPreferences = Field(default_factory=OnboardingPreferences)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        universities = [m.university_id for m in self.memberships]
        if len(set(universities)) != len(universities):
            raise ValueError("Each university can only be added once.")
        if sum(1 for m in self.memberships if m.is_primary) > 1:
            raise ValueError("Choose only one primary university.")
        if len(self.courses or []) + len(self.new_courses) > MAX_COURSES:
            raise ValueError(f"You can list up to {MAX_COURSES} courses.")
        return self
