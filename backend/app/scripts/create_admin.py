"""Grant or revoke staff roles from a trusted shell (the only way to create the first admin).

    python -m app.scripts.create_admin --email someone@example.com             # make admin
    python -m app.scripts.create_admin --email someone@example.com --role moderator
    python -m app.scripts.create_admin --email someone@example.com --role user  # revoke
    python -m app.scripts.create_admin --list                                   # current staff

Rules (docs/architecture.md D32):
* Works only on an **existing** account (register in the app first) whose email is verified.
  It never creates accounts, sets passwords or prints credentials or tokens.
* Runs as the **migration identity** (``MIGRATION_DATABASE_URL``, switching to
  ``unibridge_owner``): staff grants live where no runtime role can write them (security plan,
  stage B). The public or staff service credentials can't run it.
* Asks for confirmation unless ``--yes``; refuses to demote the last admin.
* Writes a ``change_role`` moderation action and an audit entry (actor role ``cli``).
* Once one admin exists, prefer the in-app role management (admin + password re-check).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.enums import ModerationActionType, UserRole
from app.db.session import get_engine, get_sessionmaker
from app.models.profile import StudentProfile
from app.models.safety import ModerationAction
from app.models.user import User
from app.services.accounts import normalize_email
from app.services.audit import record_audit
from app.services.email import mask_email
from app.services.moderation import count_admins_locked

CLI_ROLE = "cli"


class CommandError(Exception):
    """A refusal explained to the operator (exit status 1)."""


@asynccontextmanager
async def owner_session() -> AsyncIterator[AsyncSession]:
    """A session as ``unibridge_owner`` through the migration identity."""
    url = get_settings().migration_database_url
    engine = create_async_engine(url) if url else None
    maker = async_sessionmaker(engine, expire_on_commit=False) if engine else get_sessionmaker()
    try:
        async with maker() as db:
            try:
                await db.execute(text("SET LOCAL ROLE unibridge_owner"))
            except Exception as exc:
                raise CommandError(
                    "Run this with MIGRATION_DATABASE_URL set to the migration identity "
                    "(unibridge_migrator): staff grants can't be changed by a service login."
                ) from exc
            yield db
    finally:
        if engine is not None:
            await engine.dispose()


async def list_staff() -> list[str]:
    async with owner_session() as db:
        rows = await db.execute(
            select(User.email, User.role, StudentProfile.display_name)
            .outerjoin(StudentProfile, StudentProfile.user_id == User.id)
            .where(User.role.in_((UserRole.MODERATOR, UserRole.ADMIN)))
            .order_by(User.role, User.created_at)
        )
        return [f"{role.value:<10} {mask_email(email)}  {name or ''}" for email, role, name in rows]


async def set_role(email: str, role: UserRole, *, confirm: bool) -> str:
    async with owner_session() as db:
        # Row lock first, so a concurrent change (in-app or another shell) can't interleave.
        user = (
            await db.execute(
                select(User).where(User.email == normalize_email(email)).with_for_update()
            )
        ).scalar_one_or_none()
        if user is None:
            raise CommandError("No account uses that email. Register it in the app first.")
        if role is not UserRole.USER and not user.is_email_verified:
            raise CommandError("Confirm that account's email first: staff need a verified email.")
        if user.role is role:
            return f"{mask_email(user.email)} is already {role.value}. Nothing changed."
        if user.role is UserRole.ADMIN:
            admins = await count_admins_locked(db)
            if admins <= 1:
                raise CommandError("That's the last admin. Make someone else admin first.")
        if confirm:
            question = (
                f"Change {mask_email(user.email)} from {user.role.value} to {role.value}? [y/N] "
            )
            answer = await asyncio.to_thread(input, question)
            if answer.strip().lower() not in {"y", "yes"}:
                raise CommandError("Canceled. Nothing changed.")
        previous = user.role
        # Staff grant (authority) and users.role (display), together, audited in the database.
        await db.execute(
            text("SELECT unibridge_apply_staff_role(:user, :role, NULL)"),
            {"user": user.id, "role": role.value},
        )
        await db.refresh(user)
        details = {"previous_role": previous.value, "new_role": role.value, "via": "cli"}
        db.add(
            ModerationAction(
                moderator_id=None,
                moderator_role=CLI_ROLE,
                action=ModerationActionType.CHANGE_ROLE,
                target_type="user",
                target_id=user.id,
                target_user_id=user.id,
                reason=f"Role changed from {previous.value} to {role.value} (command line)",
                details=details,
            )
        )
        await record_audit(
            db,
            actor_id=None,
            actor_role=CLI_ROLE,
            action="user.role_changed",
            target_type="user",
            target_id=user.id,
            details=details,
        )
        await db.commit()
        return f"{mask_email(user.email)}: {previous.value} -> {role.value}."


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grant or revoke UniBridge staff roles.")
    parser.add_argument("--email", help="email of an existing, verified account")
    parser.add_argument(
        "--role",
        choices=[r.value for r in UserRole],
        default=UserRole.ADMIN.value,
        help="role to give (default: admin; 'user' revokes staff access)",
    )
    parser.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    parser.add_argument("--list", action="store_true", help="list current staff and exit")
    args = parser.parse_args(argv)
    try:
        if args.list:
            print("\n".join(await list_staff()) or "No staff accounts.")
            return 0
        if not args.email:
            parser.error("--email is required (or use --list)")
        print(await set_role(args.email, UserRole(args.role), confirm=not args.yes))
        return 0
    except CommandError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
