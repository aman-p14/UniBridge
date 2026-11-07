"""University directory shapes: cards, detail and user suggestions."""

from __future__ import annotations

import uuid
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, StringConstraints

from app.core.enums import DataSource
from app.schemas.common import APIModel, SafeUrl, SingleLine
from app.schemas.membership import MembershipOut
from app.schemas.refs import MajorRef

MAX_WEBSITE_URL_LENGTH = 300  # universities.website_url


def _max_url_length(url: object) -> object:
    if len(str(url)) > MAX_WEBSITE_URL_LENGTH:
        raise ValueError(f"Use a link of at most {MAX_WEBSITE_URL_LENGTH} characters.")
    return url


UniversityName = SingleLine(200, min_length=3)
PlaceName = SingleLine(100)
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2}$"), AfterValidator(str.upper)]
WebsiteUrl = Annotated[SafeUrl, AfterValidator(_max_url_length)]


def _blank_to_none(value: object) -> object:
    """Forms send "" for untouched optional fields: treat blank as not provided."""
    return None if isinstance(value, str) and not value.strip() else value


OptionalPlace = Annotated[PlaceName | None, BeforeValidator(_blank_to_none)]
OptionalWebsite = Annotated[WebsiteUrl | None, BeforeValidator(_blank_to_none)]


class UniversityCard(APIModel):
    """Directory entry. ``data_source = demo_seed`` marks demo data the UI must label."""

    id: uuid.UUID
    slug: str
    name: str
    short_name: str | None = None
    city: str | None = None
    state: str | None = None
    country: str
    data_source: DataSource
    # Members a prospective student could contact (verified, public enrolled/alumni, non-demo,
    # discoverable, accepting requests); same predicate as the students endpoint.
    verified_contributor_count: int = 0
    # Facts for the directory card, all from the university's own record and its visible
    # catalog and Q&A rows (nothing estimated): the same numbers as the detail page.
    overview: str | None = None
    website_url: str | None = None
    logo_url: str | None = None
    major_count: int = 0
    course_count: int = 0
    question_count: int = 0
    is_saved: bool = False


class UniversityCounts(APIModel):
    verified_contributors: int
    questions: int
    courses: int


class UniversityDetail(APIModel):
    id: uuid.UUID
    slug: str
    name: str
    short_name: str | None = None
    city: str | None = None
    state: str | None = None
    country: str
    website_url: str | None = None
    overview: str | None = None
    logo_url: str | None = None
    data_source: DataSource
    source_url: str | None = None
    # False only for a pending suggestion, which only its suggester can see.
    is_active: bool
    # Domains accepted for institutional verification (e.g. "utdallas.edu").
    accepted_email_domains: list[str]
    majors: list[MajorRef]
    counts: UniversityCounts
    is_saved: bool = False
    # The viewer's own affiliation with this university (owner view), if any.
    my_membership: MembershipOut | None = None


class UniversitySuggestionCreate(APIModel):
    """Suggest a missing university. It stays hidden until an admin reviews it, but the
    suggester can add their own affiliation with it right away."""

    name: UniversityName
    city: OptionalPlace = None
    state: OptionalPlace = None
    country: CountryCode
    website_url: OptionalWebsite = None
