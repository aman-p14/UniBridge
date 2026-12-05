"""D3: the IPEDS directory importer, using genuine HD2023 rows (tests/fixtures/ipeds).

Later releases (renames, closures, mergers) are simulated by copying the fixture to a temporary
``hd2024.csv`` with specific fields changed; the fixture itself is never modified.
"""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DataSource,
    DomainAssociationStatus,
    DomainEvidenceKind,
    EmailDomainSource,
    EmailDomainStatus,
    ImportRunStatus,
    InstitutionGroupKind,
    MembershipRelationship,
    OfficialIndicator,
    OperatingStatus,
    PublicationStatus,
    UserRole,
)
from app.core.exceptions import ConflictError, ForbiddenError
from app.models.directory import DirectoryImportChange, DirectoryImportRun, InstitutionGroup
from app.models.domains import EmailDomain, EmailDomainInstitution
from app.models.membership import UniversityMembership
from app.models.university import University
from app.models.user import User
from app.scripts import import_ipeds
from app.services import directory_review, domains, ipeds
from app.services.production_data import demo_data_findings
from tests.factories import arranged_by_owner, create_membership, create_university, create_user

FIXTURE = Path(__file__).parent / "fixtures" / "ipeds" / "hd2023.csv"
IN_SCOPE = {
    100654, 100663, 100706, 100830, 101116, 103501, 104151, 105154, 105297, 105428,
    129367, 133465, 153296, 240745, 241100, 243744, 483124,
}  # fmt: skip
NOW_NAME = "Alabama A & M University"


async def admin(db: AsyncSession) -> User:
    return await create_user(db, role=UserRole.ADMIN, email="directory.staff@unibridge.org")


