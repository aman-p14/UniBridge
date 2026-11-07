"""Catalog shapes: courses, interest groups and the institutional email-domain hint."""

from __future__ import annotations

import re
import uuid
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

from app.core.text import clean_single_line
from app.schemas.common import APIModel, SingleLine
from app.schemas.refs import CourseRef, InterestRef, UniversityRef

_SUBJECT_RE = re.compile(r"[A-Z0-9][A-Z0-9&/ -]{0,11}")
_NUMBER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,11}")


def _course_subject(value: str) -> str:
    cleaned = clean_single_line(value).upper()
    if not _SUBJECT_RE.fullmatch(cleaned):
        raise ValueError("Use the subject code from the course catalog, like CS or MATH.")
    return cleaned


def _course_number(value: str) -> str:
    cleaned = clean_single_line(value)
    if not _NUMBER_RE.fullmatch(cleaned):
        raise ValueError("Use the course number from the catalog, like 3345 or 101L.")
    return cleaned


# Pre-cleaning length caps stop oversized input; the patterns enforce the column limits (12).
CourseSubject = Annotated[str, StringConstraints(max_length=40), AfterValidator(_course_subject)]
CourseNumber = Annotated[str, StringConstraints(max_length=40), AfterValidator(_course_number)]
CourseTitle = SingleLine(200, min_length=2)


class CourseOut(CourseRef):
    """A course as returned by catalog endpoints.

    ``pending_review`` is true for a user-submitted course that a moderator hasn't approved yet;
    only its submitter sees it in lists until then.
    """

    pending_review: bool = False


class CourseDetail(APIModel):
    course: CourseOut
    university: UniversityRef
    question_count: int
    # Discoverable members who list the course and share courses with all members;
    # null when fewer than 5 (privacy).
    student_count: int | None = None


class CourseCard(APIModel):
    course: CourseOut
    question_count: int
    student_count: int | None = None


class CourseCreate(APIModel):
    """Submit a missing course. ``subject`` is upper-cased; both codes are trimmed."""

    university_id: uuid.UUID
    subject: CourseSubject
    number: CourseNumber
    title: CourseTitle


class InterestGroup(APIModel):
    category: str
    interests: list[InterestRef]


class EmailDomainCheck(APIModel):
    """Registration hint: ``institutional`` addresses may be lost after graduation, so the UI
    suggests a personal address for the account (institutional ones verify affiliations)."""

    institutional: bool
    university: UniversityRef | None = None
