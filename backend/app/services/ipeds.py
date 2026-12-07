"""IPEDS directory importer (D3): read, validate, plan, apply, roll back, validate and publish.

Source: NCES IPEDS "Institutional Characteristics — Directory information" (HD<year>). Rules
(design notes):

* The file is validated completely before anything is written: size, encoding, columns, record
  count, UNITID uniqueness, data types and every categorical code against the data dictionary.
  Invalid rows are reported, never guessed at.
* ``ipeds_unitid`` is the only match key. Names never match or merge anything.
* Dry run is the default; ``apply`` needs a matching dry run (same file and release, nothing
  changed since) and records every change with its previous values in one transaction.
* New institutions are ``draft`` and inactive; publication is a separate, audited step after
  source validation. Overview text is built only from imported fields (PD-6).
* Website hosts become ``discovered`` email-domain candidates only (never approved; the
  database refuses anything else).
* Closures, mergers and renames never delete anything or move affiliations.
* Rollback restores exactly what the run changed and refuses if anything it touched was changed
  since; it never deletes institutions and dismisses only candidates the run alone created.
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
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Select, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    DataSource,
    DomainAssociationStatus,
    EmailDomainSource,
    EmailDomainStatus,
    ImportAction,
    ImportEntityType,
    ImportRunStatus,
    ImportSource,
    InstitutionControl,
    InstitutionGroupKind,
    InstitutionLevel,
    OfficialIndicator,
    OperatingStatus,
    PublicationStatus,
    UserRole,
)
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError
from app.models.directory import DirectoryImportChange, DirectoryImportRun, InstitutionGroup
from app.models.domains import (
    DomainRequest,
    EmailDomain,
    EmailDomainEvidence,
    EmailDomainInstitution,
)
from app.models.membership import MembershipVerification, UniversityMembership
from app.models.university import University
from app.models.user import User
from app.services import directory_records, directory_review, domains
from app.services.audit import record_audit
from app.services.staff_context import staff_action
from app.utilities.slugs import slugify

SOURCE_URL = "https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_LISTED = 200  # conflicts and exclusions listed in a report (all are counted)

REQUIRED_COLUMNS = (
    "UNITID",
    "INSTNM",
    "IALIAS",
    "CITY",
    "STABBR",
    "WEBADDR",
    "OPEID",
    "SECTOR",
    "ICLEVEL",
    "CONTROL",
    "DEGGRANT",
    "CYACTIVE",
    "ACT",
    "CLOSEDAT",
    "NEWID",
    "DEATHYR",
    "F1SYSTYP",
    "F1SYSNAM",
    "F1SYSCOD",
    "HBCU",
    "TRIBAL",
)

# The 50 states, D.C. and the U.S. territories (in scope), and the freely associated states
# (listed by IPEDS, excluded from the launch scope: D3-1).
STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "AS": "American Samoa", "GU": "Guam", "MP": "Northern Mariana Islands", "PR": "Puerto Rico",
    "VI": "U.S. Virgin Islands",
}  # fmt: skip
FREELY_ASSOCIATED = {"FM": "Micronesia", "MH": "Marshall Islands", "PW": "Palau"}

CODES = {
    "SECTOR": {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "99"},
    "ICLEVEL": {"1", "2", "3", "-3"},
    "CONTROL": {"1", "2", "3", "-3"},
    "DEGGRANT": {"1", "2", "-3"},
    "CYACTIVE": {"1", "3"},
    "ACT": {"A", "N", "R", "M", "C", "D", "G"},
    "HBCU": {"1", "2", "-1", "-2"},
    "TRIBAL": {"1", "2", "-1", "-2"},
    "F1SYSTYP": {"1", "2", "-1", "-2"},
}
LEVELS = {
    "1": InstitutionLevel.FOUR_YEAR,
    "2": InstitutionLevel.TWO_YEAR,
    "3": InstitutionLevel.LESS_THAN_TWO_YEAR,
}
CONTROLS = {
    "1": InstitutionControl.PUBLIC,
    "2": InstitutionControl.PRIVATE_NONPROFIT,
    "3": InstitutionControl.PRIVATE_FOR_PROFIT,
}
INDICATORS = {"1": OfficialIndicator.YES, "2": OfficialIndicator.NO}
CLOSED_ACTS = {"M", "C", "D"}  # closed this year, combined, out of business
SECTOR_LABELS = {
    "1": "public 4-year", "2": "private non-profit 4-year", "3": "private for-profit 4-year",
    "4": "public 2-year", "5": "private non-profit 2-year", "6": "private for-profit 2-year",
    "7": "public less-than-2-year", "8": "private non-profit less-than-2-year",
    "9": "private for-profit less-than-2-year",
}  # fmt: skip
CONTROL_WORDS = {
    InstitutionControl.PUBLIC: "Public",
    InstitutionControl.PRIVATE_NONPROFIT: "Private non-profit",
    InstitutionControl.PRIVATE_FOR_PROFIT: "Private for-profit",
}
LEVEL_WORDS = {
    InstitutionLevel.FOUR_YEAR: "4-year",
    InstitutionLevel.TWO_YEAR: "2-year",
    InstitutionLevel.LESS_THAN_TWO_YEAR: "less-than-2-year",
}
_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_RELEASE = re.compile(r"^HD(?P<year>20\d{2})(?: \((?P<status>final|provisional)\))?$")
_DISTRICT = re.compile(r"\bdistrict\b", re.IGNORECASE)


class IpedsFileError(BadRequestError):
    code = "ipeds_file_invalid"


# --- Reading and validating the file ----------------------------------------------------------


@dataclass
class SourceFile:
    file_name: str
    release: str
    year: int
    sha256: str
    size: int
    encoding: str
    header: list[str]
    rows: list[dict[str, str]]


def read_release(path: Path, *, release: str) -> SourceFile:
    """Read ``hd<year>.csv`` (or the official ``HD<year>.zip``) for ``release`` ("HD2023" or
    "HD2023 (final)"). Refuses a mismatched release, an unexpected file or archive, an oversized
    file, an undecodable byte, a missing column or an empty file."""
    match = _RELEASE.fullmatch(release.strip())
    if match is None:
        raise IpedsFileError('The release must look like "HD2023" or "HD2023 (final)".')
    if match.group("status") == "provisional":
        raise IpedsFileError("Only final IPEDS releases are imported (D3-3).")
    year = int(match.group("year"))
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise IpedsFileError(f"{path.name} is larger than {MAX_FILE_BYTES // 2**20} MB.")
    content = path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    expected_csv = f"hd{year}.csv"
    if path.suffix.lower() == ".zip":
        if path.name.lower() != f"hd{year}.zip":
            raise IpedsFileError(f"{path.name} isn't the {release} archive (HD{year}.zip).")
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = [n for n in archive.namelist() if not n.endswith("/")]
            if [n.lower() for n in names] != [expected_csv]:
                raise IpedsFileError(
                    f"HD{year}.zip should contain only {expected_csv}; it has {names}."
                )
            info = archive.getinfo(names[0])
            if info.file_size > MAX_FILE_BYTES:
                raise IpedsFileError(f"{names[0]} is larger than {MAX_FILE_BYTES // 2**20} MB.")
            data = archive.read(names[0])
    elif path.name.lower() == expected_csv:
        data = content
    else:
        raise IpedsFileError(f"{path.name} isn't the {release} directory file ({expected_csv}).")

    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - cp1252 decodes almost anything; kept for clarity
        raise IpedsFileError("The file isn't valid UTF-8 or Windows-1252 text.")
    if "\x00" in text:
        raise IpedsFileError("The file contains NUL bytes: not a valid CSV.")

    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [h.strip() for h in (reader.fieldnames or [])]
    duplicates = [h for h, n in Counter(header).items() if n > 1]
    if duplicates:
        raise IpedsFileError(f"Duplicate columns: {', '.join(duplicates)}.")
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise IpedsFileError(f"Missing required columns: {', '.join(missing)}.")
    reader.fieldnames = header
    rows = []
    for row in reader:
        if None in row:  # more values than columns
            raise IpedsFileError(f"Line {reader.line_num}: more values than columns.")
        rows.append({k: (v or "").strip() for k, v in row.items()})
    if not rows:
        raise IpedsFileError("The file has no records.")
    return SourceFile(
        file_name=path.name,
        release=f"HD{year} (final)",
        year=year,
        sha256=sha256,
        size=size,
        encoding="utf-8" if encoding == "utf-8-sig" else encoding,
        header=header,
        rows=rows,
    )


@dataclass
class Record:
    line: int
    unitid: int
    name: str
    aliases: str | None
    city: str | None
    state: str
    website: str | None
    website_issue: str | None
    opeid: str | None
    sector: str
    level: InstitutionLevel | None
    control: InstitutionControl | None
    degree_granting: bool | None
    cyactive: str
    act: str
    closed_on: date | None
    closed_on_estimated: bool
    death_year: int | None
    new_id: int | None
    system_type: str
    system_name: str | None
    system_code: str | None
    hbcu: OfficialIndicator
    tribal: OfficialIndicator


def _int(
    value: str, column: str, errors: list[str], *, allow: Iterable[str] = ("-1", "-2")
) -> int | None:
    if value in allow:
        return None
    if not re.fullmatch(r"\d{1,9}", value):
        errors.append(f"{column} {value!r} isn't a number")
        return None
    return int(value)


def _closed_on(
    value: str, death_year: int | None, year: int, errors: list[str]
) -> tuple[date | None, bool]:
    # "00/00/0000" is how IPEDS writes a closure whose date it doesn't know: missing, not invalid.
    if value in ("", "-2", "-1", "00/00/0000", "00000000"):
        if death_year:
            return date(death_year, 12, 31), True  # only the year is known: flagged estimate
        return None, False
    for pattern in ("%m/%d/%Y", "%m%d%Y"):
        try:
            return datetime.strptime(value, pattern).date(), False
        except ValueError:
            continue
    errors.append(f"CLOSEDAT {value!r} isn't a date")
    return None, False


def sanitize_website(raw: str) -> tuple[str | None, str | None]:
    """``https://<host>[/path]`` for a public host name, or ``(None, reason)``. Fragments and
    queries are dropped; several URLs, credentials, ports, IPs and non-web schemes are refused."""
    value = raw.strip()
    if value in ("", "-1", "-2"):
        return None, None
    value = value.split("#", 1)[0].split("?", 1)[0].strip()  # fragments may hold free text
    if re.search(r"\s", value):
        return None, "more than one address or text in the website field"
    value = re.sub(r"^https?://", "", value, flags=re.IGNORECASE)
    if re.match(r"^[a-z][a-z0-9+.-]*:", value, flags=re.IGNORECASE):
        return None, "not a web address"
    host, _, path = value.partition("/")
    if "@" in host or ":" in host:
        return None, "credentials or a port in the address"
    host = host.lower().rstrip(".")
    if not _HOST.fullmatch(host) or re.fullmatch(r"[\d.]+", host):
        return None, "not a valid public host name"
    path = re.sub(r"[^A-Za-z0-9/._~%-]", "", path).strip("/")
    url = f"https://{host}" + (f"/{path}" if path else "")
    return (url, None) if len(url) <= 300 else (f"https://{host}", None)


def website_host(url: str | None) -> str | None:
    if not url:
        return None
    host = url.removeprefix("https://").split("/", 1)[0]
    return host.removeprefix("www.")


def parse_rows(source: SourceFile) -> tuple[list[Record], list[dict[str, Any]]]:
    """Every row validated; returns the valid records and the invalid rows with reasons."""
    records: list[Record] = []
    invalid: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(source.rows, start=2):  # line 1 is the header
        errors: list[str] = []
        unitid_text = raw["UNITID"]
        if not re.fullmatch(r"[1-9]\d{5}", unitid_text):
            errors.append(f"UNITID {unitid_text!r} isn't a 6-digit identifier")
        elif unitid_text in seen:
            errors.append(f"UNITID {unitid_text} repeats line {seen[unitid_text]}")
        else:
            seen[unitid_text] = index
        name = raw["INSTNM"]
        if not name:
            errors.append("INSTNM is empty")
        elif len(name) > 200:
            errors.append("INSTNM is longer than 200 characters")
        state = raw["STABBR"]
        if state not in STATES and state not in FREELY_ASSOCIATED:
            errors.append(f"STABBR {state!r} isn't a U.S. state, territory or associated state")
        for column, allowed in CODES.items():
            if raw[column] not in allowed:
                errors.append(f"{column} {raw[column]!r} isn't a code in the data dictionary")
        opeid = raw["OPEID"]
        if opeid not in ("-1", "-2", "") and not re.fullmatch(r"\d{6,8}", opeid):
            errors.append(f"OPEID {opeid!r} isn't 6-8 digits")
        new_id = _int(raw["NEWID"], "NEWID", errors)
        death_year = _int(raw["DEATHYR"], "DEATHYR", errors)
        closed_on, estimated = _closed_on(raw["CLOSEDAT"], death_year, source.year, errors)
        system_code = raw["F1SYSCOD"] if raw["F1SYSCOD"] not in ("", "-1", "-2") else None
        if system_code is not None and not re.fullmatch(r"\d{1,10}", system_code):
            errors.append(f"F1SYSCOD {system_code!r} isn't an identifier")
        website, website_issue = sanitize_website(raw["WEBADDR"])
        if errors:
            invalid.append({"line": index, "unitid": unitid_text, "errors": errors})
            continue
        records.append(
            Record(
                line=index,
                unitid=int(unitid_text),
                name=name,
                aliases=raw["IALIAS"] if raw["IALIAS"] not in ("", "-1", "-2") else None,
                city=raw["CITY"] or None,
                state=state,
                website=website,
                website_issue=website_issue,
                opeid=opeid if opeid not in ("-1", "-2", "") else None,
                sector=raw["SECTOR"],
                level=LEVELS.get(raw["ICLEVEL"]),
                control=CONTROLS.get(raw["CONTROL"]),
                degree_granting={"1": True, "2": False}.get(raw["DEGGRANT"]),
                cyactive=raw["CYACTIVE"],
                act=raw["ACT"],
                closed_on=closed_on,
                closed_on_estimated=estimated,
                death_year=death_year,
                new_id=new_id,
                system_type=raw["F1SYSTYP"],
                system_name=raw["F1SYSNAM"] if raw["F1SYSNAM"] not in ("", "-1", "-2") else None,
                system_code=system_code,
                hbcu=INDICATORS.get(raw["HBCU"], OfficialIndicator.UNKNOWN),
                tribal=INDICATORS.get(raw["TRIBAL"], OfficialIndicator.UNKNOWN),
            )
        )
    return records, invalid


def is_open(record: Record) -> bool:
    return record.cyactive == "1" and record.act not in CLOSED_ACTS and record.act != "G"


def exclusion(record: Record) -> str | None:
    """Why a record is outside the launch scope (D3-1), or ``None`` if it's in scope."""
    if record.state in FREELY_ASSOCIATED:
        return (
            f"freely associated state ({FREELY_ASSOCIATED[record.state]}): outside the launch scope"
        )
    if record.sector == "0":
        return "administrative unit, not an institution"
    if record.act == "G":
        return "child campus reported with its main campus"
    if not is_open(record):
        return "closed, combined or inactive"
    if record.degree_granting is not True:
        return "not degree-granting"
    if record.sector == "99":
        return "sector unknown"
    return None