def rows() -> list[dict[str, str]]:
    with FIXTURE.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write(path: Path, data: list[dict[str, str]], header: list[str] | None = None) -> Path:
    header = header or list(data[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)
    return path


def later_release(tmp_path: Path, changes: dict[int, dict[str, str]], year: int = 2024) -> Path:
    data = rows()
    for row in data:
        row.update(changes.get(int(row["UNITID"]), {}))
    return write(tmp_path / f"hd{year}.csv", data)


async def import_file(
    db: AsyncSession, staff: User, path: Path = FIXTURE, release: str = "HD2023"
) -> DirectoryImportRun:
    reviewed = await ipeds.dry_run(db, path, release=release, actor=staff)
    return await ipeds.apply(db, path, release=release, actor=staff, dry_run_id=reviewed.id)


async def by_unitid(db: AsyncSession, unitid: int) -> University:
    university = await db.scalar(
        select(University)
        .where(University.ipeds_unitid == unitid)
        .execution_options(populate_existing=True)
    )
    assert university is not None
    return university


async def review_sample(db: AsyncSession, staff: User, run: DirectoryImportRun) -> None:
    """A reviewer's decision for every sampled institution (fictional: all accepted)."""
    for entry in directory_review.sample(run):
        await directory_review.decide(
            db, run, staff, unitid=entry["unitid"], decision="accept", note=None
        )


async def publish_run(db: AsyncSession, staff: User, run: DirectoryImportRun) -> None:
    await review_sample(db, staff, run)
    await ipeds.validate(db, run, staff)
    await ipeds.publish(db, run, staff)


# --- Reading and validating the file ----------------------------------------------------------


def test_the_fixture_reads_as_the_final_hd2023_release() -> None:
    source = ipeds.read_release(FIXTURE, release="HD2023")
    assert (source.release, source.year, len(source.rows)) == ("HD2023 (final)", 2023, 29)
    assert source.encoding == "utf-8" and len(source.header) == 73


@pytest.mark.parametrize(
    ("release", "message"),
    [
        ("HD2024", "isn't the HD2024 directory file"),
        ("HD2023 (provisional)", "Only final"),
        ("2023", "must look like"),
        ("HD23", "must look like"),
    ],
)
def test_a_wrong_or_provisional_release_is_refused(release: str, message: str) -> None:
    with pytest.raises(ipeds.IpedsFileError, match=message):
        ipeds.read_release(FIXTURE, release=release)


def test_a_missing_column_is_refused(tmp_path: Path) -> None:
    data = rows()
    header = [h for h in data[0] if h != "HBCU"]
    path = write(tmp_path / "hd2023.csv", data, header)
    with pytest.raises(ipeds.IpedsFileError, match="Missing required columns: HBCU"):
        ipeds.read_release(path, release="HD2023")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"UNITID,UNITID\n1,2\n", "Duplicate columns"),
        (",".join(ipeds.REQUIRED_COLUMNS).encode() + b"\n", "no records"),
        (",".join(ipeds.REQUIRED_COLUMNS).encode() + b"\n" + b"1," * 30 + b"\n", "more values"),
        (b"UNITID\x00\n", "NUL"),
    ],
)
def test_malformed_files_are_refused(tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "hd2023.csv"
    path.write_bytes(content)
    with pytest.raises(ipeds.IpedsFileError, match=message):
        ipeds.read_release(path, release="HD2023")


def test_oversized_files_and_unexpected_archives_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "HD2023.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("hd2023.csv", FIXTURE.read_text(encoding="utf-8"))
        z.writestr("extra.exe", b"no")
    with pytest.raises(ipeds.IpedsFileError, match=r"should contain only hd2023\.csv"):
        ipeds.read_release(archive, release="HD2023")
    monkeypatch.setattr(ipeds, "MAX_FILE_BYTES", 1000)
    with pytest.raises(ipeds.IpedsFileError, match="larger than"):
        ipeds.read_release(FIXTURE, release="HD2023")


def test_the_official_archive_is_read_directly(tmp_path: Path) -> None:
    archive = tmp_path / "HD2023.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("hd2023.csv", FIXTURE.read_bytes())
    assert len(ipeds.read_release(archive, release="HD2023").rows) == 29


def test_windows_1252_text_is_decoded(tmp_path: Path) -> None:
    text = FIXTURE.read_text(encoding="utf-8").replace("Dine College", "Diné College")
    path = tmp_path / "hd2023.csv"
    path.write_bytes(text.encode("cp1252"))
    source = ipeds.read_release(path, release="HD2023")
    assert source.encoding == "cp1252"
    assert any(r["INSTNM"] == "Diné College" for r in source.rows)


def test_invalid_rows_are_reported_never_guessed(tmp_path: Path) -> None:
    data = rows()
    data[1]["UNITID"] = data[0]["UNITID"]  # duplicate
    data[2]["SECTOR"] = "12"  # not a dictionary code
    data[3]["UNITID"] = "12AB"
    data[4]["STABBR"] = "ZZ"
    data[5]["CLOSEDAT"] = "31/31/2023"
    path = write(tmp_path / "hd2023.csv", data)
    records, invalid = ipeds.parse_rows(ipeds.read_release(path, release="HD2023"))
    reasons = " | ".join(e for row in invalid for e in row["errors"])
    assert len(invalid) == 5 and len(records) == 24
    for expected in ("repeats line", "SECTOR '12'", "UNITID '12AB'", "STABBR 'ZZ'", "CLOSEDAT"):
        assert expected in reasons


@pytest.mark.parametrize(
    ("raw", "url", "issue"),
    [
        ("www.aamu.edu/", "https://www.aamu.edu", None),
        ("https://www.uab.edu/", "https://www.uab.edu", None),
        (
            "www.southuniversity.edu/tampa#location=Tampa, FL",
            "https://www.southuniversity.edu/tampa",
            None,
        ),
        ("charlesstuartschool.com./", "https://charlesstuartschool.com", None),
        ("www.a.edu/ OR school of radiology", None, "more than one address"),
        ("https://a.edu and https://b.edu", None, "more than one address"),
        ("javascript:alert(1)", None, "not a web address"),
        ("user:pass@evil.edu", None, "not a web address"),
        ("evil.edu:8080/x", None, ""),  # refused (read as a scheme or a port: either way, no link)
        ("127.0.0.1", None, "not a valid public host"),
        ("localhost", None, "not a valid public host"),
        ("-2", None, None),
    ],
)
def test_websites_are_sanitized(raw: str, url: str | None, issue: str | None) -> None:
    got_url, got_issue = ipeds.sanitize_website(raw)
    assert got_url == url
    assert (got_issue is None) if issue is None else bool(got_issue) and issue in got_issue


# --- Scope (D3-1) ----------------------------------------------------------------------------


async def test_the_dry_run_reports_scope_and_writes_nothing_else(db: AsyncSession) -> None:
    staff = await admin(db)
    run = await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=staff)
    report = run.counts
    assert run.status is ImportRunStatus.DRY_RUN
    assert report["scope"]["in_scope"] == len(IN_SCOPE)
    excluded = report["scope"]["excluded_by_reason"]
    assert sum(v for k, v in excluded.items() if k.startswith("freely associated")) == 4
    assert {r["state"] for r in report["scope"]["excluded_freely_associated"]} == {"FM", "MH", "PW"}
    for reason in (
        "not degree-granting",
        "administrative unit, not an institution",
        "child campus reported with its main campus",
        "closed, combined or inactive",
    ):
        assert excluded.get(reason), reason
    breakdown = report["in_scope_breakdown"]
    assert breakdown["community_colleges_public_2_year"] == 4  # Guam CC is public 4-year in IPEDS
    assert (breakdown["hbcu"], breakdown["tribal_colleges"]) == (1, 1)
    assert breakdown["territories"] == {"GU": 1, "PR": 1}
    assert report["email_domains"]["approved_by_import"] == 0
    assert await db.scalar(select(func.count()).select_from(University)) == 0
    assert await db.scalar(select(func.count()).select_from(EmailDomain)) == 0


