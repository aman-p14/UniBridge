"""D2: institution provenance and publication, import-run tracking, institution groups, and the
visual-review SQL guard."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DataSource,
    ImportAction,
    ImportEntityType,
    ImportRunStatus,
    ImportSource,
    InstitutionGroupKind,
    OperatingStatus,
    PublicationStatus,
    UserRole,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.models.directory import DirectoryImportRun, InstitutionGroup
from app.models.university import University
from app.scripts import visual_review_sql
from app.services import directory_records, staff_context
from tests.factories import arranged_by_owner, create_university, create_user
from tests.test_production_data import env

SHA = "a" * 64


async def refused(db: AsyncSession, action: Callable[[], Awaitable[Any]]) -> str:
    """The database's own constraint, probed as the owner (stage C: the public role can't write
    institution records at all, which test_db_privileges covers)."""
    with pytest.raises(DBAPIError) as caught:
        async with arranged_by_owner(db), db.begin_nested():
            await action()
            await db.flush()
    return str(caught.value.orig)


def draft(**overrides: Any) -> University:
    fields: dict[str, Any] = {
        "slug": "example-college",
        "name": "Example College",
        "data_source": DataSource.OFFICIAL,
        "is_active": False,
        "publication_status": PublicationStatus.DRAFT,
        **overrides,
    }
    return University(**fields)


# --- Provenance constraints -------------------------------------------------------------------


async def test_unitid_is_unique_and_positive(db: AsyncSession) -> None:
    async with arranged_by_owner(db):
        db.add(draft(ipeds_unitid=228787))

    async def duplicate() -> None:
        db.add(draft(slug="other", ipeds_unitid=228787))

    assert "uq_universities_ipeds_unitid" in await refused(db, duplicate)

    async def negative() -> None:
        db.add(draft(slug="neg", ipeds_unitid=-1))

    assert "ipeds_unitid_positive" in await refused(db, negative)


@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        ({"is_active": True}, "active_is_published"),
        (
            {"publication_status": PublicationStatus.PUBLISHED, "data_source": DataSource.ADMIN},
            "published_has_date",
        ),
        (
            {"publication_status": PublicationStatus.PUBLISHED, "published_at": datetime.now(UTC)},
            "official_published_is_validated",
        ),
        ({"operating_status": OperatingStatus.CLOSED}, "closed_has_date"),
        ({"operating_status": OperatingStatus.MERGED}, "merged_has_successor"),
        ({"opeid": "12-34"}, "opeid_format"),
    ],
)
async def test_publication_and_status_constraints(
    db: AsyncSession, fields: dict[str, Any], constraint: str
) -> None:
    async def insert() -> None:
        db.add(draft(**fields))

    assert constraint in await refused(db, insert)


async def test_a_group_is_not_an_institution(db: AsyncSession) -> None:
    group = InstitutionGroup(
        name="Example Community College District", kind=InstitutionGroupKind.DISTRICT
    )
    async with arranged_by_owner(db):  # directory data (stage C)
        db.add(group)
    await db.flush()
    college = await create_university(db, domains=())
    async with arranged_by_owner(db):
        college.group_id = group.id
    from sqlalchemy import func, select

    assert await db.scalar(select(func.count()).where(University.name == group.name)) == 0


# --- Publication --------------------------------------------------------------------------------


async def test_an_official_record_is_published_only_after_source_validation(
    db: AsyncSession,
) -> None:
    staff = await create_user(db, role=UserRole.ADMIN)
    record = draft(ipeds_unitid=100654, closed_on=None)
    async with arranged_by_owner(db):  # a draft as an import leaves it
        db.add(record)
    with pytest.raises(ConflictError, match="source hasn't been validated"):
        await directory_records.publish_university(db, record, staff)
    await directory_records.validate_source(db, record, staff, release="HD2024 (final)")
    await directory_records.publish_university(db, record, staff)
    assert record.is_active and record.publication_status is PublicationStatus.PUBLISHED
    await directory_records.withdraw_university(db, record, staff)
    assert not record.is_active and record.publication_status is PublicationStatus.WITHDRAWN


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize("source", [DataSource.DEMO_SEED, DataSource.USER_SUBMITTED])
async def test_deployed_environments_never_publish_demo_or_unreviewed_records(
    monkeypatch: pytest.MonkeyPatch, db: AsyncSession, environment: str, source: DataSource
) -> None:
    monkeypatch.setattr(directory_records, "get_settings", lambda: env(environment))
    staff = await create_user(db, role=UserRole.ADMIN)
    record = draft(data_source=source)
    async with arranged_by_owner(db):  # a draft as an import leaves it
        db.add(record)
    await directory_records.validate_source(db, record, staff, release="HD2024 (final)")
    with pytest.raises(ConflictError, match="can't be published"):
        await directory_records.publish_university(db, record, staff)


async def test_only_admins_change_the_directory(db: AsyncSession) -> None:
    moderator = await create_user(db, role=UserRole.MODERATOR)
    record = draft()
    async with arranged_by_owner(db):  # a draft as an import leaves it
        db.add(record)
    with pytest.raises(ForbiddenError):
        await directory_records.validate_source(db, record, moderator, release="HD2024")


# --- Import runs --------------------------------------------------------------------------------


async def begin(db: AsyncSession, staff: Any, *, dry_run: bool = False) -> DirectoryImportRun:
    return await directory_records.begin_import_run(
        db,
        staff,
        source=ImportSource.IPEDS_HD,
        release="HD2024 (final)",
        file_name="hd2024.csv",
        file_sha256=SHA,
        row_count=2,
        dry_run=dry_run,
    )


async def test_the_same_file_is_applied_once(db: AsyncSession) -> None:
    staff = await create_user(db, role=UserRole.ADMIN)
    run = await begin(db, staff)
    await directory_records.finish_import_run(db, run, staff, counts={"inserted": 2})
    assert run.status is ImportRunStatus.APPLIED
    with pytest.raises(ConflictError, match="already applied"):
        await begin(db, staff)
    # Dry runs can repeat; the database index also refuses a second applied run.
    assert (await begin(db, staff, dry_run=True)).status is ImportRunStatus.DRY_RUN

    async def second_applied() -> None:
        db.add(
            DirectoryImportRun(
                source=ImportSource.IPEDS_HD,
                release="again",
                file_name="hd2024.csv",
                file_sha256=SHA,
                dry_run=False,
                status=ImportRunStatus.APPLIED,
                finished_at=datetime.now(UTC),
            )
        )

    assert "uq_directory_import_runs_applied_file" in await refused(db, second_applied)


async def test_every_change_keeps_what_it_replaced(db: AsyncSession) -> None:
    staff = await create_user(db, role=UserRole.ADMIN)
    uni = await create_university(db, domains=())
    run = await begin(db, staff)
    # record_import_change runs inside staff import operations: act as that staff member.
    await staff_context.begin(db, staff)
    with pytest.raises(BadRequestError):
        await directory_records.record_import_change(
            db,
            run,
            entity_type=ImportEntityType.UNIVERSITY,
            entity_id=uni.id,
            action=ImportAction.UPDATE,
            previous=None,
            current={"name": "New name"},
        )
    change = await directory_records.record_import_change(
        db,
        run,
        entity_type=ImportEntityType.UNIVERSITY,
        entity_id=uni.id,
        action=ImportAction.CLOSE,
        previous={"operating_status": "open", "closed_on": None},
        current={"operating_status": "closed", "closed_on": str(date(2025, 6, 30))},
    )
    assert change.previous == {"operating_status": "open", "closed_on": None}

    async def insert_with_previous() -> None:
        await db.execute(
            text(
                "INSERT INTO directory_import_changes (run_id, entity_type, entity_id, action, "
                "previous, current) VALUES (:r, 'university', :e, 'insert', '{}', '{}')"
            ),
            {"r": run.id, "e": uni.id},
        )

    assert "previous_unless_new" in await refused(db, insert_with_previous)
    await directory_records.finish_import_run(db, run, staff, counts={"closed": 1})
    with pytest.raises(ConflictError, match="running"):
        await directory_records.record_import_change(
            db,
            run,
            entity_type=ImportEntityType.UNIVERSITY,
            entity_id=uni.id,
            action=ImportAction.INSERT,
            previous=None,
            current={},
        )


async def test_checksums_must_be_sha256(db: AsyncSession) -> None:
    async def bad_checksum() -> None:
        db.add(
            DirectoryImportRun(
                source=ImportSource.IPEDS_HD,
                release="x",
                file_name="x.csv",
                file_sha256="not-a-checksum",
                dry_run=True,
                status=ImportRunStatus.DRY_RUN,
                finished_at=datetime.now(UTC),
            )
        )

    assert "file_sha256_hex" in await refused(db, bad_checksum)
    assert directory_records.file_checksum(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


# --- Visual-review direct SQL (independent target guard) --------------------------------------

VISUAL = "postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_visual_review"


@pytest.mark.parametrize(
    ("url", "environment", "reason"),
    [
        (
            VISUAL.replace("localhost", "db.internal.example.org"),
            "development",
            "not on this machine",
        ),
        (VISUAL.replace("unibridge_visual_review", "unibridge_prod"), "development", "deployed"),
        (
            VISUAL.replace("unibridge_visual_review", "unibridge"),
            "development",
            "not the unibridge_visual_review",
        ),
        (VISUAL, "production", "ENVIRONMENT is production"),
        (VISUAL, "staging", "ENVIRONMENT is staging"),
    ],
)
def test_visual_review_sql_refuses_any_other_target(
    monkeypatch: pytest.MonkeyPatch, url: str, environment: str, reason: str
) -> None:
    monkeypatch.setattr(visual_review_sql, "get_settings", lambda: env(environment))
    refusal = visual_review_sql.refusal(url)
    assert refusal is not None and reason in refusal


def test_visual_review_sql_allows_only_the_local_visual_review_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(visual_review_sql, "get_settings", lambda: env("development"))
    assert visual_review_sql.refusal(VISUAL) is None