def overview(record: Record) -> str | None:
    """PD-6: one sentence from imported fields only, e.g. "Public 2-year institution in Mesa,
    Arizona." Never names a type the source doesn't state."""
    if record.control is None or record.level is None or record.city is None:
        return None
    return (
        f"{CONTROL_WORDS[record.control]} {LEVEL_WORDS[record.level]} institution in "
        f"{record.city}, {STATES.get(record.state, record.state)}."
    )


def slug_for(record: Record) -> str:
    """D3-5: normalized name plus UNITID, deterministic and permanent (never recomputed)."""
    return f"{slugify(record.name, max_length=66)}-{record.unitid}"


# --- Planning (shared by dry run and apply) ---------------------------------------------------

OWNED = (
    "name",
    "aliases",
    "former_names",
    "city",
    "state",
    "website_url",
    "opeid",
    "institution_level",
    "control",
    "is_degree_granting",
    "operating_status",
    "closed_on",
    "merged_into_id",
    "group_id",
    "hbcu_indicator",
    "tribal_indicator",
    "designations_source_year",
    "overview",
    "source_url",
    "source_release",
    "publication_status",
    "is_active",
    "import_run_id",
    "source_imported_at",
)
COMPARED = tuple(
    f for f in OWNED if f not in ("import_run_id", "source_imported_at", "source_release")
)


