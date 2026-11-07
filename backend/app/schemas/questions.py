"""Public questions and answers (``/questions*``, ``/answers*``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from app.core.enums import ContentStatus, QuestionCategory
from app.schemas.common import APIModel, MultiLine, PublicAuthor, SingleLine
from app.schemas.refs import CourseRef, MajorRef, UniversityRef

QuestionTitle = SingleLine(200, min_length=10)
QuestionBody = MultiLine(5000, min_length=20)
AnswerBody = MultiLine(5000, min_length=2)
EXCERPT_LENGTH = 220
# A question opens with this many answers; the rest page through ``GET .../answers``.
ANSWERS_PAGE = 30


class QuestionSort(StrEnum):
    NEWEST = "newest"
    ACTIVITY = "activity"  # latest answer (or the question itself when unanswered)
    HELPFUL = "helpful"  # most helpful votes on its answers
    ANSWERS = "answers"  # most answered
    RELEVANT = "relevant"  # full-text rank; needs ``q`` (the default when ``q`` is given)


class QuestionCreate(APIModel):
    university_id: uuid.UUID
    category: QuestionCategory
    title: QuestionTitle
    body: QuestionBody
    major_id: uuid.UUID | None = None
    course_id: uuid.UUID | None = None  # must be a course of ``university_id``
    # Show your public affiliation with this university next to the question. Default: your
    # "show academic context" preference.
    share_academic_context: bool | None = None


class QuestionUpdate(APIModel):
    """Only the fields you send change. The university can't change (answers refer to it)."""

    title: QuestionTitle | None = None
    body: QuestionBody | None = None
    category: QuestionCategory | None = None
    share_academic_context: bool | None = None


class AnswerCreate(APIModel):
    body: AnswerBody
    share_academic_context: bool | None = None


class AnswerUpdate(APIModel):
    body: AnswerBody | None = None
    share_academic_context: bool | None = None


class QuestionCard(APIModel):
    """A question in a list. ``author`` is null once the author deleted their account;
    ``author.masked`` when the author is unavailable to you."""

    id: uuid.UUID
    title: str
    excerpt: str
    category: QuestionCategory
    university: UniversityRef | None = None
    author: PublicAuthor | None = None
    answer_count: int = 0
    helpful_count: int = 0  # helpful votes on its answers
    has_accepted_answer: bool = False
    created_at: datetime
    edited_at: datetime | None = None
    last_activity_at: datetime
    is_saved: bool = False
    status: ContentStatus = ContentStatus.VISIBLE  # not "visible" only in your own lists


class AnswerViewer(APIModel):
    """What you may do with this answer (the server checks again on every request)."""

    is_author: bool = False
    voted: bool = False
    can_vote: bool = False
    can_edit: bool = False
    can_accept: bool = False  # you asked the question, and it isn't your answer


class AnswerOut(APIModel):
    id: uuid.UUID
    question_id: uuid.UUID
    body: str  # plain text
    author: PublicAuthor | None = None
    share_academic_context: bool = False
    is_accepted: bool = False
    accepted_at: datetime | None = None
    helpful_count: int = 0
    created_at: datetime
    edited_at: datetime | None = None
    status: ContentStatus = ContentStatus.VISIBLE  # your own answer may be hidden by moderators
    viewer: AnswerViewer = Field(default_factory=AnswerViewer)


class QuestionViewer(APIModel):
    is_author: bool = False
    is_saved: bool = False
    can_answer: bool = False
    can_edit: bool = False


class QuestionDetail(APIModel):
    id: uuid.UUID
    title: str
    body: str  # plain text
    category: QuestionCategory
    university: UniversityRef | None = None
    major: MajorRef | None = None
    course: CourseRef | None = None
    author: PublicAuthor | None = None
    share_academic_context: bool = False
    status: ContentStatus = ContentStatus.VISIBLE
    created_at: datetime
    edited_at: datetime | None = None
    answer_count: int = 0
    accepted_answer_id: uuid.UUID | None = None
    # Accepted first, then most helpful, then oldest; ``answers_has_more`` -> GET .../answers.
    answers: list[AnswerOut] = Field(default_factory=list)
    answers_has_more: bool = False
    viewer: QuestionViewer = Field(default_factory=QuestionViewer)


class VoteState(APIModel):
    answer_id: uuid.UUID
    helpful_count: int
    voted: bool


class AcceptState(APIModel):
    question_id: uuid.UUID
    accepted_answer_id: uuid.UUID | None = None


class AnswerSnippet(APIModel):
    """One of a member's answers, for their profile."""

    id: uuid.UUID
    question_id: uuid.UUID
    question_title: str
    university: UniversityRef | None = None
    excerpt: str
    is_accepted: bool = False
    helpful_count: int = 0
    created_at: datetime


class Contributions(APIModel):
    """A member's public Q&A activity, as you may see it (blocked or hidden content excluded)."""

    questions: int = 0
    answers: int = 0
    accepted_answers: int = 0
    helpful_votes: int = 0
    recent_questions: list[QuestionCard] = Field(default_factory=list)
    recent_answers: list[AnswerSnippet] = Field(default_factory=list)