# --- Apply ----------------------------------------------------------------------------------


async def test_apply_imports_drafts_with_provenance_and_no_trust(db: AsyncSession) -> None:
    staff = await admin(db)
    run = await import_file(db, staff)
    universities = (await db.scalars(select(University))).all()
    assert {u.ipeds_unitid for u in universities} == IN_SCOPE
    assert all(
        u.publication_status is PublicationStatus.DRAFT
        and not u.is_active
        and u.data_source is DataSource.OFFICIAL
        and u.source_release == "HD2023 (final)"
        and u.import_run_id == run.id
        for u in universities
    )
    aamu = await by_unitid(db, 100654)
    assert aamu.slug == "alabama-a-and-m-university-100654"
    assert aamu.overview == "Public 4-year institution in Normal, Alabama."
    assert (aamu.hbcu_indicator, aamu.tribal_indicator, aamu.designations_source_year) == (
        OfficialIndicator.YES,
        OfficialIndicator.NO,
        2023,
    )
    assert (await by_unitid(db, 105297)).tribal_indicator is OfficialIndicator.YES
    assert (
        await by_unitid(db, 100830)
    ).aliases == "AUM||Auburn University at Montgomery|Auburn Montgomery"

    # Domains: discovered candidates only, one per host, proposed links; nothing approved.
    statuses = set(await db.scalars(select(EmailDomain.status)))
    assert statuses == {EmailDomainStatus.DISCOVERED}
    assert set(await db.scalars(select(EmailDomain.source))) == {EmailDomainSource.IPEDS_WEBSITE}
    links = set(await db.scalars(select(EmailDomainInstitution.status)))
    assert links == {DomainAssociationStatus.PROPOSED}
    asu = await db.scalar(select(EmailDomain).where(EmailDomain.domain == "asu.edu"))
    assert asu is not None
    assert (
        await db.scalar(select(func.count()).where(EmailDomainInstitution.domain_id == asu.id)) == 2
    )  # shared host: one candidate, two proposed links
    for unitid in IN_SCOPE:
        assert await domains.accepted_domain_names(db, (await by_unitid(db, unitid)).id) == []
    assert await demo_data_findings(db) == []