def _json(value: Any) -> Any:
    if isinstance(value, uuid.UUID | date | datetime):
        return str(value) if not isinstance(value, datetime) else value.isoformat()
    if hasattr(value, "value"):
        return value.value
    return value


@dataclass
class Plan:
    source: SourceFile
    records: list[Record]
    invalid: list[dict[str, Any]]
    in_scope: list[Record] = field(default_factory=list)
    excluded: list[tuple[Record, str]] = field(default_factory=list)
    to_insert: list[Record] = field(default_factory=list)
    to_update: list[tuple[University, Record, dict[str, Any]]] = field(default_factory=list)
    unchanged: int = 0
    known_missing: list[int] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    groups_new: dict[str, str] = field(default_factory=dict)
    groups_renamed: dict[str, str] = field(default_factory=dict)
    group_candidates: list[dict[str, Any]] = field(default_factory=list)
    report: dict[str, Any] = field(default_factory=dict)


def _target_fields(
    record: Record,
    *,
    group_id: uuid.UUID | None,
    merged_into_id: uuid.UUID | None,
    year: int,
    release: str,
    current: University | None,
    readopt: bool = False,
) -> dict[str, Any]:
    open_ = is_open(record)
    if merged_into_id is not None:
        status = OperatingStatus.MERGED
    elif open_:
        status = OperatingStatus.OPEN
    elif record.closed_on is not None:
        status = OperatingStatus.CLOSED
    else:
        status = current.operating_status if current else OperatingStatus.OPEN
    former = current.former_names if current else None
    if current is not None and current.name != record.name:
        names = [n for n in (former or "").split("; ") if n]
        if current.name not in names:
            names.append(current.name)
        former = "; ".join(names)
    publication = current.publication_status if current else PublicationStatus.DRAFT
    active = current.is_active if current else False
    if readopt:  # withdrawn by a rolled-back import, back in a new one: a draft again
        publication = PublicationStatus.DRAFT
    if status is not OperatingStatus.OPEN and active:  # a closure hides it; nothing is deleted
        publication, active = PublicationStatus.WITHDRAWN, False
    return {
        "name": record.name,
        "aliases": record.aliases,
        "former_names": former,
        "city": record.city,
        "state": record.state,
        "website_url": record.website,
        "opeid": record.opeid,
        "institution_level": record.level,
        "control": record.control,
        "is_degree_granting": record.degree_granting,
        "operating_status": status,
        "closed_on": record.closed_on if status is OperatingStatus.CLOSED else None,
        "merged_into_id": merged_into_id,
        "group_id": group_id,
        "hbcu_indicator": record.hbcu,
        "tribal_indicator": record.tribal,
        "designations_source_year": year,
        "overview": overview(record),
        "source_url": SOURCE_URL,
        "source_release": release,
        "publication_status": publication,
        "is_active": active,
    }


