"""Official academic programs from IPEDS Completions (``C<year>_A``).

What the data is: for every institution (UNITID), the number of awards conferred between July 1
of the first year and June 30 of the second, by program (CIP 2020 code), award level (AWLEVEL)
and first or second major. A row means the institution **reported** awards in that program and
level for that year (zero included: institutions report programs that had no completers). It is
not evidence that the program is open to applicants today, and new programs with no completions
yet are missing. The university page says so.

The workflow mirrors the directory import (``app.services.ipeds``) and shares its records:

1. **Dry run** (``dry_run``): reads the official archive, keeps 6-digit CIP rows, validates every
   field, matches UNITIDs to the directory, and records a report with a 30-institution validation
   sample. Writes only the dry-run record.
2. **Apply** (``apply``): the same file again; refused if anything the report depends on changed.
   Inserts the programs as **drafts** for that release. Applying the same file twice is refused.
3. **Review** (``decide``): an administrator records ``accept`` (checked against an authoritative
   source, e.g. the institution's catalog or College Navigator) or ``hold`` (unresolved; that
   institution's programs stay unpublished) for every sampled institution.
4. **Publish** (``publish``, fresh step-up): the run's drafts become published; for each
   institution in the release, programs from older releases are withdrawn (never edited), and
   the institution's official major links are rebuilt (``app.services.program_majors``). The
   database refuses publication without a complete review (``unibridge_program_publication_check``).
5. **Rollback** (before publication) deletes the run's drafts; **withdraw** (after) hides them.

The archive holds ``c<year>_a.csv`` and, once NCES revises it, ``c<year>_a_rv.csv``; the revised
file is the current one and is used when present. Only final releases are imported.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import re
import uuid
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, insert, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DataSource,
    ImportRunStatus,
    ImportSource,
    InstitutionControl,
    InstitutionLevel,
    PublicationStatus,
    UserRole,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.directory import DirectoryImportRun, DirectoryReviewDecision
from app.models.university import (
    AWARD_LEVELS,
    Major,
    University,
    UniversityMajor,
    UniversityProgram,
)
from app.models.user import User
from app.services import directory_records, program_majors
from app.services.audit import record_audit
from app.services.staff_context import staff_action

SOURCE_URL = "https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx"
CIP_TITLES_FILE = Path(__file__).resolve().parents[1] / "data" / "cip2020_titles.csv"
# NCES "CIPCode2020.csv" (https://nces.ed.gov/ipeds/cipcode/Files/CIPCode2020.csv), read
# 2026-12-09, SHA-256 6cf0882c1f5beb94981d0a1a72285ab5cf633759f45433fb909afbfb6d6b2657; the
# 2,325 six-digit codes and titles, trailing periods removed.
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024  # C2023_A.zip is 8.6 MB
MAX_MEMBER_BYTES = 120 * 1024 * 1024  # each CSV inside is about 43 MB
REQUIRED_COLUMNS = ("UNITID", "CIPCODE", "MAJORNUM", "AWLEVEL", "CTOTALT")
MAX_LISTED = 50
SAMPLE_SIZE = 30
INSERT_BATCH = 2000

_RELEASE = re.compile(r"^C(?P<year>20\d{2})_A(?: \((?P<status>final|provisional)\))?$")
_CIP6 = re.compile(r"^\d{2}\.\d{4}$")
_CIP_SUMMARY = re.compile(r"^\d{2}(\.\d{2})?$|^99$")


class ProgramFileError(BadRequestError):
    code = "programs_file_invalid"


@cache
def cip_titles() -> dict[str, str]:
    with CIP_TITLES_FILE.open(encoding="utf-8", newline="") as handle:
        return {row["cip_code"]: row["cip_title"] for row in csv.DictReader(handle)}


def award_year(year: int) -> str:
    """C2023_A covers awards from July 2022 to June 2023."""
    return f"{year - 1}-{str(year)[2:]}"


# --- Reading ----------------------------------------------------------------------------------


@dataclass
class ProgramSource:
    file_name: str
    member: str
    revised: bool
    release: str
    year: int
    sha256: str
    rows_read: int
    summary_rows: int
    # (unitid, cip, award_level) → [first-major awards, second-major awards]
    programs: dict[tuple[int, str, int], list[int]]
    invalid: Counter[str]
    invalid_examples: list[dict[str, Any]]


def parse_release(release: str) -> int:
    match = _RELEASE.fullmatch(release.strip())
    if match is None:
        raise ProgramFileError('The release must look like "C2023_A" or "C2023_A (final)".')
    if match.group("status") == "provisional":
        raise ProgramFileError("Only final IPEDS releases are imported.")
    return int(match.group("year"))


def read_release(path: Path, *, release: str) -> ProgramSource:
    """Stream ``C<year>_A.zip`` (or one of its CSVs) for ``release``, keeping five columns.

    Refuses a mismatched release or file, an unexpected archive, oversized content, an
    undecodable byte, a missing column or an empty file. Rows with a bad value are counted as
    invalid (with examples) and skipped; 2-digit CIP rows are totals and are skipped."""
    year = parse_release(release)
    size = path.stat().st_size
    content = path.read_bytes()
    if size > MAX_MEMBER_BYTES:
        raise ProgramFileError(f"{path.name} is too large.")
    sha256 = hashlib.sha256(content).hexdigest()
    plain, revised_name = f"c{year}_a.csv", f"c{year}_a_rv.csv"
    if path.suffix.lower() == ".zip":
        if size > MAX_ARCHIVE_BYTES:
            raise ProgramFileError(f"{path.name} is larger than {MAX_ARCHIVE_BYTES // 2**20} MB.")
        if path.name.lower() != f"c{year}_a.zip":
            raise ProgramFileError(f"{path.name} isn't the {release} archive (C{year}_A.zip).")
        archive = zipfile.ZipFile(io.BytesIO(content))
        names = {n.lower(): n for n in archive.namelist() if not n.endswith("/")}
        if not set(names) <= {plain, revised_name} or plain not in names:
            raise ProgramFileError(
                f"C{year}_A.zip should contain {plain} (and possibly {revised_name}); "
                f"it has {sorted(names.values())}."
            )
        member = names.get(revised_name) or names[plain]
        info = archive.getinfo(member)
        if info.file_size > MAX_MEMBER_BYTES:
            raise ProgramFileError(f"{member} is too large.")
        raw: io.IOBase = archive.open(member)
    elif path.name.lower() in (plain, revised_name):
        member = path.name
        raw = io.BytesIO(content)
    else:
        raise ProgramFileError(f"{path.name} isn't the {release} completions file.")

    text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")  # type: ignore[arg-type]
    reader = csv.reader(text)
    try:
        header = [h.strip().upper() for h in next(reader)]
    except (StopIteration, UnicodeDecodeError) as exc:
        raise ProgramFileError("The file has no readable header.") from exc
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ProgramFileError(f"Missing required columns: {', '.join(missing)}.")
    at = {c: header.index(c) for c in REQUIRED_COLUMNS}
    titles = cip_titles()
    programs: dict[tuple[int, str, int], list[int]] = {}
    invalid: Counter[str] = Counter()
    examples: list[dict[str, Any]] = []
    rows = summary = 0
    seen: set[tuple[tuple[int, str, int], str]] = set()

    def bad(reason: str, line: int, row: list[str]) -> None:
        invalid[reason] += 1
        if len(examples) < MAX_LISTED:
            examples.append({"line": line, "reason": reason, "values": row[:5]})

    try:
        for row in reader:
            rows += 1
            line = reader.line_num
            if len(row) != len(header):
                bad("wrong number of values", line, row)
                continue
            unitid_s, cip, majornum, level_s, total_s = (
                row[at[c]].strip() for c in REQUIRED_COLUMNS
            )
            if _CIP_SUMMARY.fullmatch(cip):
                summary += 1
                continue
            if not unitid_s.isdigit() or not 100000 <= int(unitid_s) <= 999999:
                bad("UNITID isn't a 6-digit number", line, row)
                continue
            if not _CIP6.fullmatch(cip):
                bad("CIP code isn't in NN.NNNN form", line, row)
                continue
            if cip not in titles:
                bad("CIP code isn't in CIP 2020", line, row)
                continue
            if not level_s.isdigit() or int(level_s) not in AWARD_LEVELS:
                bad("unknown award level", line, row)
                continue
            if majornum not in ("1", "2"):
                bad("first/second major isn't 1 or 2", line, row)
                continue
            if not total_s.isdigit():
                bad("award count isn't a whole number", line, row)
                continue
            key = (int(unitid_s), cip, int(level_s))
            if (key, majornum) in seen:
                bad("duplicate row", line, row)
                continue
            seen.add((key, majornum))
            counts = programs.setdefault(key, [0, 0])
            counts[0 if majornum == "1" else 1] = int(total_s)
    except UnicodeDecodeError as exc:
        raise ProgramFileError("The file isn't valid UTF-8 text.") from exc
    except csv.Error as exc:
        raise ProgramFileError(f"The CSV can't be read: {exc}.") from exc
    if not rows:
        raise ProgramFileError("The file has no records.")
    return ProgramSource(
        file_name=path.name,
        member=member,
        revised=member.lower() == revised_name,
        release=f"C{year}_A (final)",
        year=year,
        sha256=sha256,
        rows_read=rows,
        summary_rows=summary,
        programs=programs,
        invalid=invalid,
        invalid_examples=examples,
    )


# --- Planning ---------------------------------------------------------------------------------


@dataclass
class ProgramPlan:
    report: dict[str, Any]
    rows: list[dict[str, Any]] = field(default_factory=list)  # draft rows to write


@dataclass(frozen=True)
class _Institution:
    id: uuid.UUID
    unitid: int
    name: str
    level: InstitutionLevel | None
    control: InstitutionControl | None
    published: bool


SAMPLE_STRATA: tuple[tuple[str, int], ...] = (
    ("largest program list (top 5%)", 5),
    ("community college (public 2-year)", 6),
    ("public 4-year", 5),
    ("private non-profit 4-year", 5),
    ("private for-profit", 3),
    ("no undergraduate programs reported", 2),
)


def _validation_sample(
    matched: dict[int, _Institution],
    per_institution: dict[int, list[tuple[str, int]]],
    seed: str,
) -> list[dict[str, Any]]:
    rng = random.Random(seed)  # noqa: S311 - reproducible sampling, not security
    sizes = sorted(len(v) for v in per_institution.values())
    large = sizes[int(len(sizes) * 0.95)] if sizes else 0

    def strata(unitid: int) -> list[str]:
        inst = matched[unitid]
        programs = per_institution.get(unitid, [])
        return [
            label
            for label, hit in (
                ("largest program list (top 5%)", len(programs) >= large > 0),
                (
                    "community college (public 2-year)",
                    inst.level is InstitutionLevel.TWO_YEAR
                    and inst.control is InstitutionControl.PUBLIC,
                ),
                (
                    "public 4-year",
                    inst.level is InstitutionLevel.FOUR_YEAR
                    and inst.control is InstitutionControl.PUBLIC,
                ),
                (
                    "private non-profit 4-year",
                    inst.level is InstitutionLevel.FOUR_YEAR
                    and inst.control is InstitutionControl.PRIVATE_NONPROFIT,
                ),
                ("private for-profit", inst.control is InstitutionControl.PRIVATE_FOR_PROFIT),
                (
                    "no undergraduate programs reported",
                    bool(programs) and all(not AWARD_LEVELS[lv][1] for _, lv in programs),
                ),
            )
            if hit
        ]

    eligible = sorted(u for u in per_institution if u in matched)
    picked: dict[int, str] = {}
    for label, minimum in SAMPLE_STRATA:
        have = sum(1 for u in picked if label in strata(u))
        pool = [u for u in eligible if u not in picked and label in strata(u)]
        for unitid in rng.sample(pool, min(max(0, minimum - have), len(pool))):
            picked[unitid] = label
    rest = [u for u in eligible if u not in picked]
    for unitid in rng.sample(rest, min(SAMPLE_SIZE - len(picked), len(rest))):
        picked[unitid] = "random"
    return [
        {
            "unitid": unitid,
            "name": matched[unitid].name,
            "picked_as": label,
            "programs": len(per_institution[unitid]),
            "undergraduate": sum(1 for _, lv in per_institution[unitid] if AWARD_LEVELS[lv][1]),
        }
        for unitid, label in sorted(picked.items())
    ]


async def build_plan(db: AsyncSession, source: ProgramSource) -> ProgramPlan:
    universities = (
        await db.execute(
            select(
                University.id,
                University.ipeds_unitid,
                University.name,
                University.institution_level,
                University.control,
                University.publication_status,
            ).where(
                University.ipeds_unitid.is_not(None),
                University.data_source == DataSource.OFFICIAL,
            )
        )
    ).all()
    matched = {
        row.ipeds_unitid: _Institution(
            row.id,
            row.ipeds_unitid,
            row.name,
            row.institution_level,
            row.control,
            row.publication_status is PublicationStatus.PUBLISHED,
        )
        for row in universities
    }
    titles = cip_titles()
    in_file = {unitid for unitid, _, _ in source.programs}
    unmatched = sorted(in_file - set(matched))
    per_institution: dict[int, list[tuple[str, int]]] = defaultdict(list)
    rows: list[dict[str, Any]] = []
    by_level: Counter[str] = Counter()
    zero = 0
    for (unitid, cip, level), (first, second) in sorted(source.programs.items()):
        inst = matched.get(unitid)
        if inst is None:
            continue
        per_institution[unitid].append((cip, level))
        by_level[AWARD_LEVELS[level][0]] += 1
        if first + second == 0:
            zero += 1
        rows.append(
            {
                "university_id": inst.id,
                "cip_code": cip,
                "cip_title": titles[cip],
                "award_level": level,
                "first_major_completions": first,
                "second_major_completions": second,
            }
        )

    # Against what is stored for this release (a re-import) and what is published now.
    stored = {
        (r.university_id, r.cip_code, r.award_level): r
        for r in (
            await db.execute(
                select(
                    UniversityProgram.university_id,
                    UniversityProgram.cip_code,
                    UniversityProgram.award_level,
                    UniversityProgram.first_major_completions,
                    UniversityProgram.second_major_completions,
                    UniversityProgram.publication_status,
                ).where(
                    UniversityProgram.source_release == source.release,
                    UniversityProgram.publication_status != PublicationStatus.WITHDRAWN,
                )
            )
        ).all()
    }
    published_other = {
        (r.university_id, r.cip_code, r.award_level)
        for r in (
            await db.execute(
                select(
                    UniversityProgram.university_id,
                    UniversityProgram.cip_code,
                    UniversityProgram.award_level,
                ).where(
                    UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
                    UniversityProgram.source_release != source.release,
                )
            )
        ).all()
    }
    new = unchanged = changed = 0
    keys = set()
    for row in rows:
        key = (row["university_id"], row["cip_code"], row["award_level"])
        keys.add(key)
        current = stored.get(key)
        if current is None:
            new += 1
        elif (current.first_major_completions, current.second_major_completions) == (
            row["first_major_completions"],
            row["second_major_completions"],
        ):
            unchanged += 1
        else:
            changed += 1
    release_institutions = {r["university_id"] for r in rows}
    no_longer = sum(1 for k in published_other if k[0] in release_institutions and k not in keys)
    continuing = sum(1 for k in published_other if k in keys)

    without_programs = [
        {"unitid": i.unitid, "name": i.name}
        for i in sorted(matched.values(), key=lambda i: i.unitid)
        if i.unitid not in per_institution
    ]
    undergraduate = sum(1 for r in rows if AWARD_LEVELS[r["award_level"]][1])
    report = {
        "file": {
            "name": source.file_name,
            "member": source.member,
            "revised": source.revised,
            "sha256": source.sha256,
            "release": source.release,
            "award_year": award_year(source.year),
            "source_url": SOURCE_URL,
            "rows_read": source.rows_read,
            "summary_rows_skipped": source.summary_rows,
            "cip_titles": "CIP 2020 (NCES CIPCode2020.csv)",
        },
        "invalid": {
            "count": sum(source.invalid.values()),
            "by_reason": dict(source.invalid),
            "examples": source.invalid_examples,
        },
        "institutions": {
            "in_file": len(in_file),
            "matched": len(per_institution),
            "matched_published": sum(1 for u in per_institution if matched[u].published),
            "unmatched": len(unmatched),
            "unmatched_examples": unmatched[:MAX_LISTED],
            "unmatched_reason": "not in the directory (outside its scope, or not imported yet)",
            "directory_without_programs": len(without_programs),
            "directory_without_programs_examples": without_programs[:MAX_LISTED],
        },
        "programs": {
            "total": len(rows),
            "undergraduate": undergraduate,
            "graduate": len(rows) - undergraduate,
            "by_award_level": dict(sorted(by_level.items())),
            "with_zero_awards": zero,
            "unique_cip_codes": len({r["cip_code"] for r in rows}),
        },
        "changes": {
            "new": new,
            "changed": changed,
            "unchanged": unchanged,
            "already_published_from_other_releases": continuing,
            "would_be_withdrawn_from_older_releases": no_longer,
        },
        "validation_sample": _validation_sample(matched, per_institution, source.sha256),
    }
    return ProgramPlan(report=report, rows=rows)


def _comparable(report: dict[str, Any]) -> dict[str, Any]:
    return {key: report[key] for key in ("file", "invalid", "institutions", "programs", "changes")}


# --- Staff steps ------------------------------------------------------------------------------


def require_admin(actor: User | None) -> None:
    if actor is None or actor.role is not UserRole.ADMIN:
        raise ForbiddenError("Only UniBridge administrators can import academic programs.")


def require_program_run(run: DirectoryImportRun) -> None:
    if run.source is not ImportSource.IPEDS_COMPLETIONS:
        raise NotFoundError("This isn't an academic program import.")


@staff_action()
async def dry_run(db: AsyncSession, path: Path, *, release: str, actor: User) -> DirectoryImportRun:
    require_admin(actor)
    source = read_release(path, release=release)
    plan = await build_plan(db, source)
    run = await directory_records.begin_import_run(
        db,
        actor,
        source=ImportSource.IPEDS_COMPLETIONS,
        release=source.release,
        file_name=source.file_name,
        file_sha256=source.sha256,
        row_count=source.rows_read,
        dry_run=True,
    )
    run.counts = plan.report
    await db.flush()
    return run


@staff_action()
async def apply(
    db: AsyncSession, path: Path, *, release: str, actor: User, dry_run_id: uuid.UUID
) -> DirectoryImportRun:
    """Insert exactly what the dry run reported, as drafts, in the caller's transaction."""
    require_admin(actor)
    reviewed = await db.get(DirectoryImportRun, dry_run_id)
    if (
        reviewed is None
        or reviewed.status is not ImportRunStatus.DRY_RUN
        or reviewed.source is not ImportSource.IPEDS_COMPLETIONS
    ):
        raise ConflictError("Apply needs the id of a program dry run.", code="dry_run_required")
    source = read_release(path, release=release)
    if (reviewed.file_sha256, reviewed.release) != (source.sha256, source.release):
        raise ConflictError(
            "This file or release isn't the one the dry run reviewed.", code="dry_run_mismatch"
        )
    pending = await db.scalar(
        select(DirectoryImportRun.id).where(
            DirectoryImportRun.source == ImportSource.IPEDS_COMPLETIONS,
            DirectoryImportRun.release == source.release,
            DirectoryImportRun.status == ImportRunStatus.APPLIED,
        )
    )
    if pending is not None:
        raise ConflictError(
            f"{source.release} was already applied (run {pending}). Roll it back first, or "
            "import the next release.",
            code="import_already_applied",
        )
    plan = await build_plan(db, source)
    if _comparable(plan.report) != _comparable(reviewed.counts or {}):
        raise ConflictError(
            "The database or file changed since the dry run. Run a new dry run and review it.",
            code="dry_run_stale",
        )
    run = await directory_records.begin_import_run(
        db,
        actor,
        source=ImportSource.IPEDS_COMPLETIONS,
        release=source.release,
        file_name=source.file_name,
        file_sha256=source.sha256,
        row_count=source.rows_read,
        dry_run=False,
    )
    common = {
        "source_release": source.release,
        "award_year": award_year(source.year),
        "import_run_id": run.id,
    }
    for start in range(0, len(plan.rows), INSERT_BATCH):
        batch = [{**row, **common} for row in plan.rows[start : start + INSERT_BATCH]]
        await db.execute(insert(UniversityProgram), batch)
    summary = {
        **plan.report,
        "applied": {"inserted": len(plan.rows), "published": 0},
        "dry_run_id": str(reviewed.id),
    }
    await directory_records.finish_import_run(db, run, actor, counts=summary)
    return run


