"""Checking an IPEDS import's validation sample against a federal reference (directory D5).

Two references, each recorded by name in every row:

* College Navigator (NCES), each institution's current profile at
  ``https://nces.ed.gov/collegenavigator/?id=<UNITID>``: name, city and state, website and type.
* College Scorecard (U.S. Department of Education), queried by UNITID: the same fields plus
  operating status and aliases. It is used when College Navigator can't be reached.

Both are published from the institutions' own federal reporting, so a match confirms the release
was read and imported as the government publishes it; it doesn't independently prove the facts.
The result is evidence for a reviewer, not a decision: every row keeps an empty
``reviewer_decision`` column, and only a person signs the sample off (``import_ipeds validate``).

Parsing is deliberately narrow. Anything that can't be read is reported as ``unavailable``, and a
field the reference doesn't publish is left blank (not checked), never guessed.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

NAVIGATOR_URL = "https://nces.ed.gov/collegenavigator/?id={unitid}"
SCORECARD_URL = "https://api.data.gov/ed/collegescorecard/v1/schools.json"
SCORECARD_FIELDS = (
    "id,school.name,school.alias,school.city,school.state,school.school_url,school.ownership,"
    "school.operating,school.institutional_characteristics.level"
)
NAVIGATOR = "College Navigator (NCES)"
SCORECARD = "College Scorecard (U.S. Department of Education)"

STATE_NAMES = {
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
    "VI": "Virgin Islands",
}  # fmt: skip
# College Navigator's "Type" line ("4-year, Public") in the importer's sector words.
NAVIGATOR_CONTROLS = {
    "public": "public",
    "private not-for-profit": "private non-profit",
    "private for-profit": "private for-profit",
}
NAVIGATOR_LEVELS = {"4-year": "4-year", "2-year": "2-year", "less than 2-year": "less-than-2-year"}
# College Scorecard's codes in the same words.
SCORECARD_CONTROLS = {1: "public", 2: "private non-profit", 3: "private for-profit"}
SCORECARD_LEVELS = {1: "4-year", 2: "2-year", 3: "less-than-2-year"}

FIELDS = ("name", "location", "website", "type", "status", "aliases")
COLUMNS = (
    "unitid",
    "picked_as",
    "reference",
    *(f"{side}{field}" for field in FIELDS for side in ("ipeds_", "reference_", "")),
    "result",
    "checked_at",
    "source_url",
    "reviewer_decision",
    "notes",
)


@dataclass(frozen=True)
class NavigatorProfile:
    """One institution as a reference publishes it. ``sector`` is in the importer's words;
    ``operating`` and ``aliases`` are None when the reference doesn't publish them."""

    name: str
    city: str | None
    state: str | None
    website: str | None
    type: str | None
    source: str = NAVIGATOR
    sector: str | None = None
    operating: bool | None = None
    aliases: str | None = None
    url: str | None = None


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_profile(page: str) -> NavigatorProfile | None:
    """The header of a College Navigator profile, or None if the page isn't one."""
    name = re.search(r'class="headerlg"[^>]*>(.*?)</span>', page, re.S)
    if name is None:
        return None
    after = page[name.end() : name.end() + 6000]
    address = re.search(r"<br\s*/?>\s*([^<]+?)\s*<", after)
    city = state = None
    if address:
        # "800 West Campbell Road, Richardson, Texas 75080-3021"
        parts = [p.strip() for p in html.unescape(address.group(1)).split(",")]
        if len(parts) >= 2:
            city = parts[-2]
            state = re.sub(r"\s+\d{5}(-\d{4})?$", "", parts[-1]).strip() or None
    website = re.search(r"Website:.*?<a[^>]*>(.*?)</a>", after, re.S)
    kind = re.search(r"Type:(?:&nbsp;|\s)*</td>\s*<td[^>]*>(.*?)</td>", after, re.S)
    return NavigatorProfile(
        name=_text(name.group(1)),
        city=city,
        state=state,
        website=_text(website.group(1)) if website else None,
        type=_text(kind.group(1)) if kind else None,
    )