async def build_plan(db: AsyncSession, source: SourceFile) -> Plan:
    records, invalid = parse_rows(source)
    plan = Plan(source=source, records=records, invalid=invalid)
    by_unitid = {r.unitid: r for r in records}
    existing = {
        u.ipeds_unitid: u
        for u in (
            await db.scalars(select(University).where(University.ipeds_unitid.is_not(None)))
        ).all()
    }
    groups = {
        g.ipeds_system_code: g
        for g in (
            await db.scalars(
                select(InstitutionGroup).where(InstitutionGroup.ipeds_system_code.is_not(None))
            )
        ).all()
    }
    taken_slugs = set(await db.scalars(select(University.slug)))
    rolled_back = set(
        await db.scalars(
            select(DirectoryImportRun.id).where(
                DirectoryImportRun.status == ImportRunStatus.ROLLED_BACK
            )
        )
    )
    # Records without a UNITID (demo, staff-added, member-suggested) are never matched by name:
    # a probable duplicate is only reported.
    unmatched = {
        (_normal(u.name), u.state)
        for u in (
            await db.scalars(select(University).where(University.ipeds_unitid.is_(None)))
        ).all()
    }

    for record in records:
        reason = exclusion(record)
        if reason is None:
            plan.in_scope.append(record)
        else:
            plan.excluded.append((record, reason))

    relevant = [r for r in records if exclusion(r) is None or r.unitid in existing]
    # Groups only from explicit IPEDS organization identifiers (D3-2).
    group_names: dict[str, set[str]] = {}
    for record in relevant:
        if record.system_type == "1" and record.system_code and record.system_name:
            group_names.setdefault(record.system_code, set()).add(record.system_name)
        elif record.system_type == "1":
            plan.conflicts.append(
                {"unitid": record.unitid, "issue": "part of an organization IPEDS doesn't identify"}
            )
    for code, names in group_names.items():
        name = sorted(names)[0]
        if len(names) > 1:
            plan.conflicts.append({"system_code": code, "issue": f"several names: {sorted(names)}"})
        if code not in groups:
            plan.groups_new[code] = name
        elif groups[code].name != name:
            plan.groups_renamed[code] = name
        if _DISTRICT.search(name):
            plan.group_candidates.append(
                {"system_code": code, "name": name, "suggested_kind": "district"}
            )

    for record in relevant:
        current = existing.get(record.unitid)
        successor = record.new_id and (existing.get(record.new_id) or by_unitid.get(record.new_id))
        if record.new_id and not successor:
            plan.conflicts.append(
                {
                    "unitid": record.unitid,
                    "issue": f"merged into {record.new_id}, which isn't known",
                }
            )
        if current is None:
            if (_normal(record.name), record.state) in unmatched:
                plan.conflicts.append(
                    {
                        "unitid": record.unitid,
                        "issue": "possible duplicate of a record without a UNITID (not merged)",
                    }
                )
            slug = slug_for(record)
            if slug in taken_slugs:
                plan.conflicts.append({"unitid": record.unitid, "issue": f"slug {slug} is taken"})
                continue
            taken_slugs.add(slug)
            plan.to_insert.append(record)
            continue
        group = groups.get(record.system_code) if record.system_code else None
        planned_group = (
            group.id if group else NEW_GROUP if record.system_code in plan.groups_new else None
        )
        target = _target_fields(
            record,
            group_id=planned_group,
            merged_into_id=existing[record.new_id].id if record.new_id in existing else None,
            year=source.year,
            release=source.release,
            current=current,
            readopt=_readopt(current, record, rolled_back),
        )
        changed = {k: v for k, v in target.items() if k in COMPARED and getattr(current, k) != v}
        if changed:
            plan.to_update.append((current, record, target))
        else:
            plan.unchanged += 1
    plan.known_missing = sorted(set(existing) - set(by_unitid))
    plan.report = _report(plan)
    return plan


NEW_GROUP = uuid.UUID(int=0)  # planning placeholder for a group the apply will create