async def test_groups_come_only_from_explicit_ipeds_identifiers(db: AsyncSession) -> None:
    staff = await admin(db)
    await import_file(db, staff)
    groups = {g.ipeds_system_code: g for g in (await db.scalars(select(InstitutionGroup))).all()}
    assert all(g.kind is InstitutionGroupKind.ORGANIZATION for g in groups.values())
    maricopa = groups["104020"]
    assert maricopa.suggested_kind is InstitutionGroupKind.DISTRICT  # only a suggestion
    assert groups["101050"].suggested_kind is None  # a university system isn't a district
    members = set(
        await db.scalars(select(University.ipeds_unitid).where(University.group_id == maricopa.id))
    )
    assert members == {105154, 105428}
    assert await db.scalar(select(func.count()).where(University.name == maricopa.name)) == 0


async def test_existing_records_are_never_matched_by_name(db: AsyncSession) -> None:
    staff = await admin(db)
    demo = await create_university(
        db, name="Stanford University", slug="stanford", state="CA", domains=()
    )
    run = await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=staff)
    issues = [c["issue"] for c in run.counts["conflicts"]["items"]]
    assert any("possible duplicate" in issue for issue in issues)
    await ipeds.apply(db, FIXTURE, release="HD2023", actor=staff, dry_run_id=run.id)
    await db.refresh(demo)
    assert demo.slug == "stanford" and demo.ipeds_unitid is None
    assert (await by_unitid(db, 243744)).slug == "stanford-university-243744"


# --- Idempotency ------------------------------------------------------------------------------


async def test_the_same_file_twice_changes_nothing(db: AsyncSession) -> None:
    staff = await admin(db)
    run = await import_file(db, staff)
    changes = await db.scalar(select(func.count()).where(DirectoryImportChange.run_id == run.id))
    again = await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=staff)
    assert again.counts["changes"]["insert"] == 0 and again.counts["changes"]["update"] == 0
    assert again.counts["changes"]["unchanged"] == len(IN_SCOPE)
    with pytest.raises(ConflictError, match="already applied"):
        await ipeds.apply(db, FIXTURE, release="HD2023", actor=staff, dry_run_id=again.id)
    assert await db.scalar(select(func.count()).select_from(University)) == len(IN_SCOPE)
    assert await db.scalar(select(func.count()).select_from(DirectoryImportChange)) == changes


async def test_apply_needs_a_current_dry_run_of_the_same_file(
    db: AsyncSession, tmp_path: Path
) -> None:
    staff = await admin(db)
    reviewed = await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=staff)
    other = later_release(tmp_path, {100654: {"INSTNM": "Renamed"}})
    with pytest.raises(ConflictError, match="isn't the one the dry run reviewed"):
        await ipeds.apply(db, other, release="HD2024", actor=staff, dry_run_id=reviewed.id)
    await create_university(db, name="Something new", domains=())  # the database changed since
    await db.execute(select(1))
    await import_file(db, staff, later_release(tmp_path, {}, year=2022), "HD2022")
    with pytest.raises(ConflictError, match="changed since the dry run"):
        await ipeds.apply(db, FIXTURE, release="HD2023", actor=staff, dry_run_id=reviewed.id)


async def test_only_administrators_import(db: AsyncSession) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    with pytest.raises(ForbiddenError):
        await ipeds.dry_run(db, FIXTURE, release="HD2023", actor=moderator)


# --- Later releases: renames, closures, mergers ------------------------------------------------


