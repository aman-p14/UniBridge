"""Staff passkey ceremonies (staff service only; security plan, stage C).

* ``POST /staff/sign-in/options`` then ``/staff/sign-in/verify``: a passkey sign-in opens a staff
  session (HttpOnly ``__Host-ub_staff`` cookie, SameSite=Strict, eight hours) with a readable
  CSRF cookie the staff pages echo in ``X-Staff-CSRF-Token``. Signing in counts as a step-up.
* ``POST /staff/step-up/options`` then ``/staff/step-up/verify``: a fresh passkey check for
  privileged actions (valid five minutes).
* ``POST /staff/enroll/options`` then ``/staff/enroll/verify``: adds a passkey with a one-time
  enrollment token from the CLI.
* ``GET /staff/me``, ``POST /staff/sign-out``, ``POST /staff/passkeys/{id}/revoke``.

Sign-in and enrollment have no session yet: the origin check (middleware) and WebAuthn's own
origin and relying-party checks apply. Every failure is the same 401.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request, Response, status
from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.api.dependencies import DbSession, ReauthRequiredError
from app.api.staff_dependencies import StaffRequestDep
from app.core import rate_limit
from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.rate_limit import client_ip
from app.models.staff import StaffCredential
from app.models.user import User
from app.schemas.common import APIModel
from app.services import staff_auth
from app.services.accounts import normalize_email
from app.services.email import mask_email

router = APIRouter(prefix="/staff", tags=["staff"])


class SignInStart(APIModel):
    email: str = Field(min_length=3, max_length=320)


class CeremonyOptions(APIModel):
    challenge_id: uuid.UUID
    options: dict[str, Any]


class CeremonyResult(APIModel):
    challenge_id: uuid.UUID
    credential: dict[str, Any]


class EnrollStart(APIModel):
    token: str = Field(min_length=20, max_length=200)


class EnrollFinish(CeremonyResult):
    token: str = Field(min_length=20, max_length=200)
    label: str | None = Field(default=None, max_length=80)


class StaffPasskey(APIModel):
    id: uuid.UUID
    label: str | None
    created_at: datetime
    last_used_at: datetime | None


class StaffMe(APIModel):
    user_id: uuid.UUID
    email: str
    role: str
    step_up_fresh: bool
    passkeys: list[StaffPasskey]


def _set_cookies(response: Response, signed: staff_auth.SignedIn) -> None:
    settings = get_settings()
    max_age = settings.staff_session_hours * 3600
    for name, value, http_only in (
        (settings.staff_session_cookie_name, signed.token, True),
        (settings.staff_csrf_cookie_name, signed.csrf, False),  # the staff pages echo it
    ):
        response.set_cookie(
            name,
            value,
            max_age=max_age,
            httponly=http_only,
            secure=settings.secure_cookies,
            samesite="strict",
            path="/",  # no Domain: required for the __Host- prefix
        )


def _clear_cookies(response: Response) -> None:
    settings = get_settings()
    for name in (settings.staff_session_cookie_name, settings.staff_csrf_cookie_name):
        response.delete_cookie(name, path="/", secure=settings.secure_cookies, samesite="strict")


async def _me(db: DbSession, staff: User, step_up: bool) -> StaffMe:
    passkeys = (
        await db.scalars(
            select(StaffCredential)
            .where(StaffCredential.user_id == staff.id, StaffCredential.revoked_at.is_(None))
            .order_by(StaffCredential.created_at)
        )
    ).all()
    return StaffMe(
        user_id=staff.id,
        email=mask_email(staff.email),
        role=staff.role.value,
        step_up_fresh=step_up,
        passkeys=[
            StaffPasskey(
                id=p.id, label=p.label, created_at=p.created_at, last_used_at=p.last_used_at
            )
            for p in passkeys
        ],
    )


@router.post("/sign-in/options", summary="Start a staff passkey sign-in")
async def sign_in_options(data: SignInStart, request: Request, db: DbSession) -> CeremonyOptions:
    await rate_limit.check("staff_sign_in_ip", client_ip(request))
    await staff_auth.as_staff_role(db)
    options = await staff_auth.sign_in_options(db, normalize_email(data.email))
    await db.commit()
    return CeremonyOptions(challenge_id=options.challenge_id, options=options.options)


@router.post("/sign-in/verify", summary="Finish a staff passkey sign-in")
async def sign_in_verify(
    data: CeremonyResult, request: Request, response: Response, db: DbSession
) -> StaffMe:
    await rate_limit.check("staff_sign_in_ip", client_ip(request))
    await staff_auth.as_staff_role(db)
    signed = await staff_auth.sign_in_verify(db, data.challenge_id, data.credential)
    await db.commit()
    _set_cookies(response, signed)
    await staff_auth.as_staff_role(db)
    staff = await db.get(User, signed.user_id)
    assert staff is not None
    return await _me(db, staff, step_up=True)


@router.post("/step-up/options", summary="Start a passkey step-up")
async def step_up_options(staff: StaffRequestDep, db: DbSession) -> CeremonyOptions:
    await rate_limit.check("staff_ceremony_user", staff.user.id)
    options = await staff_auth.step_up_options(db, staff.user.id, staff.token)
    await db.commit()
    return CeremonyOptions(challenge_id=options.challenge_id, options=options.options)


@router.post("/step-up/verify", summary="Finish a passkey step-up")
async def step_up_verify(data: CeremonyResult, staff: StaffRequestDep, db: DbSession) -> StaffMe:
    await rate_limit.check("staff_ceremony_user", staff.user.id)
    await staff_auth.step_up_verify(db, staff.token, data.challenge_id, data.credential)
    await db.commit()
    await staff_auth.as_staff_role(db)
    return await _me(db, staff.user, step_up=True)


@router.post("/enroll/options", summary="Start adding a staff passkey (one-time token)")
async def enroll_options(data: EnrollStart, request: Request, db: DbSession) -> CeremonyOptions:
    await rate_limit.check("staff_sign_in_ip", client_ip(request))
    await staff_auth.as_staff_role(db)
    options = await staff_auth.enroll_options(db, data.token)
    await db.commit()
    return CeremonyOptions(challenge_id=options.challenge_id, options=options.options)


@router.post(
    "/enroll/verify", status_code=status.HTTP_201_CREATED, summary="Finish adding a passkey"
)
async def enroll_verify(data: EnrollFinish, request: Request, db: DbSession) -> StaffPasskey:
    await rate_limit.check("staff_sign_in_ip", client_ip(request))
    await staff_auth.as_staff_role(db)
    created = await staff_auth.enroll_verify(
        db, data.token, data.challenge_id, data.credential, data.label
    )
    await db.commit()
    await staff_auth.as_staff_role(db)
    passkey = await db.get(StaffCredential, created)
    assert passkey is not None
    return StaffPasskey(
        id=passkey.id,
        label=passkey.label,
        created_at=passkey.created_at,
        last_used_at=passkey.last_used_at,
    )


@router.get("/me", summary="The signed-in staff member")
async def staff_me(staff: StaffRequestDep, db: DbSession) -> StaffMe:
    return await _me(db, staff.user, staff.step_up)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out of staff")
async def sign_out(staff: StaffRequestDep, response: Response, db: DbSession) -> Response:
    await db.execute(
        text("SELECT unibridge_staff_session_close(:h)"),
        {"h": staff_auth.sha256_hex(staff.token)},
    )
    await db.commit()
    _clear_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post(
    "/passkeys/{passkey_id:uuid}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a passkey (yours, or anyone's as an administrator; needs a fresh step-up)",
)
async def revoke_passkey(passkey_id: uuid.UUID, staff: StaffRequestDep, db: DbSession) -> Response:
    if not staff.step_up:
        raise ReauthRequiredError()
    if await db.get(StaffCredential, passkey_id) is None:
        raise NotFoundError("Passkey not found.")
    try:
        async with db.begin_nested():
            await db.execute(
                text("SELECT unibridge_staff_credential_revoke(:c)"), {"c": passkey_id}
            )
    except DBAPIError:
        raise ForbiddenError("You can't revoke that passkey.") from None
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
