"""Password policy for *new* passwords (registration, reset, change).

Rules (NIST SP 800-63B style: length over composition rules):
* length between ``PASSWORD_MIN_LENGTH`` and ``PASSWORD_MAX_LENGTH``;
* not a single repeated character;
* not one of the most common passwords, nor one of them followed only by digits/symbols
  (``password2024!``);
* not equal to, or containing, the local part of the account email.

Sign-in never applies the policy, so passwords created under older rules keep working.
Messages are user-facing and never echo the password.
"""

from __future__ import annotations

import string

from fastapi import status

from app.core.config import get_settings
from app.core.exceptions import AppError

# Lower-case. Short entries also catch "<entry><digits/symbols>" variants (see above).
COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "123456",
        "123456789",
        "12345678",
        "1234567890",
        "12345",
        "1234567",
        "1234567891",
        "123123",
        "123321",
        "12341234",
        "0987654321",
        "987654321",
        "654321",
        "111111",
        "11111111",
        "1111111111",
        "000000",
        "555555",
        "666666",
        "7777777",
        "888888",
        "121212",
        "password",
        "passw0rd",
        "p@ssw0rd",
        "p@ssword",
        "password!",
        "qwerty",
        "qwertyui",
        "qwertyuiop",
        "qwer1234",
        "1234qwer",
        "123qwe",
        "qwe123",
        "q1w2e3r4t5",
        "1q2w3e",
        "1q2w3e4r",
        "1q2w3e4r5t",
        "1qaz2wsx",
        "1qazxsw2",
        "1qaz2wsx3edc",
        "!qaz2wsx",
        "zaq12wsx",
        "zaq1zaq1",
        "qazwsx",
        "asdfghjkl",
        "asdf1234",
        "zxcvbnm",
        "abc123",
        "123abc",
        "abcd1234",
        "a1b2c3d4",
        "a1b2c3d4e5",
        "aa123456",
        "a123456789",
        "123456789a",
        "abcdef",
        "abcdefg",
        "abcdefgh",
        "abcdefghij",
        "iloveyou",
        "admin",
        "administrator",
        "welcome",
        "letmein",
        "changeme",
        "login",
        "access",
        "secret",
        "master",
        "trustno1",
        "whatever",
        "freedom",
        "hello",
        "princess",
        "dragon",
        "monkey",
        "shadow",
        "sunshine",
        "superman",
        "batman",
        "starwars",
        "pokemon",
        "football",
        "baseball",
        "soccer",
        "hockey",
        "michael",
        "jordan23",
        "charlie",
        "ashley",
        "bailey",
        "thomas",
        "robert",
        "tigger",
        "buster",
        "ranger",
        "harley",
        "mustang",
        "hunter2",
        "killer",
        "ninja",
        "flower",
        "lovely",
        "loveme",
        "summer",
        "chocolate",
        "computer",
        "internet",
        "google",
        "samsung",
        "student",
        "college",
        "university",
        "unibridge",
    }
)

_TRAILING_NOISE = string.digits + string.punctuation + string.whitespace
# Local parts shorter than this are only rejected on exact match (a one-letter local part
# must not forbid every password containing that letter).
_MIN_LOCAL_PART_FOR_CONTAINS = 4


class PasswordPolicyError(AppError):
    """A new password failed the policy. Same envelope as a request validation error."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "validation_error"
    message = "Some fields are invalid."

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(
            details=[{"field": f"body.{field}", "message": reason, "type": "password_policy"}]
        )


def _email_local_part(email: str) -> str:
    return email.rpartition("@")[0].split("+", 1)[0].casefold()


def password_problem(password: str, *, email: str | None = None) -> str | None:
    """Return why ``password`` is unacceptable as a new password, or ``None`` if it is fine."""
    settings = get_settings()
    if len(password) < settings.password_min_length:
        return f"Use at least {settings.password_min_length} characters."
    if len(password) > settings.password_max_length:
        return f"Use at most {settings.password_max_length} characters."
    if len(set(password)) == 1:
        return "Don't use a single repeated character."
    lowered = password.casefold()
    if lowered in COMMON_PASSWORDS or lowered.rstrip(_TRAILING_NOISE) in COMMON_PASSWORDS:
        return "This password is too common. Choose something harder to guess."
    if email:
        local = _email_local_part(email)
        if local and (
            lowered == local or (len(local) >= _MIN_LOCAL_PART_FOR_CONTAINS and local in lowered)
        ):
            return "Don't base your password on your email address."
    return None


def check_new_password(password: str, *, email: str | None, field: str = "password") -> None:
    """Raise ``PasswordPolicyError`` (422, ``body.<field>``) if the policy rejects it."""
    problem = password_problem(password, email=email)
    if problem is not None:
        raise PasswordPolicyError(field, problem)