async def test_renames_closures_and_mergers_delete_nothing_and_move_no_one(
    db: AsyncSession, tmp_path: Path
) -> None:
    staff = await admin(db)
    first = await import_file(db, staff)
    await publish_run(db, staff, first)
    member = await create_user(db)
    await create_membership(
        db, member, await by_unitid(db, 243744), relationship=MembershipRelationship.ALUMNI
    )
    mesa_member = await create_user(db)
    await create_membership(db, mesa_member, await by_unitid(db, 105154))

    path = later_release(
        tmp_path,
        {
            100654: {"INSTNM": "Alabama A&M University"},  # renamed
            243744: {"CYACTIVE": "3", "ACT": "D", "CLOSEDAT": "06/30/2024"},  # closed
            105154: {"CYACTIVE": "3", "ACT": "C", "NEWID": "105428"},  # merged into Phoenix College
        },
    )
    second = await import_file(db, staff, path, "HD2024")
    changes = second.counts["changes"]
    # Every row updates (the designations' source year is now 2024); three changed materially.
    assert (changes["update"], len(changes["renamed"]), changes["closed"], changes["merged"]) == (
        len(IN_SCOPE),
        1,
        [243744],
        [105154],
    )

    aamu = await by_unitid(db, 100654)
    assert (
        aamu.name == "Alabama A&M University" and aamu.slug == "alabama-a-and-m-university-100654"
    )
    assert aamu.former_names == NOW_NAME and aamu.is_active  # URL kept, old name searchable
    found = await db.scalar(
        select(func.count()).where(
            University.id == aamu.id,
            University.search_vector.bool_op("@@")(func.websearch_to_tsquery("english", "A & M")),
        )
    )
    assert found == 1

    stanford = await by_unitid(db, 243744)
    assert (
        stanford.operating_status is OperatingStatus.CLOSED
        and str(stanford.closed_on) == "2024-06-30"
    )
    assert not stanford.is_active and stanford.publication_status is PublicationStatus.WITHDRAWN
    mesa, phoenix = await by_unitid(db, 105154), await by_unitid(db, 105428)
    assert mesa.operating_status is OperatingStatus.MERGED and mesa.merged_into_id == phoenix.id
    # Affiliations stay exactly where they were.
    homes = dict(
        (
            await db.execute(
                select(UniversityMembership.user_id, UniversityMembership.university_id)
            )
        ).all()
    )
    assert homes[member.id] == stanford.id and homes[mesa_member.id] == mesa.id
    assert await db.scalar(select(func.count()).select_from(University)) == len(IN_SCOPE)


# --- Rollback ---------------------------------------------------------------------------------


async def test_rollback_restores_exactly_and_keeps_independent_data(
    db: AsyncSession, tmp_path: Path
) -> None:
    staff = await admin(db)
    first = await import_file(db, staff)
    await publish_run(db, staff, first)
    stanford = await by_unitid(db, 243744)
    member = await create_user(db)
    await create_membership(db, member, stanford)
    # Staff approve the import's candidate for Stanford independently.
    domain = await domains.live_domain(db, "stanford.edu")
    assert domain is not None
    await domains.start_review(db, domain, staff)
    await domains.add_evidence(
        db,
        domain,
        staff,
        kind=DomainEvidenceKind.STUDENT_IT_DOCUMENTATION,
        reference="https://it.example/stanford",
        captured_at=first.started_at,
        university_id=stanford.id,
    )
    await domains.approve_domain(db, domain, staff)
    await domains.approve_association(db, domain, stanford.id, staff)

    second = await import_file(
        db, staff, later_release(tmp_path, {100654: {"INSTNM": "Renamed"}}), "HD2024"
    )
    with pytest.raises(ConflictError, match="later import"):
        await ipeds.rollback(db, first, staff)
    await ipeds.rollback(db, second, staff)
    aamu = await by_unitid(db, 100654)
    assert aamu.name == NOW_NAME and aamu.former_names is None and aamu.is_active

    counts = await ipeds.rollback(db, first, staff)
    assert counts["institutions_withdrawn"] == len(IN_SCOPE)
    assert counts["domains_kept_independent"] == 1 and counts["associations_kept_reviewed"] == 1
    assert await db.scalar(select(func.count()).select_from(University)) == len(
        IN_SCOPE
    )  # nothing deleted
    await db.refresh(domain)
    assert domain.status is EmailDomainStatus.APPROVED
    assert await domains.accepted_domain(db, stanford.id, "stanford.edu") is not None
    assert (
        await db.scalar(select(func.count()).where(UniversityMembership.user_id == member.id)) == 1
    )
    dismissed = await db.scalar(
        select(func.count()).where(
            EmailDomain.status == EmailDomainStatus.REJECTED,
            EmailDomain.source == EmailDomainSource.IPEDS_WEBSITE,
        )
    )
    assert dismissed == counts["domains_dismissed"] > 0
    assert await db.scalar(select(func.count()).select_from(InstitutionGroup)) == 0