@staff_action()
async def rollback(db: AsyncSession, run: DirectoryImportRun, actor: User) -> dict[str, int]:
    """Delete an applied, unpublished run's drafts. A published run is withdrawn instead."""
    require_admin(actor)
    require_program_run(run)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import can be rolled back.", code="import_not_applied")
    published = await db.scalar(
        select(func.count())
        .select_from(UniversityProgram)
        .where(
            UniversityProgram.import_run_id == run.id,
            UniversityProgram.publication_status != PublicationStatus.DRAFT,
        )
    )
    if published:
        raise ConflictError(
            "Programs from this import were published. Withdraw them instead.",
            code="import_published",
        )
    result = await db.execute(
        delete(UniversityProgram).where(UniversityProgram.import_run_id == run.id)
    )
    run.status = ImportRunStatus.ROLLED_BACK
    run.rolled_back_at = datetime.now(UTC)
    run.rolled_back_by_id = actor.id
    await db.flush()
    counts = {"drafts_removed": int(result.rowcount or 0)}  # type: ignore[attr-defined]
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="program_import.rolled_back",
        target_type="directory_import_run",
        target_id=run.id,
        details=counts,
    )
    return counts


# --- Review -----------------------------------------------------------------------------------


def sample(run: DirectoryImportRun) -> list[dict[str, Any]]:
    entries = (run.counts or {}).get("validation_sample") or []
    return [e for e in entries if isinstance(e, dict) and isinstance(e.get("unitid"), int)]