def _normal(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def _readopt(current: University, record: Record, rolled_back: set[uuid.UUID]) -> bool:
    return (
        current.import_run_id in rolled_back
        and current.publication_status is PublicationStatus.WITHDRAWN
        and exclusion(record) is None
    )


SAMPLE_SIZE = 50
# D5: the strata every validation sample covers (minimum counts), so the 50-institution check
# against College Navigator always includes the cases most likely to be wrong, then random others.
SAMPLE_STRATA: tuple[tuple[str, int], ...] = (
    ("community college (public 2-year)", 15),
    ("member of a multi-institution system", 6),
    ("website shared with another institution (campus)", 4),
    ("private for-profit", 4),
    ("HBCU", 3),
    ("tribal college", 2),
    ("U.S. territory", 2),
    ("listed with an alias", 2),
)


def _stratum(record: Record, shared_hosts: set[str]) -> list[str]:
    host = website_host(record.website)
    return [
        label
        for label, matches in (
            ("community college (public 2-year)", record.sector == "4"),
            ("member of a multi-institution system", record.system_type == "1"),
            ("website shared with another institution (campus)", host in shared_hosts),
            ("private for-profit", record.control is InstitutionControl.PRIVATE_FOR_PROFIT),
            ("HBCU", record.hbcu is OfficialIndicator.YES),
            ("tribal college", record.tribal is OfficialIndicator.YES),
            ("U.S. territory", record.state in {"AS", "GU", "MP", "PR", "VI"}),
            ("listed with an alias", bool(record.aliases)),
        )
        if matches
    ]


def _validation_sample(in_scope: list[Record], seed: str) -> list[tuple[Record, str]]:
    """50 institutions for checking against College Navigator, chosen deterministically from the
    file's checksum: the minimum of each stratum (SAMPLE_STRATA), then random others. Each comes
    with the reason it was picked."""
    rng = random.Random(seed)  # noqa: S311 - reproducible sampling, not security
    hosts = Counter(website_host(r.website) for r in in_scope if r.website)
    shared = {h for h, n in hosts.items() if h and n > 1}
    picked: dict[int, tuple[Record, str]] = {}
    for label, minimum in SAMPLE_STRATA:
        have = sum(1 for r, _ in picked.values() if label in _stratum(r, shared))
        pool = [r for r in in_scope if r.unitid not in picked and label in _stratum(r, shared)]
        for record in rng.sample(pool, min(max(0, minimum - have), len(pool))):
            picked[record.unitid] = (record, label)
    rest = [r for r in in_scope if r.unitid not in picked]
    for record in rng.sample(rest, min(SAMPLE_SIZE - len(picked), len(rest))):
        picked[record.unitid] = (record, "random")
    return sorted(picked.values(), key=lambda pair: pair[0].unitid)


def _report(plan: Plan) -> dict[str, Any]:
    source = plan.source
    in_scope = plan.in_scope
    sectors = Counter(r.sector for r in in_scope)
    renamed = [
        {"unitid": u.ipeds_unitid, "from": u.name, "to": r.name}
        for u, r, t in plan.to_update
        if u.name != r.name
    ]
    closed = [
        u.ipeds_unitid
        for u, r, t in plan.to_update
        if t["operating_status"] is OperatingStatus.CLOSED
        and u.operating_status is not OperatingStatus.CLOSED
    ]
    merged = [
        u.ipeds_unitid
        for u, r, t in plan.to_update
        if t["operating_status"] is OperatingStatus.MERGED
        and u.operating_status is not OperatingStatus.MERGED
    ]
    hosts = Counter(website_host(r.website) for r in in_scope if r.website)
    hosts.pop(None, None)
    sample = _validation_sample(in_scope, source.sha256)
    community = [r for r in in_scope if r.sector == "4"]
    return {
        "file": {
            "release": source.release,
            "file_name": source.file_name,
            "sha256": source.sha256,
            "bytes": source.size,
            "encoding": source.encoding,
            "raw_records": len(source.rows),
            "columns": len(source.header),
        },
        "scope": {
            "valid": len(plan.records),
            "invalid": len(plan.invalid),
            "in_scope": len(in_scope),
            "excluded": len(plan.excluded),
            "excluded_by_reason": dict(
                Counter(reason for _, reason in plan.excluded).most_common()
            ),
            "excluded_freely_associated": [
                {"unitid": r.unitid, "name": r.name, "state": r.state}
                for r, reason in plan.excluded
                if r.state in FREELY_ASSOCIATED
            ],
        },
        "in_scope_breakdown": {
            "by_sector": {SECTOR_LABELS.get(k, k): v for k, v in sorted(sectors.items())},
            "community_colleges_public_2_year": len(community),
            "two_year_all_controls": sum(r.level is InstitutionLevel.TWO_YEAR for r in in_scope),
            "four_year_all_controls": sum(r.level is InstitutionLevel.FOUR_YEAR for r in in_scope),
            "by_control": dict(Counter(r.control.value for r in in_scope if r.control)),
            "hbcu": sum(r.hbcu is OfficialIndicator.YES for r in in_scope),
            "tribal_colleges": sum(r.tribal is OfficialIndicator.YES for r in in_scope),
            "territories": dict(
                Counter(r.state for r in in_scope if r.state in {"AS", "GU", "MP", "PR", "VI"})
            ),
            "by_state": dict(sorted(Counter(r.state for r in in_scope).items())),
        },
        "changes": {
            "insert": len(plan.to_insert),
            "update": len(plan.to_update),
            "update_fields": dict(
                Counter(
                    k
                    for u, r, t in plan.to_update
                    for k, v in t.items()
                    if k in COMPARED and getattr(u, k) != v
                )
            ),
            "renamed": renamed[:MAX_LISTED],
            "closed": closed[:MAX_LISTED],
            "merged": merged[:MAX_LISTED],
            "unchanged": plan.unchanged,
            "known_but_not_in_release": plan.known_missing[:MAX_LISTED],
            "known_but_not_in_release_count": len(plan.known_missing),
        },
        "groups": {
            "new": len(plan.groups_new),
            "renamed": len(plan.groups_renamed),
            "district_candidates_for_review": plan.group_candidates[:MAX_LISTED],
            "district_candidates_count": len(plan.group_candidates),
            "members_in_scope": sum(1 for r in in_scope if r.system_type == "1" and r.system_code),
        },
        "conflicts": {"count": len(plan.conflicts), "items": plan.conflicts[:MAX_LISTED]},
        "invalid": {"count": len(plan.invalid), "items": plan.invalid[:MAX_LISTED]},
        "websites": {
            "valid": sum(1 for r in in_scope if r.website),
            "invalid": [
                {"unitid": r.unitid, "issue": r.website_issue} for r in in_scope if r.website_issue
            ][:MAX_LISTED],
            "missing": sum(1 for r in in_scope if not r.website and not r.website_issue),
        },
        "email_domains": {
            "candidate_hosts": len(hosts),
            "candidate_hosts_edu": sum(1 for h in hosts if h.endswith(".edu")),
            "candidate_hosts_other": sum(1 for h in hosts if not h.endswith(".edu")),
            "hosts_shared_by_several_institutions": sum(1 for n in hosts.values() if n > 1),
            "approved_by_import": 0,
        },
        "validation_sample": [
            {
                "unitid": r.unitid,
                "name": r.name,
                "city": r.city,
                "state": r.state,
                "sector": SECTOR_LABELS.get(r.sector, r.sector),
                "website": r.website,
                "aliases": r.aliases,
                "status": "open",  # closed institutions are never in scope
                "system": r.system_name if r.system_type == "1" else None,
                "picked_as": why,
            }
            for r, why in sample
        ],
    }


# --- Runs -------------------------------------------------------------------------------------


def require_admin(actor: User | None) -> None:
    if actor is None or actor.role is not UserRole.ADMIN:
        raise ForbiddenError("Only UniBridge administrators can import the directory.")


@staff_action()
async def dry_run(db: AsyncSession, path: Path, *, release: str, actor: User) -> DirectoryImportRun:
    """Validate the file and record what an apply would do. Writes only the dry-run record."""
    require_admin(actor)
    source = read_release(path, release=release)
    plan = await build_plan(db, source)
    run = await directory_records.begin_import_run(
        db,
        actor,
        source=ImportSource.IPEDS_HD,
        release=source.release,
        file_name=source.file_name,
        file_sha256=source.sha256,
        row_count=len(source.rows),
        dry_run=True,
    )
    run.counts = plan.report
    await db.flush()
    return run


def _comparable(report: dict[str, Any]) -> dict[str, Any]:
    return {
        key: report[key] for key in ("file", "scope", "changes", "groups", "conflicts", "invalid")
    }


@staff_action()
async def apply(
    db: AsyncSession, path: Path, *, release: str, actor: User, dry_run_id: uuid.UUID
) -> DirectoryImportRun:
    """Apply exactly what the given dry run reported, in the caller's transaction."""
    require_admin(actor)
    reviewed = await db.get(DirectoryImportRun, dry_run_id)
    if reviewed is None or reviewed.status is not ImportRunStatus.DRY_RUN:
        raise ConflictError(
            "Apply needs the id of a dry run of this file.", code="dry_run_required"
        )
    source = read_release(path, release=release)
    if (reviewed.file_sha256, reviewed.release) != (source.sha256, source.release):
        raise ConflictError(
            "This file or release isn't the one the dry run reviewed.", code="dry_run_mismatch"
        )
    plan = await build_plan(db, source)
    if _comparable(plan.report) != _comparable(reviewed.counts):
        raise ConflictError(
            "The database or file changed since the dry run. Run a new dry run and review it.",
            code="dry_run_stale",
        )
    run = await directory_records.begin_import_run(
        db,
        actor,
        source=ImportSource.IPEDS_HD,
        release=source.release,
        file_name=source.file_name,
        file_sha256=source.sha256,
        row_count=len(source.rows),
        dry_run=False,
    )
    now = datetime.now(UTC)

    # Groups (explicit IPEDS organizations only).
    groups = {
        g.ipeds_system_code: g
        for g in (
            await db.scalars(
                select(InstitutionGroup).where(InstitutionGroup.ipeds_system_code.is_not(None))
            )
        ).all()
    }
    candidates = {c["system_code"] for c in plan.group_candidates}
    for code, name in plan.groups_new.items():
        group = InstitutionGroup(
            name=name,
            kind=InstitutionGroupKind.ORGANIZATION,
            suggested_kind=InstitutionGroupKind.DISTRICT if code in candidates else None,
            ipeds_system_code=code,
            data_source=DataSource.OFFICIAL,
            source_release=source.release,
            import_run_id=run.id,
        )
        db.add(group)
        await db.flush()
        groups[code] = group
        await directory_records.record_import_change(
            db,
            run,
            entity_type=ImportEntityType.INSTITUTION_GROUP,
            entity_id=group.id,
            action=ImportAction.INSERT,
            previous=None,
            current={"name": name, "code": code},
        )
    for code, name in plan.groups_renamed.items():
        group = groups[code]
        previous = {"name": group.name, "source_release": group.source_release}
        group.name, group.source_release = name, source.release
        await directory_records.record_import_change(
            db,
            run,
            entity_type=ImportEntityType.INSTITUTION_GROUP,
            entity_id=group.id,
            action=ImportAction.UPDATE,
            previous=previous,
            current={"name": name, "source_release": source.release},
        )

    existing = {
        u.ipeds_unitid: u
        for u in (
            await db.scalars(select(University).where(University.ipeds_unitid.is_not(None)))
        ).all()
    }
    inserted: dict[int, University] = {}
    for record in plan.to_insert:
        group = groups.get(record.system_code) if record.system_code else None
        fields = _target_fields(
            record,
            group_id=group.id if group else None,
            merged_into_id=None,
            year=source.year,
            release=source.release,
            current=None,
        )
        university = University(
            slug=slug_for(record),
            country="US",
            data_source=DataSource.OFFICIAL,
            ipeds_unitid=record.unitid,
            import_run_id=run.id,
            source_imported_at=now,
            **fields,
        )
        db.add(university)
        inserted[record.unitid] = university
    await db.flush()
    for record in plan.to_insert:
        university = inserted[record.unitid]
        await directory_records.record_import_change(
            db,
            run,
            entity_type=ImportEntityType.UNIVERSITY,
            entity_id=university.id,
            action=ImportAction.INSERT,
            previous=None,
            current={"unitid": record.unitid, "slug": university.slug, "name": university.name},
        )
    existing.update(inserted)

    rolled_back = set(
        await db.scalars(
            select(DirectoryImportRun.id).where(
                DirectoryImportRun.status == ImportRunStatus.ROLLED_BACK
            )
        )
    )
    for current, record, _ in plan.to_update:
        group = groups.get(record.system_code) if record.system_code else None
        target = _target_fields(
            record,
            group_id=group.id if group else None,
            merged_into_id=existing[record.new_id].id if record.new_id in existing else None,
            year=source.year,
            release=source.release,
            current=current,
            readopt=_readopt(current, record, rolled_back),
        )
        target["import_run_id"], target["source_imported_at"] = run.id, now
        previous = {k: _json(getattr(current, k)) for k in target}
        action = (
            ImportAction.MERGE
            if target["operating_status"] is OperatingStatus.MERGED
            and current.operating_status is not OperatingStatus.MERGED
            else ImportAction.CLOSE
            if target["operating_status"] is OperatingStatus.CLOSED
            and current.operating_status is not OperatingStatus.CLOSED
            else ImportAction.UPDATE
        )
        for key, value in target.items():
            setattr(current, key, value)
        await db.flush()
        await directory_records.record_import_change(
            db,
            run,
            entity_type=ImportEntityType.UNIVERSITY,
            entity_id=current.id,
            action=action,
            previous=previous,
            current={k: _json(v) for k, v in target.items()},
        )

    # Website hosts → discovered candidates only (never approved).
    discovered = associated = 0
    for record in plan.in_scope:
        host = website_host(record.website)
        university = existing.get(record.unitid)
        if not host or university is None or domains.blocked_reason(host):
            continue
        domain = await domains.live_domain(db, host)
        if domain is None and await domains.unresolved_revocation(db, host) is not None:
            continue  # D4c-2: a revoked name returns only through an admin's reconsideration
        created = domain is None
        if domain is not None and await domains.rediscover_domain(
            db, domain, actor, import_run_id=run.id
        ):
            discovered += 1  # D4-10: a candidate again (never trusted), owned by this run
            await directory_records.record_import_change(
                db,
                run,
                entity_type=ImportEntityType.EMAIL_DOMAIN,
                entity_id=domain.id,
                action=ImportAction.DISCOVER,
                previous=None,
                current={"domain": host, "rediscovered": True},
            )
        if created:
            domain = await domains.discover_domain(
                db, host, source=EmailDomainSource.IPEDS_WEBSITE, actor=actor, import_run_id=run.id
            )
            discovered += 1
            await directory_records.record_import_change(
                db,
                run,
                entity_type=ImportEntityType.EMAIL_DOMAIN,
                entity_id=domain.id,
                action=ImportAction.DISCOVER,
                previous=None,
                current={"domain": host},
            )
        assert domain is not None
        link = await db.get(EmailDomainInstitution, (domain.id, university.id))
        if link is not None and await domains.repropose_association(
            db, domain, university.id, actor
        ):
            associated += 1
            await directory_records.record_import_change(
                db,
                run,
                entity_type=ImportEntityType.EMAIL_DOMAIN_INSTITUTION,
                entity_id=domain.id,
                action=ImportAction.DISCOVER,
                previous=None,
                current={"university_id": str(university.id), "reproposed": True},
            )
        elif link is None:
            await domains.propose_association(db, domain, university.id, actor=actor)
            associated += 1
            await directory_records.record_import_change(
                db,
                run,
                entity_type=ImportEntityType.EMAIL_DOMAIN_INSTITUTION,
                entity_id=domain.id,
                action=ImportAction.DISCOVER,
                previous=None,
                current={"university_id": str(university.id)},
            )

    summary = {
        **plan.report,
        "applied": {
            "inserted": len(plan.to_insert),
            "updated": len(plan.to_update),
            "groups_created": len(plan.groups_new),
            "groups_renamed": len(plan.groups_renamed),
            "domains_discovered": discovered,
            "associations_proposed": associated,
            "domains_approved": 0,
        },
        "dry_run_id": str(reviewed.id),
    }
    await directory_records.finish_import_run(db, run, actor, counts=summary)
    return run


# --- Rollback ---------------------------------------------------------------------------------


@staff_action()
async def rollback(db: AsyncSession, run: DirectoryImportRun, actor: User) -> dict[str, int]:
    """Undo an applied run, in the caller's transaction. Refuses if anything the run changed
    was changed since. Never deletes an institution, and never touches a domain or association
    that anyone reviewed, approved or linked independently."""
    require_admin(actor)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import can be rolled back.", code="import_not_applied")
    later = await db.scalar(
        select(func.count()).where(
            DirectoryImportRun.source == run.source,
            DirectoryImportRun.status == ImportRunStatus.APPLIED,
            DirectoryImportRun.started_at > run.started_at,
        )
    )
    if later:
        raise ConflictError(
            "A later import is applied; roll that one back first.", code="later_import_applied"
        )
    changes = (
        await db.scalars(
            select(DirectoryImportChange)
            .where(DirectoryImportChange.run_id == run.id)
            .order_by(DirectoryImportChange.created_at.desc(), DirectoryImportChange.id.desc())
        )
    ).all()
    counts = Counter[str]()
    reason = f"Import {run.release} ({run.id}) rolled back"

    # 1. Refuse if a university the run changed was changed since (beyond the run's own values).
    stale: list[str] = []
    for change in changes:
        if (
            change.entity_type is ImportEntityType.UNIVERSITY
            and change.action is not ImportAction.INSERT
        ):
            university = await db.get(University, change.entity_id)
            if university is None or any(
                _json(getattr(university, k)) != v for k, v in change.current.items()
            ):
                stale.append(str(change.entity_id))
    if stale:
        raise ConflictError(
            f"{len(stale)} institutions changed after this import, so it can't be rolled back "
            "automatically.",
            code="import_rollback_conflict",
            details={"institutions": stale[:MAX_LISTED]},
        )

    for change in changes:
        if change.entity_type is ImportEntityType.EMAIL_DOMAIN_INSTITUTION:
            domain = await db.get(EmailDomain, change.entity_id)
            university_id = uuid.UUID(change.current["university_id"])
            link = await db.get(EmailDomainInstitution, (change.entity_id, university_id))
            if (
                domain is not None
                and link is not None
                and link.status is DomainAssociationStatus.PROPOSED
            ):
                await domains.remove_association(
                    db, domain, university_id, actor, reason, ended_by_run=run.id
                )
                counts["associations_removed"] += 1
            else:
                counts["associations_kept_reviewed"] += 1
    for change in changes:
        if change.entity_type is ImportEntityType.EMAIL_DOMAIN:
            domain = await db.get(EmailDomain, change.entity_id)
            if domain is not None and await _owned_only_by(db, domain, run):
                await domains.reject_domain(db, domain, actor, reason, dismissed_by_run=run.id)
                counts["domains_dismissed"] += 1
            else:
                counts["domains_kept_independent"] += 1
    for change in changes:
        if change.entity_type is not ImportEntityType.UNIVERSITY:
            continue
        university = await db.get(University, change.entity_id)
        assert university is not None
        if change.action is ImportAction.INSERT:
            # Never deleted: withdrawn (affiliations, saves and history stay attached).
            university.publication_status = PublicationStatus.WITHDRAWN
            university.is_active = False
            counts["institutions_withdrawn"] += 1
        else:
            for key, value in (change.previous or {}).items():
                setattr(university, key, _restore(key, value))
            counts["institutions_restored"] += 1
    await db.flush()
    for change in changes:
        if change.entity_type is not ImportEntityType.INSTITUTION_GROUP:
            continue
        group = await db.get(InstitutionGroup, change.entity_id)
        if group is None:
            continue
        if change.action is ImportAction.UPDATE:
            group.name = change.previous["name"]
            group.source_release = change.previous["source_release"]
            counts["groups_restored"] += 1
            continue
        await db.execute(
            update(University).where(University.group_id == group.id).values(group_id=None)
        )
        referenced = await db.scalar(
            select(
                or_(
                    exists().where(EmailDomainInstitution.group_id == group.id),
                    exists().where(EmailDomainEvidence.group_id == group.id),
                    exists().where(MembershipVerification.group_id == group.id),
                )
            )
        )
        if referenced:
            counts["groups_kept_referenced"] += 1
        else:
            await db.delete(group)
            counts["groups_removed"] += 1
    run.status = ImportRunStatus.ROLLED_BACK
    run.rolled_back_at = datetime.now(UTC)
    run.rolled_back_by_id = actor.id
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="directory_import.rolled_back",
        target_type="directory_import_run",
        target_id=run.id,
        details=dict(counts),
    )
    return dict(counts)