async def test_rollback_refuses_when_something_changed_since(
    db: AsyncSession, tmp_path: Path
) -> None:
    staff = await admin(db)
    await import_file(db, staff)
    second = await import_file(
        db, staff, later_release(tmp_path, {100654: {"INSTNM": "Renamed"}}), "HD2024"
    )
    aamu = await by_unitid(db, 100654)
    async with arranged_by_owner(db):  # a staff correction after the import
        aamu.city = "Huntsville"
    with pytest.raises(ConflictError, match="changed after this import"):
        await ipeds.rollback(db, second, staff)
    assert (await by_unitid(db, 100654)).name == "Renamed"


async def test_reimport_after_rollback_reuses_the_same_records(db: AsyncSession) -> None:
    staff = await admin(db)
    first = await import_file(db, staff)
    await ipeds.rollback(db, first, staff)
    await import_file(db, staff)
    assert await db.scalar(select(func.count()).select_from(University)) == len(IN_SCOPE)
    assert await db.scalar(select(func.count(func.distinct(University.ipeds_unitid)))) == len(
        IN_SCOPE
    )
    statuses = set(await db.scalars(select(University.publication_status)))
    assert statuses == {PublicationStatus.DRAFT}


# --- Validation and publication --------------------------------------------------------------


async def test_publication_is_a_separate_step_after_validation(db: AsyncSession) -> None:
    staff = await admin(db)
    run = await import_file(db, staff)
    with pytest.raises(ConflictError, match="no reviewer decision"):
        await ipeds.publish(db, run, staff)
    with pytest.raises(ConflictError, match="no reviewer decision"):
        await ipeds.validate(db, run, staff)  # a review is required, not asserted
    await review_sample(db, staff, run)
    with pytest.raises(ConflictError, match="validate the run first"):
        await ipeds.publish(db, run, staff)
    assert await ipeds.validate(db, run, staff) == len(IN_SCOPE)
    assert await ipeds.publish(db, run, staff) == len(IN_SCOPE)
    assert set(await db.scalars(select(University.is_active))) == {True}


# --- CLI guard ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["unibridge_e2e", "unibridge_visual_review", "unibridge_test"])
def test_the_cli_refuses_demo_and_test_databases(name: str) -> None:
    with pytest.raises(import_ipeds.RefusedError, match="demo or test"):
        import_ipeds.target_guard(
            f"postgresql+asyncpg://u:secret@localhost/{name}", allow_development=True
        )


def test_the_cli_needs_approval_for_the_development_database() -> None:
    url = "postgresql+asyncpg://u:secret@localhost/unibridge"
    with pytest.raises(import_ipeds.RefusedError, match="allow-development-database"):
        import_ipeds.target_guard(url, allow_development=False)
    shown = import_ipeds.target_guard(url, allow_development=True)
    assert "secret" not in shown
    assert "secret" not in import_ipeds.target_guard(
        "postgresql+asyncpg://u:secret@db.example.org/unibridge_staging", allow_development=False
    )