async def decisions(
    db: AsyncSession, run: DirectoryImportRun
) -> dict[int, DirectoryReviewDecision]:
    return {
        d.unitid: d
        for d in await db.scalars(
            select(DirectoryReviewDecision).where(DirectoryReviewDecision.run_id == run.id)
        )
    }


@staff_action()
async def decide(
    db: AsyncSession,
    run: DirectoryImportRun,
    actor: User,
    *,
    unitid: int,
    decision: str,
    note: str | None,
) -> DirectoryReviewDecision:
    """``accept``: the institution's program list was checked against an authoritative source.
    ``hold``: unresolved (a note is required); that institution's programs stay unpublished."""
    require_admin(actor)
    require_program_run(run)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import is reviewed.", code="import_not_applied")
    if decision not in ("accept", "hold"):
        raise BadRequestError("The decision is accept or hold.", code="invalid_decision")
    if not any(e["unitid"] == unitid for e in sample(run)):
        raise NotFoundError("This institution isn't in the import's validation sample.")
    note = (note or "").strip()[:1000] or None
    if decision == "hold" and not note:
        raise BadRequestError("Say what is unresolved.", code="hold_reason_required")
    university_id = await db.scalar(select(University.id).where(University.ipeds_unitid == unitid))
    record = await db.scalar(
        select(DirectoryReviewDecision)
        .where(DirectoryReviewDecision.run_id == run.id, DirectoryReviewDecision.unitid == unitid)
        .with_for_update()
    )
    previous = record.decision if record else None
    if record is None:
        record = DirectoryReviewDecision(run_id=run.id, unitid=unitid, source_release=run.release)
        db.add(record)
    record.decision = decision
    record.note = note
    record.university_id = university_id
    record.reviewer_id = actor.id  # the database stamps it from the staff session regardless
    await db.flush()
    await db.refresh(record)
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="program_review.decided",
        target_type="directory_import_run",
        target_id=run.id,
        details={"unitid": unitid, "decision": decision, "previous": previous, "note": note},
    )
    return record


