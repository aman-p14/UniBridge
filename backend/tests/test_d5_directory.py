"""D5: the real institution directory. Official attributes in search and detail, the state
filter's two spellings, the stratified validation sample and the College Navigator comparison.

Directory rows are arranged as the schema owner (the public role can't write them). The HTML used
for the College Navigator parser is a minimal, fictional page in the profile's real structure.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DataSource,
    InstitutionControl,
    InstitutionGroupKind,
    InstitutionLevel,
    OfficialIndicator,
    OperatingStatus,
)
from app.models.directory import InstitutionGroup
from app.models.university import University
from app.scripts.ipeds_sample_check import _legacy
from app.services import ipeds
from app.services.ipeds_sample_check import (
    COLUMNS,
    SCORECARD,
    compare,
    navigator_sector,
    parse_profile,
    scorecard_profiles,
)
from tests.factories import arranged_by_owner, create_university

API = "/api/v1"
FIXTURE = Path(__file__).parent / "fixtures" / "ipeds" / "hd2023.csv"


async def official(
    db: AsyncSession,
    *,
    level: InstitutionLevel,
    control: InstitutionControl,
    state: str = "TX",
    **fields: Any,
) -> University:
    university = await create_university(db, state=state, data_source=DataSource.OFFICIAL)
    async with arranged_by_owner(db):
        university.institution_level = level
        university.control = control
        university.ipeds_unitid = fields.pop("unitid", None)
        for key, value in fields.items():
            setattr(university, key, value)
    return university


async def names(client: httpx.AsyncClient, **params: str) -> set[str]:
    response = await client.get(f"{API}/universities", params={"limit": 100, **params})
    assert response.status_code == 200, response.text
    return {item["name"] for item in response.json()["items"]}


# --- Search -----------------------------------------------------------------------------------


async def test_level_and_control_filter_official_institutions(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    community = await official(
        db, level=InstitutionLevel.TWO_YEAR, control=InstitutionControl.PUBLIC
    )
    private = await official(
        db, level=InstitutionLevel.FOUR_YEAR, control=InstitutionControl.PRIVATE_NONPROFIT
    )
    demo = await create_university(db)  # no official attributes

    two_year_public = await names(client, level="two_year", control="public")
    assert community.name in two_year_public
    assert private.name not in two_year_public and demo.name not in two_year_public
    assert private.name in await names(client, control="private_nonprofit")
    assert demo.name in await names(client)  # no filter: everything active
    bad = await client.get(f"{API}/universities", params={"level": "graduate"})
    assert bad.status_code == 422


async def test_the_state_filter_takes_a_code_or_a_name(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    coded = await official(
        db, level=InstitutionLevel.FOUR_YEAR, control=InstitutionControl.PUBLIC, state="AZ"
    )
    spelled = await create_university(db, state="Arizona")
    for value in ("AZ", "az", "Arizona", " arizona "):
        found = await names(client, state=value)
        assert {coded.name, spelled.name} <= found, value
    assert coded.name not in await names(client, state="Texas")


async def test_an_exact_official_alias_ranks_first(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    """IPEDS aliases come with mixed separators ("MIT, M.I.T.", "FCC | Fictional CC",
    "Kauai CC / KCC"). Typing one exactly finds that institution first, ahead of names that
    merely contain the letters ("Mitchell ...")."""
    for n in range(14):
        await create_university(db, name=f"Mitchell Fictional College {n}")
    exact = await official(
        db,
        level=InstitutionLevel.FOUR_YEAR,
        control=InstitutionControl.PRIVATE_NONPROFIT,
        name="Fictional Institute of Technology",
        aliases="MIT, M.I.T.",
    )
    slashed = await official(
        db,
        level=InstitutionLevel.TWO_YEAR,
        control=InstitutionControl.PUBLIC,
        name="Kauai Fictional Community College",
        aliases="Kauai CC / KFCC",
    )
    for q, expected in (("MIT", exact), ("mit", exact), (" M.I.T. ", exact), ("kfcc", slashed)):
        response = await client.get(f"{API}/universities", params={"q": q, "limit": 12})
        assert response.status_code == 200, response.text
        assert response.json()["items"][0]["id"] == str(expected.id), q
    # An exact name still beats another institution's identical alias.
    named = await official(
        db,
        level=InstitutionLevel.FOUR_YEAR,
        control=InstitutionControl.PRIVATE_FOR_PROFIT,
        name="Fictional College of Nursing",
    )
    await official(
        db,
        level=InstitutionLevel.FOUR_YEAR,
        control=InstitutionControl.PRIVATE_FOR_PROFIT,
        name="Fictional Health Institutes-Sarasota",
        aliases="Fictional College of Nursing",
    )
    response = await client.get(f"{API}/universities", params={"q": "Fictional College of Nursing"})
    assert response.json()["items"][0]["id"] == str(named.id)
    # Matching is unchanged: a partial alias isn't an exact match and ranks by similarity.
    response = await client.get(f"{API}/universities", params={"q": "Mitchell", "limit": 100})
    assert str(exact.id) not in {i["id"] for i in response.json()["items"]}


async def test_cards_carry_the_official_attributes(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    university = await official(
        db,
        level=InstitutionLevel.TWO_YEAR,
        control=InstitutionControl.PUBLIC,
        operating_status=OperatingStatus.CLOSED,
        closed_on=date(2025, 6, 30),
    )
    response = await client.get(f"{API}/universities", params={"q": university.name})
    card = next(i for i in response.json()["items"] if i["id"] == str(university.id))
    assert card["institution_level"] == "two_year" and card["control"] == "public"
    assert card["operating_status"] == "closed"


# --- Detail -----------------------------------------------------------------------------------


async def test_an_official_detail_names_its_source_system_and_designations(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    group = InstitutionGroup(
        name="Fictional Community College District", kind=InstitutionGroupKind.ORGANIZATION
    )
    async with arranged_by_owner(db):
        db.add(group)
    await db.flush()
    validated = datetime(2026, 12, 1, tzinfo=UTC)
    university = await official(
        db,
        level=InstitutionLevel.TWO_YEAR,
        control=InstitutionControl.PUBLIC,
        unitid=999901,
        group_id=group.id,
        aliases="FCC | Fictional CC",
        hbcu_indicator=OfficialIndicator.NO,
        tribal_indicator=OfficialIndicator.YES,
        designations_source_year=2024,
        source_release="HD2024",
        source_validated_at=validated,
    )
    body = (await client.get(f"{API}/universities/{university.slug}")).json()
    assert body["institution_level"] == "two_year" and body["control"] == "public"
    assert body["operating_status"] == "open" and body["closed_on"] is None
    assert body["aliases"] == ["FCC", "Fictional CC"]
    assert body["designations"] == ["tribal"]  # only what the source confirms
    assert body["group"] == {"name": group.name, "kind": "organization"}
    source = body["source"]
    assert source["provider"] == "IPEDS (NCES)" and source["release"] == "HD2024"
    assert source["unitid"] == 999901
    assert source["profile_url"] == "https://nces.ed.gov/collegenavigator/?id=999901"
    assert source["validated_at"].startswith("2026-12-01")


async def test_a_non_official_detail_claims_no_source(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    demo = await create_university(db)
    body = (await client.get(f"{API}/universities/{demo.slug}")).json()
    assert body["source"] is None and body["group"] is None
    assert body["designations"] == [] and body["aliases"] == []
    assert body["institution_level"] is None and body["control"] is None


# --- The validation sample ----------------------------------------------------------------------


def test_the_validation_sample_is_stratified_and_explains_each_pick() -> None:
    source = ipeds.read_release(FIXTURE, release="HD2023")
    records, _ = ipeds.parse_rows(source)
    in_scope = [r for r in records if ipeds.exclusion(r) is None]
    sample = ipeds._validation_sample(in_scope, source.sha256)
    assert sample == ipeds._validation_sample(in_scope, source.sha256)  # reproducible
    picked = {r.unitid for r, _ in sample}
    assert len(picked) == len(sample) == min(ipeds.SAMPLE_SIZE, len(in_scope))
    labels = {label for label, _ in ipeds.SAMPLE_STRATA}
    assert {why for _, why in sample} <= labels | {"random"}
    # Every community college in this small fixture is covered.
    assert all(r.unitid in picked for r in in_scope if r.sector == "4")
    report = ipeds._report(
        ipeds.Plan(source=source, records=records, invalid=[], in_scope=in_scope)
    )
    assert {"picked_as", "system", "aliases", "status"} <= set(report["validation_sample"][0])


# --- College Navigator comparison ---------------------------------------------------------------

PROFILE = """
<div><span style="position:relative"><span class="headerlg">Fictional Valley Community
College</span><br />100 College Drive, Mesa, Arizona 85201-0000</span>
<table class="layouttab"><tr><td scope="row" class="srb">General information:&nbsp;&nbsp;</td>
<td>(000) 000-0000</td></tr><tr><td scope="row" class="srb">Website:&nbsp;&nbsp;</td><td>
<a href="http://nces.ed.gov/transfer.asp?location=www.fvcc.example.edu/">www.fvcc.example.edu/</a>
</td></tr><tr><td scope="row" class="srb">Type:&nbsp;&nbsp;</td><td>2-year, Public</td></tr>
</table></div>
"""
SAMPLE = {
    "unitid": 999902,
    "name": "Fictional Valley Community College",
    "city": "Mesa",
    "state": "AZ",
    "website": "https://www.fvcc.example.edu/",
    "sector": "public 2-year",
    "picked_as": "community college (public 2-year)",
}


def test_a_profile_is_read_from_its_header() -> None:
    profile = parse_profile(PROFILE)
    assert profile is not None
    assert profile.name == "Fictional Valley Community College"
    assert (profile.city, profile.state) == ("Mesa", "Arizona")
    assert profile.website == "www.fvcc.example.edu/"
    assert profile.type == "2-year, Public"
    assert parse_profile("<html><body>No institution</body></html>") is None


def test_the_comparison_reports_each_field_and_never_decides() -> None:
    row = compare(SAMPLE, parse_profile(PROFILE), checked_at="2026-12-04T00:00:00+00:00")
    assert (row["name"], row["location"], row["website"], row["type"]) == ("match",) * 4
    assert row["result"] == "match" and row["reviewer_decision"] == ""
    assert row["picked_as"] == "community college (public 2-year)"
    assert row["source_url"] == "https://nces.ed.gov/collegenavigator/?id=999902"

    renamed = compare(
        {**SAMPLE, "name": "Fictional Valley College", "sector": "public 4-year"},
        parse_profile(PROFILE),
        checked_at="x",
    )
    assert renamed["name"] == "differs" and renamed["type"] == "differs"
    assert renamed["result"] == "discrepancy"
    gone = compare(SAMPLE, None, checked_at="x")
    assert gone["result"] == "unavailable"


def test_navigator_types_map_to_the_importer_sectors() -> None:
    assert navigator_sector("4-year, Private not-for-profit") == "private non-profit 4-year"
    assert navigator_sector("2-year, Private for-profit") == "private for-profit 2-year"
    assert navigator_sector("Less than 2-year, Public") == "public less-than-2-year"
    # College Navigator qualifies some 4-year institutions ("primarily associate's").
    assert navigator_sector("4-year, primarily associate's, Public") == "public 4-year"
    assert navigator_sector("4-year, Something else") is None
    assert navigator_sector(None) is None


# --- College Scorecard, the second reference ----------------------------------------------------

SCORECARD_PAYLOAD = {
    "results": [
        {
            "id": 999902,
            "school.name": "Fictional Valley Community College",
            "school.alias": "FVCC, Fictional Valley",
            "school.city": "Mesa",
            "school.state": "AZ",
            "school.school_url": "fvcc.example.edu/",
            "school.ownership": 1,
            "school.operating": 1,
            "school.institutional_characteristics.level": 2,
        }
    ]
}


def test_a_scorecard_record_is_compared_with_status_and_aliases() -> None:
    profile = scorecard_profiles(SCORECARD_PAYLOAD)[999902]
    assert profile.source == SCORECARD and profile.sector == "public 2-year"
    sample = {**SAMPLE, "status": "open", "aliases": "FVCC | Fictional Valley"}
    row = compare(sample, profile, checked_at="x", source=SCORECARD)
    assert row["reference"] == SCORECARD and row["result"] == "match"
    assert (row["location"], row["type"], row["status"], row["aliases"]) == ("match",) * 4
    assert row["source_url"].endswith("?id=999902") and "api_key" not in row["source_url"]

    closed = scorecard_profiles(
        {"results": [{**SCORECARD_PAYLOAD["results"][0], "school.operating": 0}]}
    )[999902]
    row = compare({**sample, "aliases": "FVCC"}, closed, checked_at="x", source=SCORECARD)
    assert row["status"] == "differs" and row["aliases"] == "differs"
    assert row["result"] == "discrepancy" and row["reviewer_decision"] == ""
    gone = compare(sample, None, checked_at="x", source=SCORECARD)
    assert gone["result"] == "unavailable" and gone["reference"] == SCORECARD


def test_college_navigator_rows_leave_unpublished_fields_unchecked() -> None:
    row = compare({**SAMPLE, "aliases": "FVCC"}, parse_profile(PROFILE), checked_at="x")
    assert row["status"] == "" and row["aliases"] == ""  # not published there: not checked
    assert row["result"] == "match"


def test_an_earlier_csv_is_resumed_in_the_current_columns() -> None:
    old = {"unitid": "1", "navigator_name": "Old", "name": "match", "result": "match"}
    row = _legacy(old)
    assert list(row) == list(COLUMNS)
    assert row["reference_name"] == "Old" and row["reference"].startswith("College Navigator")


def test_aliases_keep_commas_that_belong_to_a_name() -> None:
    from app.services.universities import _split_names

    assert _split_names("Fictional, The State College; FSC") == [
        "Fictional, The State College",
        "FSC",
    ]
    assert _split_names("FVC | Fictional Valley") == ["FVC", "Fictional Valley"]
    assert _split_names("FVC, FV College") == ["FVC", "FV College"]
    assert _split_names(None) == []
