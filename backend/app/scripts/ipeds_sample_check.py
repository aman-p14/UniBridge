"""Check an IPEDS import's validation sample against a federal reference (directory D5).

    python -m app.scripts.import_ipeds report --run RUN_ID --json > report.json
    python -m app.scripts.ipeds_sample_check --report report.json --out sample-check.csv
    SCORECARD_API_KEY=... python -m app.scripts.ipeds_sample_check --source scorecard \
        --report report.json --out sample-check-scorecard.csv

Reads the run's 50-institution ``validation_sample`` from the report and looks each institution up
by UNITID: College Navigator profiles one request at a time, ``--delay`` seconds apart, or College
Scorecard in one request (an api.data.gov key). Writes one CSV row per institution naming the
reference: each field ``match``, ``differs`` or ``missing``, and the row's ``result``. It writes
nothing to the database. It is evidence for the reviewers, who record a decision for every
sampled institution in the staff tools (Directory, the import's review); validation needs all of
them. The CSV can be attached to the validation as evidence (its checksum is recorded).

Exit status: 0 every row matched, 1 discrepancies or unavailable profiles to review, 2 usage.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from app.services.ipeds_sample_check import (
    COLUMNS,
    NAVIGATOR,
    NAVIGATOR_URL,
    SCORECARD,
    SCORECARD_FIELDS,
    SCORECARD_URL,
    compare,
    parse_profile,
    scorecard_profiles,
)

USER_AGENT = "Mozilla/5.0 (compatible; UniBridge-directory-check/1.0)"


def fetch(unitid: int, *, attempts: int = 3, timeout: float = 60.0) -> str | None:
    request = urllib.request.Request(  # noqa: S310 - a fixed https://nces.ed.gov address
        NAVIGATOR_URL.format(unitid=int(unitid)),
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
    )
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                return response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * (attempt + 1))
    return None


def fetch_scorecard(unitids: list[int], api_key: str, *, timeout: float = 60.0) -> dict | None:
    query = urllib.parse.urlencode(
        {
            "api_key": api_key,
            "id": ",".join(str(int(u)) for u in unitids),
            "fields": SCORECARD_FIELDS,
            "per_page": 100,
        }
    )
    request = urllib.request.Request(  # noqa: S310 - a fixed https://api.data.gov address
        f"{SCORECARD_URL}?{query}", headers={"User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None


def _legacy(row: dict[str, str]) -> dict[str, str]:
    """A row from an earlier CSV in the current columns (``navigator_*`` became
    ``reference_*``)."""
    renamed = {
        (f"reference_{k.removeprefix('navigator_')}" if k.startswith("navigator_") else k): v
        for k, v in row.items()
    }
    renamed.setdefault("reference", NAVIGATOR)
    return {key: renamed.get(key) or "" for key in COLUMNS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--report", required=True, help="import_ipeds report --json output")
    parser.add_argument("--out", required=True, help="CSV to write")
    parser.add_argument("--source", choices=("navigator", "scorecard"), default="navigator")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between requests")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per request")
    parser.add_argument(
        "--resume",
        help="an earlier CSV for this sample: keep its checked rows, re-check unavailable ones",
    )
    args = parser.parse_args(argv)

    report = json.loads(Path(args.report).read_text())
    sample = report.get("validation_sample") or []
    if not sample:
        print("The report has no validation sample.", file=sys.stderr)
        return 2
    release = report.get("file", {}).get("release", "?")
    earlier: dict[str, dict[str, str]] = {}
    if args.resume:
        with Path(args.resume).open(newline="") as handle:
            earlier = {
                row["unitid"]: row
                for row in csv.DictReader(handle)
                if row.get("result") in ("match", "discrepancy")
            }
    rows = []
    fetched = 0
    scorecard: dict = {}
    if args.source == "scorecard":
        api_key = os.environ.get("SCORECARD_API_KEY")
        if not api_key:
            print("Set SCORECARD_API_KEY (an api.data.gov key).", file=sys.stderr)
            return 2
        wanted = [int(i["unitid"]) for i in sample if str(i["unitid"]) not in earlier]
        payload = fetch_scorecard(wanted, api_key, timeout=args.timeout) if wanted else {}
        if payload is None:
            print("College Scorecard couldn't be reached.", file=sys.stderr)
            return 1
        scorecard = scorecard_profiles(payload)
    checked_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    for item in sample:
        if str(item["unitid"]) in earlier:
            rows.append(_legacy(earlier[str(item["unitid"])]))
            continue
        if args.source == "scorecard":
            profile = scorecard.get(int(item["unitid"]))
            rows.append(compare(item, profile, checked_at=checked_at, source=SCORECARD))
            continue
        if fetched:
            time.sleep(args.delay)
        fetched += 1
        page = fetch(item["unitid"], timeout=args.timeout)
        checked_at = datetime.now(UTC).replace(microsecond=0).isoformat()
        rows.append(compare(item, parse_profile(page) if page else None, checked_at=checked_at))
    with Path(args.out).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    results = {key: sum(r["result"] == key for r in rows) for key in ("match", "discrepancy")}
    unavailable = len(rows) - sum(results.values())
    print(
        f"{release}: {len(rows)} institutions checked: "
        f"{results['match']} match, {results['discrepancy']} with discrepancies, "
        f"{unavailable} unavailable. Review every row before validating the run."
    )
    return 0 if results["match"] == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