async def _held_university_ids(db: AsyncSession, run: DirectoryImportRun) -> list[uuid.UUID]:
    return list(
        await db.scalars(
            select(University.id)
            .join(
                DirectoryReviewDecision, DirectoryReviewDecision.unitid == University.ipeds_unitid
            )
            .where(
                DirectoryReviewDecision.run_id == run.id, DirectoryReviewDecision.decision == "hold"
            )
        )
    )


async def publication_preview(db: AsyncSession, run: DirectoryImportRun) -> dict[str, Any]:
    require_program_run(run)
    held = await _held_university_ids(db, run)
    rows = (
        await db.execute(
            select(UniversityProgram.university_id, func.count())
            .where(
                UniversityProgram.import_run_id == run.id,
                UniversityProgram.publication_status == PublicationStatus.DRAFT,
            )
            .group_by(UniversityProgram.university_id)
        )
    ).all()
    expected = sample(run)
    decided = await decisions(db, run)
    missing = [e["unitid"] for e in expected if e["unitid"] not in decided]
    publishable = {uid: n for uid, n in rows if uid not in set(held)}
    state = {
        "run": str(run.id),
        "status": run.status.value,
        "rows": sorted(f"{uid}:{n}" for uid, n in publishable.items()),
        "held": sorted(str(u) for u in held),
        "decisions": sorted(
            f"{u}:{d.decision}:{d.decided_at.isoformat()}" for u, d in decided.items()
        ),
    }
    return {
        "would_publish": sum(publishable.values()),
        "institutions": len(publishable),
        "held_institutions": len(held),
        "review_complete": bool(expected) and not missing,
        "missing": missing[:MAX_LISTED],
        "preview_token": hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest(),
    }