async def _owned_only_by(db: AsyncSession, domain: EmailDomain, run: DirectoryImportRun) -> bool:
    """D3-6: a candidate the run alone created and nobody has touched since."""
    if domain.status is not EmailDomainStatus.DISCOVERED or domain.import_run_id != run.id:
        return False
    others = await db.scalar(
        select(
            or_(
                exists().where(EmailDomainEvidence.domain_id == domain.id),
                exists().where(DomainRequest.email_domain_id == domain.id),
                exists().where(MembershipVerification.email_domain_id == domain.id),
                exists().where(
                    EmailDomainInstitution.domain_id == domain.id,
                    EmailDomainInstitution.status != DomainAssociationStatus.REMOVED,
                ),
            )
        )
    )
    return not others


_ENUM_FIELDS = {
    "institution_level": InstitutionLevel,
    "control": InstitutionControl,
    "operating_status": OperatingStatus,
    "hbcu_indicator": OfficialIndicator,
    "tribal_indicator": OfficialIndicator,
    "publication_status": PublicationStatus,
}


def _restore(key: str, value: Any) -> Any:
    if value is None:
        return None
    if key in _ENUM_FIELDS:
        return _ENUM_FIELDS[key](value)
    if key in ("merged_into_id", "group_id", "import_run_id"):
        return uuid.UUID(value)
    if key == "closed_on":
        return date.fromisoformat(value)
    if key == "source_imported_at":
        return datetime.fromisoformat(value)
    return value


