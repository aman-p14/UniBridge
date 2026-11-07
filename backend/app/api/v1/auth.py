"""Authentication & account security endpoints (``/auth/*``).

Public endpoints answer identically whether or not an address is registered; outcomes are
delivered by email. Sign-in always issues a brand-new session (and revokes the one the
browser presented, if any).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentAuth, CurrentUser, DbSession
from app.core import rate_limit
from app.core.config import get_settings
from app.core.rate_limit import client_ip
from app.core.security import keyed_digest
from app.models.user import User
from app.schemas.auth import (
    AcceptedResponse,
    ChangeEmailRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    Me,
    PasswordConfirmation,
    RegisterRequest,
    ResetPasswordRequest,
    SessionOut,
    TokenRequest,
)
from app.services import auth as auth_service
from app.services.accounts import normalize_email
from app.services.sessions import (
    clear_auth_cookies,
    create_session,
    revoke_session,
    set_auth_cookies,
    set_csrf_cookie,
)

router = APIRouter(tags=["auth"])


def _email_digest(email: str) -> str:
    return keyed_digest(normalize_email(email), purpose="ratelimit")


def _no_content(*, clear_cookies: bool = False) -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    if clear_cookies:
        clear_auth_cookies(response)
    return response


async def _start_session(
    db: AsyncSession, request: Request, response: Response, user: User
) -> None:
    await auth_service.revoke_session_token(
        db, request.cookies.get(get_settings().session_cookie_name)
    )
    issued = await create_session(db, user, request.headers.get("user-agent"))
    set_auth_cookies(response, issued)


@router.post(
    "/auth/register",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Create an account",
)
async def register(body: RegisterRequest, request: Request, db: DbSession) -> AcceptedResponse:
    """Always 202 ``verification_sent``: a new address gets a verification link, a registered
    (or sanctioned) one an "already registered" email. No session is issued."""
    await rate_limit.check("register_ip", client_ip(request))
    await auth_service.register(
        db, email=body.email, password=body.password, display_name=body.display_name
    )
    await db.commit()
    return AcceptedResponse(status="verification_sent")


@router.post("/auth/verify-email", response_model=Me, summary="Confirm my email and sign in")
async def verify_email(
    body: TokenRequest, request: Request, response: Response, db: DbSession
) -> Me:
    """Consume a verification link (single use), mark the email verified and sign in."""
    await rate_limit.check("verify_email_ip", client_ip(request))
    user = await auth_service.verify_email_token(db, body.token)
    await db.commit()  # the link stays spent (and the address verified) even if sign-in fails
    auth_service.ensure_can_sign_in(user)
    await _start_session(db, request, response, user)
    await db.commit()
    return await auth_service.build_me(db, user)


@router.post(
    "/auth/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Resend the verification email",
)
async def resend_verification(db: DbSession, user: CurrentUser) -> AcceptedResponse:
    """Send a fresh verification link (earlier links stop working)."""
    await rate_limit.check("resend_verification_user", user.id)
    sent = await auth_service.resend_verification(db, user)
    await db.commit()
    return AcceptedResponse(status="verification_sent" if sent else "already_verified")


@router.post("/auth/login", response_model=Me, summary="Sign in")
async def login(body: LoginRequest, request: Request, response: Response, db: DbSession) -> Me:
    """Sign in with email and password; every sign-in creates a new session."""
    await rate_limit.check("login_ip", client_ip(request))
    await rate_limit.check("login_email", _email_digest(body.email))
    user = await auth_service.authenticate(db, body.email, body.password)
    await _start_session(db, request, response, user)
    await db.commit()
    return await auth_service.build_me(db, user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out")
async def logout(db: DbSession, ctx: CurrentAuth) -> Response:
    """Revoke the current session and clear the auth cookies."""
    await revoke_session(db, ctx.session.id)
    await db.commit()
    return _no_content(clear_cookies=True)


@router.get("/auth/me", response_model=Me, summary="Get my account")
async def me(response: Response, db: DbSession, ctx: CurrentAuth) -> Me:
    """The signed-in account, its memberships, and a refreshed CSRF cookie."""
    set_csrf_cookie(response, ctx.session.csrf_token)
    return await auth_service.build_me(db, ctx.user)


@router.post(
    "/auth/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Request a password reset email",
)
async def forgot_password(
    body: ForgotPasswordRequest, request: Request, db: DbSession
) -> AcceptedResponse:
    """Always 202: a reset link is emailed only if the account exists."""
    await rate_limit.check("forgot_password_ip", client_ip(request))
    await rate_limit.check("forgot_password_email", _email_digest(body.email))
    await auth_service.request_password_reset(db, body.email)
    await db.commit()
    return AcceptedResponse(status="reset_requested")


@router.post(
    "/auth/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Set a new password with a reset link",
)
async def reset_password(body: ResetPasswordRequest, request: Request, db: DbSession) -> Response:
    """Consume a reset link, set the password and sign out every session."""
    await rate_limit.check("reset_password_ip", client_ip(request))
    await auth_service.reset_password(db, body.token, body.password)
    await db.commit()
    return _no_content(clear_cookies=True)


@router.post(
    "/auth/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change my password",
)
async def change_password(body: ChangePasswordRequest, db: DbSession, ctx: CurrentAuth) -> Response:
    """Requires the current password; signs out all other sessions."""
    await rate_limit.check("change_password_user", ctx.user.id)
    await auth_service.change_password(
        db,
        ctx.user,
        current_session_id=ctx.session.id,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    await db.commit()
    return _no_content()


@router.post(
    "/auth/change-email",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Start changing my sign-in email",
)
async def change_email(
    body: ChangeEmailRequest, db: DbSession, user: CurrentUser
) -> AcceptedResponse:
    """Emails a confirmation link to the new address and a notice to the current one."""
    await rate_limit.check("change_email_user", user.id)
    await auth_service.request_email_change(
        db, user, password=body.password, new_email=body.new_email
    )
    await db.commit()
    return AcceptedResponse(status="confirmation_sent")


@router.post(
    "/auth/confirm-email-change",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Confirm my new sign-in email",
)
async def confirm_email_change(body: TokenRequest, request: Request, db: DbSession) -> Response:
    """Consume an email-change link and switch the account's address."""
    await rate_limit.check("confirm_email_change_ip", client_ip(request))
    await auth_service.confirm_email_change(db, body.token)
    await db.commit()
    return _no_content()


@router.post(
    "/auth/reauth",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Confirm my password for sensitive actions",
)
async def reauth(body: PasswordConfirmation, db: DbSession, ctx: CurrentAuth) -> Response:
    """Marks the current session as recently re-authenticated."""
    await rate_limit.check("reauth_user", ctx.user.id)
    await auth_service.reauthenticate(ctx.user, ctx.session, body.password)
    await db.commit()
    return _no_content()


@router.get("/auth/sessions", response_model=list[SessionOut], summary="List my active sessions")
async def list_sessions(db: DbSession, ctx: CurrentAuth) -> list[SessionOut]:
    """Live sessions of the signed-in account; ``current`` marks this browser's."""
    return await auth_service.list_sessions(db, ctx.user.id, ctx.session.id)


@router.delete(
    "/auth/sessions/{session_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out one of my sessions",
)
async def revoke_my_session(session_id: uuid.UUID, db: DbSession, ctx: CurrentAuth) -> Response:
    """Revoke one of your own sessions (404 for anyone else's)."""
    await auth_service.revoke_own_session(db, ctx.user.id, session_id)
    await db.commit()
    return _no_content(clear_cookies=session_id == ctx.session.id)