@staff_action()
async def publish(
    db: AsyncSession, run: DirectoryImportRun, actor: User, *, preview_token: str
) -> dict[str, int]:
    """Publish the run's drafts (except held institutions), withdraw the same institutions'
    programs from older releases, and rebuild their official major links."""
    require_admin(actor)
    require_program_run(run)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import can be published.", code="import_not_applied")
    preview = await publication_preview(db, run)
    if not preview["review_complete"]:
        raise ConflictError(
            f"{len(preview['missing'])} sampled institutions have no reviewer decision yet.",
            code="review_incomplete",
            details={"missing": preview["missing"]},
        )
    if preview_token != preview["preview_token"]:
        raise ConflictError(
            "What this would publish changed since the preview. Review it again.",
            code="publication_preview_stale",
        )
    held = await _held_university_ids(db, run)
    now = datetime.now(UTC)
    eligible = (
        UniversityProgram.import_run_id == run.id,
        UniversityProgram.publication_status == PublicationStatus.DRAFT,
        UniversityProgram.university_id.not_in(held) if held else true(),
    )
    affected = set(
        await db.scalars(select(UniversityProgram.university_id).where(*eligible).distinct())
    )
    published = await db.execute(
        update(UniversityProgram)
        .where(*eligible)
        .values(publication_status=PublicationStatus.PUBLISHED, published_at=now)
    )
    withdrawn = await db.execute(
        update(UniversityProgram)
        .where(
            UniversityProgram.university_id.in_(affected),
            UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
            UniversityProgram.import_run_id != run.id,
        )
        .values(publication_status=PublicationStatus.WITHDRAWN)
    )
    links = await refresh_major_links(db, affected)
    counts = {
        "published": int(published.rowcount or 0),  # type: ignore[attr-defined]
        "institutions": len(affected),
        "withdrawn_from_older_releases": int(withdrawn.rowcount or 0),  # type: ignore[attr-defined]
        "held_institutions": len(held),
        "major_links": links,
    }
    run.counts = {**(run.counts or {}), "published": counts}
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="program_import.published",
        target_type="directory_import_run",
        target_id=run.id,
        details=counts,
    )
    return counts


