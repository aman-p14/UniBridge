"""Official academic programs (IPEDS Completions): reading, import, review, publication, reads.

Driven over HTTP with real staff sessions and passkey step-ups, against genuine C2023_A rows for
the institutions in tests/fixtures/ipeds/hd2023.csv (tests/fixtures/ipeds/c2023_a.csv) plus two
institutions the directory doesn't hold. Accounts are fictional.
"""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import DataSource, PublicationStatus
from app.models.directory import DirectoryImportRun
from app.models.university import Major, UniversityMajor, UniversityProgram
from app.services import ipeds_programs, program_majors
from app.services.ipeds_programs import ProgramFileError, read_release
from tests.conftest import ClientFactory
from tests.factories import arranged_by_owner
from tests.staff import finish_jobs, step_up
from tests.test_d5_admin_directory import (
    _as,
    by_unitid,
    fresh_request,
    imported,
    preview,
    publish,
    review_all,
    staff_world,
    validate,
)

API = "/api/v1"
FIXTURE = Path(__file__).parent / "fixtures" / "ipeds" / "c2023_a.csv"
RELEASE = "C2023_A (final)"
BASE = f"{API}/admin/directory/program-imports"
OCTET = {"content-type": "application/octet-stream"}
MESA = 105154  # Mesa Community College (fixture): associate's and certificates
UNMATCHED = {100690, 100724}  # in the Completions fixture, not in the directory fixture


def _rows() -> tuple[list[str], list[list[str]]]:
    reader = csv.reader(io.StringIO(FIXTURE.read_text(encoding="utf-8")))
    header = next(reader)
    return header, list(reader)


def _csv(header: list[str], rows: list[list[str]]) -> bytes:
    out = io.StringIO()
    csv.writer(out, lineterminator="\r\n").writerows([header, *rows])
    return out.getvalue().encode()


def _fixture_counts(directory: set[int]) -> tuple[int, int, set[int]]:
    """(program rows, institutions) for the directory's institutions, straight from the file, and
    the file's other UNITIDs."""
    _, rows = _rows()
    keys = {(int(r[0]), r[1], r[3]) for r in rows if len(r[1]) == 7}
    matched = {k for k in keys if k[0] in directory}
    return len(matched), len({k[0] for k in matched}), {k[0] for k in keys} - directory


async def _directory_unitids(db: AsyncSession) -> set[int]:
    from app.models.university import University

    return set(
        await db.scalars(
            select(University.ipeds_unitid).where(University.ipeds_unitid.is_not(None))
        )
    )


# --- Reading ----------------------------------------------------------------------------------


def test_the_revised_file_wins_and_bad_rows_are_counted_not_imported(tmp_path: Path) -> None:
    header, rows = _rows()
    bad = [list(rows[0]) for _ in range(6)]
    bad[0][1] = "11.07"  # a 4-digit summary: skipped, not invalid
    bad[1][1] = "99.9999"  # not in CIP 2020
    bad[2][3] = "9"  # no such award level
    bad[3][0] = "12AB45"
    bad[4][5] = "-3"  # CTOTALT
    bad[5] = list(rows[0])  # an exact duplicate of a row
    archive = tmp_path / "C2023_A.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("c2023_a.csv", _csv(header, rows[:10]))
        z.writestr("c2023_a_RV.csv", _csv(header, rows + bad))
    source = read_release(archive, release="C2023_A")
    assert source.member == "c2023_a_RV.csv" and source.revised
    assert source.release == RELEASE
    assert source.invalid == {
        "CIP code isn't in CIP 2020": 1,
        "unknown award level": 1,
        "UNITID isn't a 6-digit number": 1,
        "award count isn't a whole number": 1,
        "duplicate row": 1,
    }
    assert source.summary_rows >= 1
    assert all(len(cip) == 7 for _, cip, _ in source.programs)


@pytest.mark.parametrize(
    ("name", "release", "message"),
    [
        ("c2023_a.csv", "C2023_A (provisional)", "Only final"),
        ("c2023_a.csv", "HD2023", "must look like"),
        ("c2022_a.csv", "C2023_A", "isn't the C2023_A"),
    ],
)
def test_the_release_and_file_name_must_agree(
    tmp_path: Path, name: str, release: str, message: str
) -> None:
    path = tmp_path / name
    path.write_bytes(FIXTURE.read_bytes())
    with pytest.raises(ProgramFileError, match=message):
        read_release(path, release=release)


def test_an_archive_with_anything_else_is_refused(tmp_path: Path) -> None:
    archive = tmp_path / "C2023_A.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("c2023_a.csv", FIXTURE.read_bytes())
        z.writestr("readme.txt", b"x")
    with pytest.raises(ProgramFileError, match="should contain"):
        read_release(archive, release="C2023_A")


