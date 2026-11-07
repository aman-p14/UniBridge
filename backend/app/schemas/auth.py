"""Request/response models for authentication, sessions and account management.

Passwords are never normalized or cleaned (that would change the secret); they only have
length limits. New passwords additionally go through ``app.core.passwords``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, StringConstraints, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from app.core.enums import UserRole, UserStatus
from app.core.passwords import password_problem
from app.schemas.common import APIModel, DisplayName
from app.schemas.membership import MembershipOut

MAX_EMAIL_LENGTH = 320
# Upper bound for passwords being *checked* (sign-in, confirmations). New passwords are bounded
# by PASSWORD_MAX_LENGTH through the policy.
MAX_PASSWORD_INPUT_LENGTH = 1024


def _account_email(value: str) -> str:
    """Strictly validate an address that will become an account's sign-in email."""
    try:
        result = validate_email(
            value.strip(),
            check_deliverability=False,
            allow_smtputf8=False,
            allow_quoted_local=False,
            allow_domain_literal=False,
            allow_display_name=False,
        )
    except EmailNotValidError as exc:
        raise PydanticCustomError("email", "Enter a valid email address.") from exc
    return (result.ascii_email or result.normalized).lower()


def _new_password_shape(value: str) -> str:
    """Email-independent policy checks (the email-based check needs the account address)."""
    problem = password_problem(value)
    if problem is not None:
        raise PydanticCustomError("password_policy", problem)
    return value


# A new account/sign-in address (strict syntax, lower-cased).
AccountEmail = Annotated[
    str,
    StringConstraints(min_length=3, max_length=MAX_EMAIL_LENGTH),
    AfterValidator(_account_email),
]
# An address typed to look an account up (sign-in, password reset): lenient, so accounts
# created under other rules (seeds, older validation) can still sign in.
LookupEmail = Annotated[
    str,
    StringConstraints(
        min_length=3, max_length=MAX_EMAIL_LENGTH, strip_whitespace=True, to_lower=True
    ),
]
PasswordInput = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_PASSWORD_INPUT_LENGTH)
]
NewPassword = Annotated[
    str,
    StringConstraints(min_length=1, max_length=MAX_PASSWORD_INPUT_LENGTH),
    AfterValidator(_new_password_shape),
]
# Opaque single-use token from an emailed link (unknown/garbage tokens → 400 invalid_token).
TokenInput = Annotated[str, StringConstraints(min_length=1, max_length=512, strip_whitespace=True)]


# --- Requests -------------------------------------------------------------------------------


class RegisterRequest(APIModel):
    # Field order matters: ``password`` is validated against the already-validated ``email``.
    email: AccountEmail
    password: PasswordInput
    display_name: DisplayName
    age_confirmed: Literal[True]
    terms_accepted: Literal[True]

    @field_validator("password")
    @classmethod
    def _password_policy(cls, value: str, info: ValidationInfo) -> str:
        problem = password_problem(value, email=info.data.get("email"))
        if problem is not None:
            raise PydanticCustomError("password_policy", problem)
        return value


class TokenRequest(APIModel):
    token: TokenInput


class LoginRequest(APIModel):
    email: LookupEmail
    password: PasswordInput


class ForgotPasswordRequest(APIModel):
    email: LookupEmail


class ResetPasswordRequest(APIModel):
    token: TokenInput
    password: NewPassword


class ChangePasswordRequest(APIModel):
    current_password: PasswordInput
    new_password: NewPassword


class ChangeEmailRequest(APIModel):
    password: PasswordInput
    new_email: AccountEmail


class PasswordConfirmation(APIModel):
    password: PasswordInput


class DeleteAccountRequest(APIModel):
    password: PasswordInput
    delete_content: bool = False


# --- Responses ------------------------------------------------------------------------------


class AcceptedResponse(APIModel):
    """Body of 202 responses. Identical whether or not an account exists (no enumeration)."""

    status: Literal["verification_sent", "already_verified", "reset_requested", "confirmation_sent"]


class Me(APIModel):
    """The signed-in user's own account view."""

    id: uuid.UUID
    email: str
    role: UserRole
    status: UserStatus
    email_verified: bool
    onboarding_completed: bool
    display_name: str
    is_demo: bool
    created_at: datetime
    active_membership_id: uuid.UUID | None = None
    memberships: list[MembershipOut] = []


class SessionOut(APIModel):
    id: uuid.UUID
    user_agent: str | None = None
    created_at: datetime
    last_seen_at: datetime
    current: bool = False