@staff_action()
async def withdraw(db: AsyncSession, run: DirectoryImportRun, actor: User) -> dict[str, int]:
    """Hide a published run's programs (kept, never deleted) and rebuild the major links."""
    require_admin(actor)
    require_program_run(run)
    affected = set(
        await db.scalars(
            select(UniversityProgram.university_id)
            .where(
                UniversityProgram.import_run_id == run.id,
                UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
            )
            .distinct()
        )
    )
    result = await db.execute(
        update(UniversityProgram)
        .where(
            UniversityProgram.import_run_id == run.id,
            UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
        )
        .values(publication_status=PublicationStatus.WITHDRAWN)
    )
    links = await refresh_major_links(db, affected)
    counts = {"withdrawn": int(result.rowcount or 0), "major_links": links}  # type: ignore[attr-defined]
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="program_import.withdrawn",
        target_type="directory_import_run",
        target_id=run.id,
        details=counts,
    )
    return counts


async def refresh_major_links(db: AsyncSession, university_ids: set[uuid.UUID]) -> int:
    """Rebuild the official university-major links of these institutions from their published
    programs (``program_majors``). Links entered by staff or seeded locally are left alone."""
    if not university_ids:
        return 0
    majors = {m.name: m.id for m in (await db.scalars(select(Major))).all()}
    ids = list(university_ids)
    await db.execute(
        delete(UniversityMajor).where(
            UniversityMajor.university_id.in_(ids),
            UniversityMajor.data_source == DataSource.OFFICIAL,
        )
    )
    programs: dict[uuid.UUID, list[tuple[str, int]]] = defaultdict(list)
    for uid, cip, level in (
        await db.execute(
            select(
                UniversityProgram.university_id,
                UniversityProgram.cip_code,
                UniversityProgram.award_level,
            ).where(
                UniversityProgram.university_id.in_(ids),
                UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
            )
        )
    ).all():
        programs[uid].append((cip, level))
    existing = {
        (uid, mid)
        for uid, mid in (
            await db.execute(
                select(UniversityMajor.university_id, UniversityMajor.major_id).where(
                    UniversityMajor.university_id.in_(ids)
                )
            )
        ).all()
    }
    rows = [
        {"university_id": uid, "major_id": majors[name], "data_source": DataSource.OFFICIAL}
        for uid, found in programs.items()
        for name in sorted(program_majors.links(found))
        if name in majors and (uid, majors[name]) not in existing
    ]
    for start in range(0, len(rows), INSERT_BATCH):
        await db.execute(insert(UniversityMajor), rows[start : start + INSERT_BATCH])
    return len(rows)


# --- Reads ------------------------------------------------------------------------------------


async def published_programs(db: AsyncSession, university_id: uuid.UUID) -> list[UniversityProgram]:
    return list(
        await db.scalars(
            select(UniversityProgram)
            .where(
                UniversityProgram.university_id == university_id,
                UniversityProgram.publication_status == PublicationStatus.PUBLISHED,
            )
            .order_by(UniversityProgram.cip_title, UniversityProgram.award_level)
        )
    )
