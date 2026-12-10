"""University directory shapes: cards, detail and user suggestions."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, StringConstraints

from app.core.enums import (
    DataSource,
    InstitutionControl,
    InstitutionGroupKind,
    InstitutionLevel,
    OperatingStatus,
)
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
    # D5: official attributes (IPEDS), null for records that don't come from it.
    institution_level: InstitutionLevel | None = None
    control: InstitutionControl | None = None
    operating_status: OperatingStatus = OperatingStatus.OPEN


class UniversityCounts(APIModel):
    verified_contributors: int
    questions: int
    courses: int


class InstitutionGroupRef(APIModel):
    """The multi-institution system or organization an institution reports with (IPEDS). The
    group is not the institution: its name says nothing about this campus."""

    name: str
    kind: InstitutionGroupKind


class InstitutionSource(APIModel):
    """Where an official record comes from, and when a person last checked it against an
    independent official source (College Navigator)."""

    provider: str
    release: str | None = None
    unitid: int
    imported_at: datetime | None = None
    validated_at: datetime | None = None
    profile_url: str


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
    # D5: official attributes. ``designations`` lists only designations the source confirms
    # ("hbcu", "tribal"); ``source`` is set for official (IPEDS) records only.
    institution_level: InstitutionLevel | None = None
    control: InstitutionControl | None = None
    operating_status: OperatingStatus = OperatingStatus.OPEN
    closed_on: date | None = None
    aliases: list[str] = []
    designations: list[str] = []
    group: InstitutionGroupRef | None = None
    source: InstitutionSource | None = None


class UniversitySuggestionCreate(APIModel):
    """Suggest a missing university. It stays hidden until an admin reviews it, but the
    suggester can add their own affiliation with it right away."""

    name: UniversityName
    city: OptionalPlace = None
    state: OptionalPlace = None
    country: CountryCode
    website_url: OptionalWebsite = None


class ProgramOut(APIModel):
    """One program the institution reported to IPEDS Completions for the award year."""

    cip_code: str
    title: str
    award_level: int
    award: str
    undergraduate: bool
    completions: int  # awards to first majors in the award year (0: reported, none awarded)


class UniversityProgramsOut(APIModel):
    """Official programs, with their source. A program here had awards reported for
    ``award_year``; that isn't a statement that it admits students now."""

    source_release: str | None
    award_year: str | None
    source: str = "IPEDS Completions, National Center for Education Statistics"
    total: int
    items: list[ProgramOut]
