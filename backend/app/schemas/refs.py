"""Small reference shapes embedded in many responses."""

from __future__ import annotations

import uuid

from app.core.enums import CourseStatus, DataSource
from app.schemas.common import APIModel


class UniversityRef(APIModel):
    id: uuid.UUID
    slug: str
    name: str
    short_name: str | None = None


class MajorRef(APIModel):
    id: uuid.UUID
    slug: str
    name: str
    field: str | None = None


class CourseRef(APIModel):
    id: uuid.UUID
    university_id: uuid.UUID
    subject: str
    number: str
    title: str
    code: str
    data_source: DataSource


class InterestRef(APIModel):
    id: uuid.UUID
    slug: str
    name: str
    category: str


class SkillRef(APIModel):
    id: uuid.UUID
    slug: str
    name: str


class UserCourseRef(APIModel):
    course: CourseRef
    status: CourseStatus
    term: str | None = None