# --- Validation and publication (separate, audited steps) --------------------------------------


@staff_action()
async def validate(
    db: AsyncSession,
    run: DirectoryImportRun,
    actor: User,
    *,
    evidence_name: str | None = None,
    evidence_content: bytes | None = None,
) -> int:
    """Record that people checked this release: every institution in its validation sample has a
    reviewer decision (``app.services.directory_review``), and every one decided ``hold`` is still
    on hold. Sets ``source_validated_*`` on the run's institutions in one audited step. An
    evidence file (the reviewers' worksheet) may be attached by checksum; it is never the proof."""
    require_admin(actor)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import can be validated.", code="import_not_applied")
    review = await directory_review.state(db, run)
    directory_review.require_complete(review)
    now = datetime.now(UTC)
    result = await db.execute(
        update(University)
        .where(University.import_run_id == run.id, University.data_source == DataSource.OFFICIAL)
        .values(
            source_validated_at=now, source_validated_by_id=actor.id, source_release=run.release
        )
        .execution_options(synchronize_session=False)
    )
    count = result.rowcount or 0
    decisions = Counter(d.decision for d in review.decisions.values())
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="directory_import.validated",
        target_type="directory_import_run",
        target_id=run.id,
        details={
            "institutions": count,
            "sample": len(review.expected),
            "accepted": decisions["accept"],
            "held": decisions["hold"],
            "reviewers": sorted(str(r) for r in directory_review.reviewer_ids(review)),
            **(
                {
                    "evidence": evidence_name,
                    "evidence_sha256": hashlib.sha256(evidence_content).hexdigest(),
                }
                if evidence_name and evidence_content
                else {}
            ),
        },
    )
    return count