def scorecard_profiles(payload: dict[str, Any]) -> dict[int, NavigatorProfile]:
    """College Scorecard ``schools.json`` results (``SCORECARD_FIELDS``), by UNITID."""
    profiles = {}
    for item in payload.get("results") or []:
        level = SCORECARD_LEVELS.get(item.get("school.institutional_characteristics.level"))
        control = SCORECARD_CONTROLS.get(item.get("school.ownership"))
        operating = item.get("school.operating")
        profiles[int(item["id"])] = NavigatorProfile(
            name=str(item.get("school.name") or ""),
            city=item.get("school.city"),
            state=item.get("school.state"),
            website=item.get("school.school_url"),
            type=f"{level}, {control}" if level and control else None,
            source=SCORECARD,
            sector=f"{control} {level}" if level and control else None,
            operating=None if operating is None else operating == 1,
            aliases=item.get("school.alias") or "",
            url=f"{SCORECARD_URL}?id={int(item['id'])}",
        )
    return profiles


def _name_key(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower().replace("&", " and ")).strip()


def _host(value: str | None) -> str | None:
    if not value:
        return None
    host = re.sub(r"^https?://", "", value.strip().lower()).split("/")[0]
    return host.removeprefix("www.") or None


def navigator_sector(type_line: str | None) -> str | None:
    """ "4-year, Public" -> "public 4-year" (the importer's SECTOR_LABELS wording)."""
    if not type_line:
        return None
    # "4-year, Public", or with a qualifier: "4-year, primarily associate's, Public".
    parts = [p.strip().lower() for p in type_line.split(",")]
    if len(parts) < 2 or parts[0] not in NAVIGATOR_LEVELS or parts[-1] not in NAVIGATOR_CONTROLS:
        return None
    return f"{NAVIGATOR_CONTROLS[parts[-1]]} {NAVIGATOR_LEVELS[parts[0]]}"


def _state(value: Any) -> str:
    return str(STATE_NAMES.get(str(value or "").upper(), value) or "").strip().lower()


def _alias_keys(value: str | None) -> set[str]:
    return {key for part in re.split(r"[|;,/]", value or "") if (key := _name_key(part))}


def compare(
    sample: dict[str, Any],
    profile: NavigatorProfile | None,
    *,
    checked_at: str,
    source: str = NAVIGATOR,
) -> dict:
    """One CSV row: each field ``match``, ``differs`` or ``missing`` (blank when the reference
    doesn't publish it); the row's result is ``match`` only if every checked field matches."""
    unitid = sample["unitid"]
    row: dict[str, Any] = {key: "" for key in COLUMNS}
    row.update(
        unitid=unitid,
        picked_as=sample.get("picked_as") or "",
        reference=profile.source if profile else source,
        ipeds_name=sample.get("name") or "",
        ipeds_location=f"{sample.get('city') or ''}, {sample.get('state') or ''}",
        ipeds_website=sample.get("website") or "",
        ipeds_type=sample.get("sector") or "",
        ipeds_status=sample.get("status") or "",
        ipeds_aliases=sample.get("aliases") or "",
        checked_at=checked_at,
        source_url=(
            profile.url
            if profile and profile.url
            else f"{SCORECARD_URL}?id={unitid}"
            if source == SCORECARD
            else NAVIGATOR_URL.format(unitid=unitid)
        ),
    )
    if profile is None:
        row["result"] = "unavailable"
        row["notes"] = f"{source}: no record found or not readable"
        return row
    sector = profile.sector or navigator_sector(profile.type)
    checks = {
        "name": _name_key(profile.name) == _name_key(sample.get("name")),
        "location": (profile.city or "").lower() == str(sample.get("city") or "").lower()
        and _state(profile.state) == _state(sample.get("state")),
        "website": _host(profile.website) == _host(sample.get("website")),
        "type": sector is not None and sector == sample.get("sector"),
    }
    row.update(
        reference_name=profile.name,
        reference_location=f"{profile.city or ''}, {profile.state or ''}",
        reference_website=profile.website or "",
        reference_type=profile.type or "",
    )
    if profile.operating is not None:
        row["reference_status"] = "open" if profile.operating else "not operating"
        checks["status"] = row["reference_status"] == (sample.get("status") or "open")
    if profile.aliases is not None:
        row["reference_aliases"] = profile.aliases
        checks["aliases"] = _alias_keys(profile.aliases) == _alias_keys(sample.get("aliases"))
    for field, ok in checks.items():
        present = row[f"reference_{field}"].strip(", ")
        row[field] = "match" if ok else ("differs" if present else "missing")
    row["result"] = "match" if all(checks.values()) else "discrepancy"
    return row