def test_the_crosswalk_names_real_majors_and_real_cip_codes() -> None:
    from app.scripts.seed_data import ALL_MAJORS as MAJORS

    titles = ipeds_programs.cip_titles()
    for major, codes in program_majors.MAJOR_CIP.items():
        assert major in MAJORS, major
        for code in codes:
            assert any(c == code or c.startswith(code) for c in titles), (major, code)
    assert program_majors.majors_for("11.0701") == ["Computer Science"]
    assert program_majors.majors_for("14.1001") == ["Electrical Engineering"]
    assert program_majors.majors_for("51.3901") == []  # practical nursing isn't "Nursing"
    # Technician, support and neighbouring programs never count as the major (review 2026-12-11).
    for code in ("52.0302", "52.0803", "52.0809", "51.2205", "51.2211", "51.2213", "04.0200"):
        assert program_majors.majors_for(code) == [], code
    assert program_majors.majors_for("52.0301") == ["Accounting"]
    assert program_majors.majors_for("51.2201") == ["Public Health"]
    # Only associate's and bachelor's programs link a major.
    assert program_majors.links([("11.0701", 7), ("11.0701", 17)]) == set()
    assert program_majors.links([("11.0701", 5)]) == {"Computer Science"}


# --- Import, review, publication --------------------------------------------------------------


async def _dry(client: httpx.AsyncClient, content: bytes | None = None) -> httpx.Response:
    return await client.post(
        f"{BASE}/dry-run",
        params={"release": "C2023_A", "file_name": "c2023_a.csv"},
        content=FIXTURE.read_bytes() if content is None else content,
        headers=OCTET,
    )


async def _apply(client: httpx.AsyncClient, db: AsyncSession, run_id: str) -> dict:
    started = await client.post(
        f"{BASE}/{run_id}/apply",
        params={"confirm": RELEASE, "file_name": "c2023_a.csv"},
        content=FIXTURE.read_bytes(),
        headers=OCTET,
    )
    assert started.status_code == 202, started.text
    await finish_jobs(db)
    job = await client.get(f"{API}/admin/directory/jobs/{started.json()['id']}")
    return dict(job.json())


async def _directory(client: httpx.AsyncClient, db: AsyncSession) -> None:
    """The HD2023 fixture imported, reviewed, validated and published."""
    run_id = await imported(client, db)
    await review_all(client, run_id)
    assert (await validate(client, run_id)).status_code == 200
    token = (await preview(client, run_id))["preview_token"]
    assert (await publish(client, run_id, token)).status_code == 200


async def _programs(db: AsyncSession, status: PublicationStatus) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(UniversityProgram)
            .where(UniversityProgram.publication_status == status)
        )
        or 0
    )