@staff_action()
async def publish(
    db: AsyncSession,
    run: DirectoryImportRun,
    actor: User,
    *,
    preview_token: str | None = None,
) -> int:
    """Publish the run's validated, open drafts (one audited step). Institutions a reviewer placed
    on hold, or withdrew, stay as they are. With ``preview_token``, refused unless what would be
    published is exactly what that preview showed."""
    require_admin(actor)
    if run.status is not ImportRunStatus.APPLIED:
        raise ConflictError("Only an applied import can be published.", code="import_not_applied")
    directory_review.require_complete(await directory_review.state(db, run))
    deployed = get_settings().is_deployed
    candidates = (await db.scalars(_publish_candidates(run).with_for_update())).all()
    held = await _held(db, run)
    if preview_token is not None and preview_token != _preview_token(run, candidates, held):
        raise ConflictError(
            "What this would publish changed since the preview. Review it again.",
            code="publication_preview_stale",
        )
    blocked = [
        u.id for u in candidates if directory_records.publication_blockers(u, deployed=deployed)
    ]
    if blocked:
        raise ConflictError(
            f"{len(blocked)} institutions can't be published yet (validate the run first).",
            code="publication_blocked",
        )
    now = datetime.now(UTC)
    for university in candidates:
        university.publication_status = PublicationStatus.PUBLISHED
        university.published_at = university.published_at or now
        university.is_active = True
    await db.flush()
    await record_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role.value,
        action="directory_import.published",
        target_type="directory_import_run",
        target_id=run.id,
        details={"institutions": len(candidates), "held": len(held)},
    )
    return len(candidates)


def _publish_candidates(run: DirectoryImportRun) -> Select[tuple[University]]:
    """What publishing a run publishes: its open drafts that nobody held or withdrew."""
    return select(University).where(
        University.import_run_id == run.id,
        University.operating_status == OperatingStatus.OPEN,
        University.publication_status == PublicationStatus.DRAFT,
        University.publication_hold_reason.is_(None),
    )


async def _held(db: AsyncSession, run: DirectoryImportRun) -> list[uuid.UUID]:
    return list(
        await db.scalars(
            select(University.id).where(
                University.import_run_id == run.id,
                University.publication_hold_reason.is_not(None),
            )
        )
    )


def _preview_token(
    run: DirectoryImportRun, candidates: Sequence[University], held: list[uuid.UUID]
) -> str:
    """Changes whenever anything that decides the publication changes: the candidates and their
    last update (validation, holds, edits), and the held institutions."""
    state = {
        "run": str(run.id),
        "candidates": sorted(f"{u.id}:{u.updated_at.isoformat()}" for u in candidates),
        "held": sorted(str(u) for u in held),
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


async def publication_preview(db: AsyncSession, run: DirectoryImportRun) -> dict[str, Any]:
    """What ``publish`` would do now, and a token that publication must repeat."""
    candidates = (await db.scalars(_publish_candidates(run))).all()
    deployed = get_settings().is_deployed
    blocked = sum(
        1 for u in candidates if directory_records.publication_blockers(u, deployed=deployed)
    )
    held = await _held(db, run)
    review = await directory_review.state(db, run)
    return {
        "would_publish": len(candidates) - blocked,
        "blocked": blocked,
        "held": len(held),
        "review_complete": review.complete,
        "preview_token": _preview_token(run, candidates, held),
    }


async def affiliations_at(db: AsyncSession, university_ids: list[uuid.UUID]) -> int:
    """How many affiliations point at these institutions (reported before risky steps)."""
    if not university_ids:
        return 0
    return int(
        await db.scalar(
            select(func.count()).where(UniversityMembership.university_id.in_(university_ids))
        )
        or 0
    )
