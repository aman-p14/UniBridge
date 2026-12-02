"""Staff passkey administration from a trusted shell (security plan, stage C).

    python -m app.scripts.staff_access enroll --email someone@example.org   # one-time link
    python -m app.scripts.staff_access revoke --email someone@example.org   # passkeys + sessions
    python -m app.scripts.staff_access list --email someone@example.org     # passkeys, no secrets
    python -m app.scripts.staff_access keys                                 # install/rotate keys

Runs as the **migration identity** (``MIGRATION_DATABASE_URL``, switching to ``unibridge_owner``):
enrollments and attestation keys are written where no runtime role can. Every action is
recorded in ``staff_auth_events``.

Enrollment and recovery: verify the person's identity out of band first (a call to a known
number, in person). ``enroll`` prints a link valid for 24 hours, once; send it over a separate
channel. A lost passkey: ``revoke`` (ends every session at once), then ``enroll`` again. Staff
roles themselves are granted with ``app.scripts.create_admin``.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import secrets
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.session import get_engine
from app.models.staff import StaffCredential, StaffGrant
from app.models.user import User
from app.scripts.create_admin import CommandError, owner_session
from app.services.accounts import normalize_email
from app.services.email import mask_email
from app.services.staff_auth import install_attestation_keys

ENROLLMENT_HOURS = 24


async def _staff_member(db: object, email: str) -> User:
    user = await db.scalar(select(User).where(User.email == normalize_email(email)))  # type: ignore[attr-defined]
    if user is None:
        raise CommandError("No account uses that email.")
    grant = await db.get(StaffGrant, user.id)  # type: ignore[attr-defined]
    if grant is None or grant.revoked_at is not None:
        raise CommandError("That account isn't staff. Grant a role with app.scripts.create_admin.")
    return user


async def enroll(email: str) -> str:
    token = secrets.token_urlsafe(32)
    async with owner_session() as db:
        user = await _staff_member(db, email)
        await db.execute(
            text(
                "INSERT INTO staff_enrollments (id, user_id, token_hash, expires_at) "
                "VALUES (gen_random_uuid(), :u, :t, :e)"
            ),
            {
                "u": user.id,
                "t": hashlib.sha256(token.encode()).hexdigest(),
                "e": datetime.now(UTC) + timedelta(hours=ENROLLMENT_HOURS),
            },
        )
        await db.execute(
            text(
                "INSERT INTO staff_auth_events (id, user_id, event) "
                "VALUES (gen_random_uuid(), :u, 'enrollment_issued')"
            ),
            {"u": user.id},
        )
        await db.commit()
    link = f"{get_settings().frontend_url.rstrip('/')}/staff/enroll#token={token}"
    return (
        f"One-time passkey enrollment for {mask_email(email)}, valid {ENROLLMENT_HOURS} hours.\n"
        f"Send it over a separate channel, once:\n{link}"
    )


async def revoke(email: str) -> str:
    async with owner_session() as db:
        user = await db.scalar(select(User).where(User.email == normalize_email(email)))
        if user is None:
            raise CommandError("No account uses that email.")
        passkeys = await db.execute(
            text(
                "UPDATE staff_credentials SET revoked_at = now() "
                "WHERE user_id = :u AND revoked_at IS NULL RETURNING id"
            ),
            {"u": user.id},
        )
        count = len(passkeys.all())
        await db.execute(
            text(
                "UPDATE staff_sessions SET revoked_at = now() "
                "WHERE user_id = :u AND revoked_at IS NULL"
            ),
            {"u": user.id},
        )
        await db.execute(
            text(
                "UPDATE staff_enrollments SET used_at = now() "
                "WHERE user_id = :u AND used_at IS NULL"
            ),
            {"u": user.id},
        )
        await db.execute(
            text(
                "INSERT INTO staff_auth_events (id, user_id, event) "
                "VALUES (gen_random_uuid(), :u, 'access_revoked')"
            ),
            {"u": user.id},
        )
        await db.commit()
    return f"{mask_email(email)}: {count} passkey(s) revoked; every staff session ended."


async def list_passkeys(email: str) -> str:
    async with owner_session() as db:
        user = await _staff_member(db, email)
        rows = (
            await db.scalars(
                select(StaffCredential)
                .where(StaffCredential.user_id == user.id)
                .order_by(StaffCredential.created_at)
            )
        ).all()
    lines = [
        f"{row.label or 'Passkey'}  added {row.created_at:%Y-%m-%d}  "
        f"last used {row.last_used_at:%Y-%m-%d}"
        if row.last_used_at
        else f"{row.label or 'Passkey'}  added {row.created_at:%Y-%m-%d}  never used"
        for row in rows
        if row.revoked_at is None
    ]
    return "\n".join(lines) or "No active passkeys."


async def keys() -> str:
    async with owner_session() as db:
        count = await install_attestation_keys(db)
        await db.commit()
    if not count:
        raise CommandError("STAFF_ATTESTATION_KEYS is empty: nothing to install.")
    return f"Installed {count} attestation key version(s). Never printed."


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Staff passkey administration.")
    parser.add_argument("action", choices=["enroll", "revoke", "list", "keys"])
    parser.add_argument("--email", help="the staff member's account email")
    args = parser.parse_args(argv)
    try:
        if args.action == "keys":
            print(await keys())
            return 0
        if not args.email:
            parser.error("--email is required")
        action = {"enroll": enroll, "revoke": revoke, "list": list_passkeys}[args.action]
        print(await action(args.email))
        return 0
    except CommandError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
