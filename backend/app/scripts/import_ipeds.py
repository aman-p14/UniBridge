"""Staff-only IPEDS directory importer (D3-8). Dry run is the default.

    python -m app.scripts.import_ipeds dry-run  --file hd2023.csv --release HD2023 --actor-email A
    python -m app.scripts.import_ipeds apply    --file hd2023.csv --release HD2023 \\
        --actor-email A --from-dry-run RUN_ID --confirm HD2023
    python -m app.scripts.import_ipeds rollback --run RUN_ID --actor-email A --confirm HD2023
    python -m app.scripts.import_ipeds validate --run RUN_ID [--evidence worksheet.csv] \\
                                                --actor-email A --confirm HD2023
    python -m app.scripts.import_ipeds publish  --run RUN_ID --actor-email A --confirm HD2023
    python -m app.scripts.import_ipeds report   --run RUN_ID

Uses ``DATABASE_URL`` like the API and prints the target (password hidden) first. Refuses the
demo/test databases (``unibridge_e2e``, ``unibridge_visual_review``, ``unibridge_test``) and the
local development database (``unibridge``) unless ``--allow-development-database`` is given:
official data never mixes with demo fixtures by accident. Every writing command needs
``--confirm`` with the release name. ``--actor-email`` must be an existing, active, verified
administrator; this never creates accounts or prints credentials.

Exit status: 0 done, 1 refused or failed (nothing written), 2 usage.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.enums import UserRole
from app.core.exceptions import AppError
from app.db.session import get_engine, get_sessionmaker
from app.models.directory import DirectoryImportRun
from app.models.user import User
from app.services import ipeds
from app.services.accounts import normalize_email
from app.services.identity import effectively_active_clause

DEMO_DATABASES = {"unibridge_e2e", "unibridge_visual_review", "unibridge_test"}
DEVELOPMENT_DATABASE = "unibridge"


class RefusedError(Exception):
    pass


def target_guard(database_url: str, *, allow_development: bool) -> str:
    url = make_url(database_url)
    name = url.database or ""
    if name in DEMO_DATABASES:
        raise RefusedError(
            f"{name} holds demo or test fixtures; official data isn't imported there."
        )
    if name == DEVELOPMENT_DATABASE and not allow_development:
        raise RefusedError(
            "This is the local development database. Importing there needs "
            "--allow-development-database (and the owner's approval)."
        )
    return url.render_as_string(hide_password=True)


async def _admin(db: Any, email: str) -> User:
    from datetime import UTC, datetime

    user = await db.scalar(
        select(User).where(
            User.email == normalize_email(email), effectively_active_clause(datetime.now(UTC))
        )
    )
    if user is None or user.role is not UserRole.ADMIN or user.email_verified_at is None:
        raise RefusedError("--actor-email must be an active, verified administrator.")
    return user


def _summary(report: dict[str, Any]) -> str:
    file, scope = report["file"], report["scope"]
    changes, groups = report["changes"], report["groups"]
    breakdown, domains = report["in_scope_breakdown"], report["email_domains"]
    lines = [
        f"Release {file['release']}  {file['file_name']}  sha256 {file['sha256']}",
        f"Records: {file['raw_records']} raw, {scope['valid']} valid, {scope['invalid']} invalid; "
        f"{scope['in_scope']} in scope, {scope['excluded']} excluded",
        *(f"  excluded: {n:5}  {reason}" for reason, n in scope["excluded_by_reason"].items()),
        f"In scope: {breakdown['four_year_all_controls']} four-year, "
        f"{breakdown['two_year_all_controls']} two-year "
        f"({breakdown['community_colleges_public_2_year']} public two-year community colleges); "
        f"{breakdown['hbcu']} HBCUs, {breakdown['tribal_colleges']} tribal colleges",
        f"Changes: {changes['insert']} new, {changes['update']} updated, {changes['unchanged']} "
        f"unchanged, {len(changes['closed'])} closed, {len(changes['merged'])} merged, "
        f"{len(changes['renamed'])} renamed, {changes['known_but_not_in_release_count']} known "
        "but not in this release",
        f"Groups: {groups['new']} new, {groups['renamed']} renamed, "
        f"{groups['district_candidates_count']} district candidates for staff review",
        f"Conflicts: {report['conflicts']['count']}  Invalid rows: {report['invalid']['count']}",
        f"Email-domain candidates: {domains['candidate_hosts']} hosts "
        f"({domains['candidate_hosts_edu']} .edu); approved by import: 0",
    ]
    if "applied" in report:
        lines.append(f"Applied: {json.dumps(report['applied'])}")
    return "\n".join(lines)


async def run_command(args: argparse.Namespace) -> int:
    settings = get_settings()
    try:
        target = target_guard(
            settings.database_url, allow_development=args.allow_development_database
        )
    except RefusedError as exc:
        print(f"RefusedError: {exc}", file=sys.stderr)
        return 1
    print(f"Target database: {target}", file=sys.stderr)
    try:
        async with get_sessionmaker()() as db:
            if args.command == "report":
                run = await db.get(DirectoryImportRun, uuid.UUID(args.run))
                if run is None:
                    raise RefusedError("No such import run.")
                print(json.dumps(run.counts, indent=2) if args.json else _summary(run.counts))
                return 0
            actor = await _admin(db, args.actor_email)
            if args.command == "dry-run":
                run = await ipeds.dry_run(db, Path(args.file), release=args.release, actor=actor)
                await db.commit()
                print(_summary(run.counts))
                print(f"\nDry run {run.id}. Review it, then apply with --from-dry-run {run.id}.")
                return 0
            release_name = args.release if args.command == "apply" else None
            if args.command != "apply":
                run = await db.get(DirectoryImportRun, uuid.UUID(args.run))
                if run is None:
                    raise RefusedError("No such import run.")
                release_name = run.release
            assert release_name is not None
            expected = release_name.split(" ")[0]
            if args.confirm != expected:
                raise RefusedError(f"Confirm with --confirm {expected}.")
            if args.command == "apply":
                run = await ipeds.apply(
                    db,
                    Path(args.file),
                    release=args.release,
                    actor=actor,
                    dry_run_id=uuid.UUID(args.from_dry_run),
                )
                await db.commit()
                print(_summary(run.counts))
                print(f"\nApplied as run {run.id} (drafts; validate, then publish).")
            elif args.command == "rollback":
                counts = await ipeds.rollback(db, run, actor)
                await db.commit()
                print(f"Rolled back {run.id}: {json.dumps(counts)}")
            elif args.command == "validate":
                # Needs a recorded reviewer decision for every sampled institution (made in the
                # staff tools); the optional file is attached as evidence by checksum only.
                path = Path(args.evidence) if args.evidence else None
                content = await asyncio.to_thread(path.read_bytes) if path else None
                count = await ipeds.validate(
                    db,
                    run,
                    actor,
                    evidence_name=path.name if path else None,
                    evidence_content=content,
                )
                await db.commit()
                print(f"Validated {count} institutions of run {run.id}.")
            elif args.command == "publish":
                count = await ipeds.publish(db, run, actor)
                await db.commit()
                print(f"Published {count} institutions of run {run.id}.")
            return 0
    except (RefusedError, AppError) as exc:
        message = getattr(exc, "message", None) or str(exc)
        print(f"RefusedError: {message}", file=sys.stderr)
        return 1
    finally:
        await get_engine().dispose()


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Import the official IPEDS directory (staff only).")
    root.add_argument("--allow-development-database", action="store_true")
    sub = root.add_subparsers(dest="command", required=True)
    for name in ("dry-run", "apply"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--file", required=True)
        cmd.add_argument("--release", required=True, help='e.g. "HD2023"')
        cmd.add_argument("--actor-email", required=True)
        if name == "apply":
            cmd.add_argument("--from-dry-run", required=True)
            cmd.add_argument("--confirm", required=True)
    for name in ("rollback", "validate", "publish"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--run", required=True)
        cmd.add_argument("--actor-email", required=True)
        cmd.add_argument("--confirm", required=True)
        if name == "validate":
            cmd.add_argument("--evidence", help="the reviewers' worksheet (checksum recorded)")
    report = sub.add_parser("report")
    report.add_argument("--run", required=True)
    report.add_argument("--json", action="store_true")
    return root


if __name__ == "__main__":
    sys.exit(asyncio.run(run_command(parser().parse_args())))
