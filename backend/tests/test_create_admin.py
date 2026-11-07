"""The ``create_admin`` CLI: the only way to grant the first admin."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.enums import ModerationActionType, UserRole
from app.models.safety import AuditLog, ModerationAction
from app.models.user import User
from app.scripts import create_admin
from tests.factories import create_user


class _NoEngine:
    async def dispose(self) -> None:
        return None


@pytest.fixture(autouse=True)
def _cli_in_test_transaction(
    connection: AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Run the CLI's sessions inside the per-test transaction (rolled back afterwards)."""

    def sessionmaker() -> object:
        return lambda: AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )

    monkeypatch.setattr(create_admin, "get_sessionmaker", sessionmaker)
    monkeypatch.setattr(create_admin, "get_engine", lambda: _NoEngine())
    yield


async def run(*argv: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    status = await create_admin.main(list(argv))
    out, err = capsys.readouterr()
    return status, out, err


async def test_promotes_an_existing_verified_account(
    db: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    user = await create_user(db, email="future.admin@example.com")
    await db.commit()
    status, out, err = await run("--email", "Future.Admin@example.com", "--yes", capsys=capsys)
    assert (status, err) == (0, "")
    assert "future.admin@example.com" not in out  # masked, and never a password or token
    assert "user -> admin" in out
    refreshed = await db.get(User, user.id, populate_existing=True)
    assert refreshed is not None and refreshed.role is UserRole.ADMIN
    [action] = (
        (
            await db.execute(
                select(ModerationAction).where(ModerationAction.target_user_id == user.id)
            )
        )
        .scalars()
        .all()
    )
    assert (action.action, action.moderator_id, action.moderator_role) == (
        ModerationActionType.CHANGE_ROLE,
        None,
        "cli",
    )
    [entry] = (
        (await db.execute(select(AuditLog).where(AuditLog.target_id == user.id))).scalars().all()
    )
    assert (entry.action, entry.actor_role) == ("user.role_changed", "cli")

    status, out, _ = await run("--list", capsys=capsys)
    assert status == 0 and "admin" in out and "future.admin@example.com" not in out


async def test_refusals(db: AsyncSession, capsys: pytest.CaptureFixture[str]) -> None:
    await create_user(db, email="unverified@example.com", verified=False)
    only_admin = await create_user(db, email="only.admin@example.com", role=UserRole.ADMIN)
    await db.commit()
    status, _, err = await run("--email", "nobody@example.com", "--yes", capsys=capsys)
    assert status == 1 and "Register it in the app first" in err
    status, _, err = await run("--email", "unverified@example.com", "--yes", capsys=capsys)
    assert status == 1 and "verified email" in err
    others = (await db.execute(select(User).where(User.role == UserRole.ADMIN))).scalars().all()
    assert [u.id for u in others] == [only_admin.id]
    status, _, err = await run(
        "--email", "only.admin@example.com", "--role", "user", "--yes", capsys=capsys
    )
    assert status == 1 and "last admin" in err
    assert (await db.get(User, only_admin.id, populate_existing=True)).role is UserRole.ADMIN  # type: ignore[union-attr]


async def test_asks_before_changing_anything(
    db: AsyncSession, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await create_user(db, email="careful@example.com")
    await db.commit()
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")
    status, _, err = await run(
        "--email", "careful@example.com", "--role", "moderator", capsys=capsys
    )
    assert status == 1 and "Canceled" in err
    assert (await db.get(User, user.id, populate_existing=True)).role is UserRole.USER  # type: ignore[union-attr]
    monkeypatch.setattr("builtins.input", lambda _prompt: "yes")
    status, out, _ = await run(
        "--email", "careful@example.com", "--role", "moderator", capsys=capsys
    )
    assert status == 0 and "user -> moderator" in out