async def test_programs_are_imported_as_drafts_reviewed_and_published(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, member = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    await _directory(client, db)
    expected_rows, expected_institutions, others = _fixture_counts(await _directory_unitids(db))
    assert others >= UNMATCHED

    reviewed = await _dry(client)
    assert reviewed.status_code == 201, reviewed.text
    report = reviewed.json()["report"]
    assert report["programs"]["total"] == expected_rows
    assert report["institutions"]["matched"] == expected_institutions
    assert report["institutions"]["unmatched"] == len(others)
    assert set(report["institutions"]["unmatched_examples"]) == others
    assert report["invalid"]["count"] == 0
    assert report["changes"] == {
        "new": expected_rows,
        "changed": 0,
        "unchanged": 0,
        "already_published_from_other_releases": 0,
        "would_be_withdrawn_from_older_releases": 0,
    }
    assert report["file"]["award_year"] == "2022-23"
    sample = report["validation_sample"]
    assert len(sample) == expected_institutions  # a small release: every institution

    job = await _apply(client, db, reviewed.json()["id"])
    assert job["status"] == "succeeded", job
    run_id = str(job["result_run_id"])
    assert await _programs(db, PublicationStatus.DRAFT) == expected_rows
    assert await _programs(db, PublicationStatus.PUBLISHED) == 0

    mesa = await by_unitid(db, MESA)
    viewer = await make_client(member)
    shown = await viewer.get(f"{API}/universities/{mesa.id}/programs")
    assert shown.status_code == 200 and shown.json()["total"] == 0  # drafts aren't shown

    # Idempotent: the same file again reports everything unchanged; applying it again is refused.
    again = (await _dry(client)).json()["report"]["changes"]
    assert again["new"] == 0 and again["changed"] == 0 and again["unchanged"] == expected_rows
    second = await _apply(client, db, (await _dry(client)).json()["id"])
    assert second["status"] == "failed" and second["error_code"] == "import_already_applied"
    assert await _programs(db, PublicationStatus.DRAFT) == expected_rows

    # Publication waits for the review.
    early = (await client.get(f"{BASE}/{run_id}/publication-preview")).json()
    assert early["review_complete"] is False
    refused = await client.post(
        f"{BASE}/{run_id}/publish",
        json={"confirm": RELEASE, "preview_token": early["preview_token"]},
    )
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "review_incomplete"

    held_unitid = next(e["unitid"] for e in sample if e["unitid"] != MESA)
    for entry in sample:
        hold = entry["unitid"] == held_unitid
        decided = await client.put(
            f"{BASE}/{run_id}/review/{entry['unitid']}",
            json={
                "decision": "hold" if hold else "accept",
                "note": "Catalog check pending" if hold else "Matches the catalog",
            },
        )
        assert decided.status_code == 200, decided.text
    review = (await client.get(f"{BASE}/{run_id}/review")).json()
    assert review["complete"] and review["held"] == 1

    ready = (await client.get(f"{BASE}/{run_id}/publication-preview")).json()
    held_rows = int(
        await db.scalar(
            select(func.count())
            .select_from(UniversityProgram)
            .where(UniversityProgram.university_id == (await by_unitid(db, held_unitid)).id)
        )
        or 0
    )
    assert ready["would_publish"] == expected_rows - held_rows and ready["held_institutions"] == 1
    done = await client.post(
        f"{BASE}/{run_id}/publish",
        json={"confirm": RELEASE, "preview_token": ready["preview_token"]},
    )
    assert done.status_code == 200, done.text
    assert done.json()["counts"]["published"] == expected_rows - held_rows

    listed = (await viewer.get(f"{API}/universities/{mesa.id}/programs")).json()
    assert listed["total"] > 0 and listed["source_release"] == RELEASE
    assert listed["award_year"] == "2022-23"
    assert {p["award_level"] for p in listed["items"]} <= {2, 3, 4, 20, 21}  # a 2-year college
    held = await by_unitid(db, held_unitid)
    assert (await viewer.get(f"{API}/universities/{held.id}/programs")).json()["total"] == 0

    # Rolling back a published import is refused; withdrawing hides it.
    rollback = await client.post(f"{BASE}/{run_id}/rollback", json={"confirm": RELEASE})
    await finish_jobs(db)
    job_out = (await client.get(f"{API}/admin/directory/jobs/{rollback.json()['id']}")).json()
    assert job_out["status"] == "failed" and job_out["error_code"] == "import_published"


async def test_published_programs_drive_the_major_filter_and_withdrawal_removes_it(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, member = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    async with arranged_by_owner(db):  # the neutral list `seed --taxonomy-only` loads
        from app.scripts.seed_data import ALL_MAJORS
        from app.utilities.slugs import slugify

        for name, area in ALL_MAJORS.items():
            db.add(Major(slug=slugify(name), name=name, field=area))
    await db.commit()
    await _directory(client, db)
    run_id = str((await _apply(client, db, (await _dry(client)).json()["id"]))["result_run_id"])
    review = (await client.get(f"{BASE}/{run_id}/review")).json()
    for item in review["items"]:
        await client.put(f"{BASE}/{run_id}/review/{item['unitid']}", json={"decision": "accept"})
    token = (await client.get(f"{BASE}/{run_id}/publication-preview")).json()["preview_token"]
    counts = (
        await client.post(
            f"{BASE}/{run_id}/publish", json={"confirm": RELEASE, "preview_token": token}
        )
    ).json()["counts"]
    assert counts["major_links"] > 0

    # Every official link is backed by a published associate's or bachelor's program.
    links = (
        await db.execute(
            select(UniversityMajor.university_id, Major.name)
            .join(Major, Major.id == UniversityMajor.major_id)
            .where(UniversityMajor.data_source == DataSource.OFFICIAL)
        )
    ).all()
    assert len(links) == counts["major_links"]
    for university_id, major in links:
        programs = (
            await db.execute(
                select(UniversityProgram.cip_code, UniversityProgram.award_level).where(
                    UniversityProgram.university_id == university_id,
                    UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
                )
            )
        ).all()
        assert major in program_majors.links([tuple(p) for p in programs])

    university_id, major = links[0]
    major_id = await db.scalar(select(Major.id).where(Major.name == major))
    viewer = await make_client(member)
    found = await viewer.get(
        f"{API}/universities", params={"major_id": str(major_id), "limit": 100}
    )
    assert str(university_id) in {u["id"] for u in found.json()["items"]}
    from app.models.university import University

    slug = await db.scalar(select(University.slug).where(University.id == university_id))
    detail = await viewer.get(f"{API}/universities/{slug}")
    assert major in {m["name"] for m in detail.json()["majors"]}

    withdrawn = await client.post(f"{BASE}/{run_id}/withdraw", json={"confirm": RELEASE})
    assert withdrawn.status_code == 200, withdrawn.text
    assert await _programs(db, PublicationStatus.PUBLISHED) == 0
    remaining = await db.scalar(
        select(func.count())
        .select_from(UniversityMajor)
        .where(UniversityMajor.data_source == DataSource.OFFICIAL)
    )
    assert remaining == 0


async def test_programs_need_an_administrator_and_a_fresh_step_up(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, moderator, member = await staff_world(db)
    assert (await (await make_client(member)).get(BASE)).status_code in (401, 403, 404)
    assert (await (await make_client(moderator)).get(BASE)).status_code in (401, 403)
    plain = await make_client(admin)  # signed in, no fresh step-up
    assert (await plain.get(BASE)).status_code == 200
    run_id = (await _dry(plain)).json()["id"]
    started = await plain.post(
        f"{BASE}/{run_id}/apply",
        params={"confirm": RELEASE, "file_name": "c2023_a.csv"},
        content=FIXTURE.read_bytes(),
        headers=OCTET,
    )
    assert started.status_code in (401, 403)


async def test_the_database_refuses_programs_outside_the_review(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    await _directory(client, db)
    run_id = str((await _apply(client, db, (await _dry(client)).json()["id"]))["result_run_id"])
    program_id = await db.scalar(select(UniversityProgram.id).limit(1))
    await fresh_request(db)
    statements = (
        "UPDATE university_programs SET publication_status = 'published', published_at = now() "
        "WHERE id = :id",
        "INSERT INTO university_programs (university_id, cip_code, cip_title, award_level, "
        "source_release, award_year, import_run_id) SELECT university_id, '01.0000', 'x', 5, "
        "'C2023_A (final)', '2022-23', import_run_id FROM university_programs WHERE id = :id",
        "DELETE FROM university_programs WHERE id = :id",
    )
    for role in ("unibridge_app", "unibridge_staff", "unibridge_mailer", "unibridge_maintenance"):
        for sql in statements:
            message = await _as(db, role, sql, {"id": program_id})
            assert "permission denied" in message or "only" in message, (role, sql, message)
    run = await db.get(DirectoryImportRun, run_id)
    assert run is not None


async def test_even_a_stepped_up_administrator_cant_publish_past_the_review_in_sql(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    """The service checks the review first; the database checks it again, for any writer."""
    from sqlalchemy.exc import DBAPIError

    from app.services import staff_context

    admin, _, _ = await staff_world(db)
    client = await step_up(await make_client(admin), admin)
    await _directory(client, db)
    run_id = str((await _apply(client, db, (await _dry(client)).json()["id"]))["result_run_id"])
    publish_sql = text(
        "UPDATE university_programs SET publication_status = 'published', published_at = now() "
        "WHERE import_run_id = :run"
    )
    await fresh_request(db)
    previous = await staff_context.begin(db, admin)  # an administrator with a fresh step-up
    with pytest.raises(DBAPIError, match="every sampled institution has a reviewer decision"):
        async with db.begin_nested():
            await db.execute(publish_sql, {"run": run_id})
    await staff_context.restore(db, previous)

    review = (await client.get(f"{BASE}/{run_id}/review")).json()["items"]
    for i, item in enumerate(review):
        decision = {"decision": "hold", "note": "Unresolved"} if i == 0 else {"decision": "accept"}
        assert (
            await client.put(f"{BASE}/{run_id}/review/{item['unitid']}", json=decision)
        ).status_code == 200
    await fresh_request(db)
    previous = await staff_context.begin(db, admin)
    with pytest.raises(DBAPIError, match="held this institution"):
        async with db.begin_nested():
            await db.execute(publish_sql, {"run": run_id})
    # A reviewed row keeps its official values.
    with pytest.raises(DBAPIError, match=r"keeps its official values"):
        async with db.begin_nested():
            await db.execute(
                text(
                    "UPDATE university_programs SET publication_status = 'published', "
                    "published_at = now(), first_major_completions = 999 "
                    "WHERE import_run_id = :run "
                    "AND university_id <> (SELECT id FROM universities WHERE ipeds_unitid = :u)"
                ),
                {"run": run_id, "u": review[0]["unitid"]},
            )
            await db.execute(
                text(
                    "UPDATE university_programs SET first_major_completions = 1000 "
                    "WHERE import_run_id = :run AND publication_status = 'published'"
                ),
                {"run": run_id},
            )
    await staff_context.restore(db, previous)
