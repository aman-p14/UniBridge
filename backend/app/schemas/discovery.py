"""Discovery shapes: student cards, search sorting and recommendations."""

from __future__ import annotations

import uuid
from enum import StrEnum

from pydantic import Field

from app.core.enums import AcademicYear
from app.schemas.common import AffiliationBadge, APIModel, UserSummary
from app.schemas.profiles import ConnectionStatus
from app.schemas.refs import CourseRef, InterestRef, UniversityRef
from app.services.connection_rules import CannotRequestReason
from app.services.matching import MatchReasonType


class SearchSort(StrEnum):
    RELEVANCE = "relevance"
    RECENT = "recent"


class RecommendationScope(StrEnum):
    ACTIVE = "active"  # the active (else primary) membership's university
    CONSIDERED = "considered"  # every university in my memberships and saved list


class MatchReason(APIModel):
    type: MatchReasonType
    label: str


class StudentCard(APIModel):
    """A discoverable member as a search/recommendation result.

    ``affiliation`` is the public membership that matched the filters (or the best public one);
    shared items and reasons only use data the viewer is allowed to see.
    """

    user: UserSummary
    academic_year: AcademicYear | None = None
    affiliation: AffiliationBadge | None = None
    shared_interests: list[InterestRef] = Field(default_factory=list)
    shared_courses: list[CourseRef] = Field(default_factory=list)
    match_score: int = Field(ge=0, le=100)
    match_reasons: list[MatchReason] = Field(default_factory=list)
    match_explanation: str | None = None
    can_request: bool
    cannot_request_reason: CannotRequestReason | None = None
    can_ask_question: bool
    # Where the viewer stands with this member (same rules as GET /connections/status/{id}).
    connection_status: ConnectionStatus = ConnectionStatus.NONE
    pending_request_id: uuid.UUID | None = None
    connection_id: uuid.UUID | None = None


class Recommendations(APIModel):
    items: list[StudentCard]
    scope: RecommendationScope | None = None
    universities: list[UniversityRef] = Field(
        default_factory=list, description="Universities used as context (empty = overall)"
    )
