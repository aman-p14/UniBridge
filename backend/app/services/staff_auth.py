"""Staff passkey authentication (security plan, stage C).

The WebAuthn protocol is verified by Duo Labs' **py_webauthn** (challenge, origin, relying-party ID,
user presence and verification, signature, signature counter). This module adds no cryptography
of its own beyond attesting the *result* to the database.

Who can do what:

* **Challenges** come from the database (``unibridge_staff_challenge_open``): random, bound to the
  user and the purpose (and to the session for a step-up, the enrollment for an enrollment),
  single use, five minutes.
* After py_webauthn verifies a response, the staff service **attests** it: HMAC-SHA-256 over the
  challenge, the credential, the new signature count and the session or enrollment it opens,
  under ``STAFF_ATTESTATION_KEYS``. The database checks the attestation against its owner-only
  copy of the keys before it opens a session, records a step-up or stores a passkey. So a stolen
  *database* credential (public or staff) can't produce sessions, step-ups or passkeys; that needs
  the staff service's keys as well.
* **Enrollment** needs a one-time token from ``python -m app.scripts.staff_access enroll``, run as
  the migration identity after an out-of-band identity check.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidJSONStructure,
    InvalidRegistrationResponse,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.staff import StaffChallenge, StaffCredential, StaffGrant
from app.models.user import User

STAFF_ROLE = "unibridge_staff"
CHALLENGE_TIMEOUT_MS = 300_000


class StaffAuthError(AppError):
    """One deliberately vague answer for every failed ceremony (no account or passkey oracle)."""

    status_code = 401
    code = "staff_authentication_failed"
    message = "That passkey check didn't work. Try again."


# --- Keys and attestation ---------------------------------------------------------------------


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def parse_attestation_keys(raw: str | None) -> list[tuple[str, bytes]]:
    """``[(version, key)]``, first = current. Raises ValueError (never echoing a key)."""
    if not raw or not raw.strip():
        return []
    keys: list[tuple[str, bytes]] = []
    for item in raw.split(","):
        version, sep, encoded = item.strip().partition(":")
        if not sep or not version.startswith("v") or not version[1:].isdigit():
            raise ValueError("each key must look like v<number>:<base64url>")
        if any(version == seen for seen, _ in keys):
            raise ValueError("key versions must be unique")
        try:
            key = _b64decode(encoded.strip())
        except (binascii.Error, ValueError):
            raise ValueError(f"key {version} isn't base64url") from None
        if len(key) < 32:
            raise ValueError(f"key {version} must be at least 32 bytes")
        keys.append((version, key))
    return keys


def _current_key() -> tuple[str, bytes]:
    keys = parse_attestation_keys(get_settings().staff_attestation_keys)
    if not keys:
        raise StaffAuthError()  # not configured: no staff can sign in (fail closed)
    return keys[0]


def attest(purpose: str, *fields: str) -> tuple[str, str]:
    """``(key version, hex MAC)`` over the fields, as ``unibridge_staff_mac_ok`` recomputes it."""
    version, key = _current_key()
    message = "|".join((purpose, *fields)).encode()
    return version, hmac.new(key, message, hashlib.sha256).hexdigest()


async def install_attestation_keys(conn: AsyncConnection | AsyncSession) -> int:
    """Install the configured keys in the database (as the owner / migration identity)."""
    keys = parse_attestation_keys(get_settings().staff_attestation_keys)
    for version, key in keys:
        await conn.execute(
            text(
                "INSERT INTO staff_attestation_keys (version, key) VALUES (:v, :k) "
                "ON CONFLICT (version) DO UPDATE SET key = EXCLUDED.key, retired_at = NULL"
            ),
            {"v": version, "k": key},
        )
    return len(keys)


# --- Helpers -----------------------------------------------------------------------------------


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


async def as_staff_role(db: AsyncSession) -> None:
    """The staff service's login *is* unibridge_staff; shared-login development and tests switch
    to it here. Anywhere else (the public login) the database refuses."""
    if await db.scalar(text("SELECT current_user")) != STAFF_ROLE:
        await db.execute(text(f"SET LOCAL ROLE {STAFF_ROLE}"))


def _rp() -> tuple[str, list[str]]:
    settings = get_settings()
    return settings.staff_rp_id, list(settings.staff_origins)


async def _credentials(db: AsyncSession, user_id: uuid.UUID) -> list[StaffCredential]:
    return list(
        (
            await db.scalars(
                select(StaffCredential).where(
                    StaffCredential.user_id == user_id, StaffCredential.revoked_at.is_(None)
                )
            )
        ).all()
    )


async def _open_challenge(
    db: AsyncSession, purpose: str, user_id: uuid.UUID | None, secret_hash: str | None
) -> tuple[uuid.UUID, bytes, uuid.UUID]:
    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text(
                        "SELECT challenge_id, challenge, for_user "
                        "FROM unibridge_staff_challenge_open(:p, :u, :h)"
                    ),
                    {"p": purpose, "u": user_id, "h": secret_hash},
                )
            ).one()
    except DBAPIError:
        raise StaffAuthError() from None
    return row.challenge_id, bytes(row.challenge), row.for_user


async def _challenge(db: AsyncSession, challenge_id: uuid.UUID, purpose: str) -> StaffChallenge:
    challenge = await db.scalar(
        select(StaffChallenge).where(
            StaffChallenge.id == challenge_id,
            StaffChallenge.purpose == purpose,
            StaffChallenge.used_at.is_(None),
        )
    )
    if challenge is None:
        raise StaffAuthError()
    return challenge


def _raw_id(credential: dict[str, Any]) -> bytes:
    try:
        return base64url_to_bytes(str(credential.get("rawId") or credential.get("id")))
    except (binascii.Error, ValueError, TypeError):
        raise StaffAuthError() from None


async def _call(db: AsyncSession, sql: str, params: dict[str, Any]) -> Any:
    """Run a ceremony function; any refusal is the same vague failure."""
    try:
        async with db.begin_nested():
            return (await db.execute(text(sql), params)).scalar()
    except DBAPIError:
        raise StaffAuthError() from None


# --- Sign-in -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Options:
    challenge_id: uuid.UUID
    options: dict[str, Any]


async def sign_in_options(db: AsyncSession, email: str) -> Options:
    """Options for any address. Unknown or non-staff addresses get indistinguishable options
    whose challenge no database row knows, so they always fail at verification."""
    rp_id, _ = _rp()
    user = await db.scalar(select(User).where(User.email == email))
    grant = await db.get(StaffGrant, user.id) if user is not None else None
    passkeys = await _credentials(db, user.id) if grant and not grant.revoked_at else []
    if user is None or not passkeys:
        challenge_id, challenge = uuid.uuid4(), secrets.token_bytes(32)
    else:
        challenge_id, challenge, _ = await _open_challenge(db, "sign_in", user.id, None)
    options = generate_authentication_options(
        rp_id=rp_id,
        challenge=challenge,
        timeout=CHALLENGE_TIMEOUT_MS,
        allow_credentials=[PublicKeyCredentialDescriptor(id=c.credential_id) for c in passkeys],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return Options(challenge_id, json.loads(options_to_json(options)))


@dataclass(frozen=True)
class SignedIn:
    token: str
    csrf: str
    user_id: uuid.UUID


async def sign_in_verify(
    db: AsyncSession, challenge_id: uuid.UUID, credential: dict[str, Any]
) -> SignedIn:
    rp_id, origins = _rp()
    challenge = await _challenge(db, challenge_id, "sign_in")
    stored = await db.scalar(
        select(StaffCredential).where(
            StaffCredential.credential_id == _raw_id(credential),
            StaffCredential.revoked_at.is_(None),
        )
    )
    if stored is None or stored.user_id != challenge.user_id:
        raise StaffAuthError()
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge.challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            credential_public_key=stored.public_key,
            credential_current_sign_count=stored.sign_count,
            require_user_verification=True,
        )
    except (InvalidAuthenticationResponse, InvalidJSONStructure, ValueError, KeyError, TypeError):
        raise StaffAuthError() from None
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    token_hash, csrf_hash = sha256_hex(token), sha256_hex(csrf)
    version, mac = attest(
        "sign_in",
        str(challenge.id),
        stored.credential_id.hex(),
        str(verified.new_sign_count),
        token_hash,
        csrf_hash,
    )
    await _call(
        db,
        "SELECT unibridge_staff_sign_in(:c, :cred, :n, :t, :x, :v, :m)",
        {
            "c": challenge.id,
            "cred": stored.credential_id,
            "n": verified.new_sign_count,
            "t": token_hash,
            "x": csrf_hash,
            "v": version,
            "m": mac,
        },
    )
    return SignedIn(token, csrf, stored.user_id)


# --- Step-up -----------------------------------------------------------------------------------


async def step_up_options(db: AsyncSession, user_id: uuid.UUID, token: str) -> Options:
    rp_id, _ = _rp()
    challenge_id, challenge, _ = await _open_challenge(db, "step_up", None, sha256_hex(token))
    passkeys = await _credentials(db, user_id)
    options = generate_authentication_options(
        rp_id=rp_id,
        challenge=challenge,
        timeout=CHALLENGE_TIMEOUT_MS,
        allow_credentials=[PublicKeyCredentialDescriptor(id=c.credential_id) for c in passkeys],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return Options(challenge_id, json.loads(options_to_json(options)))


async def step_up_verify(
    db: AsyncSession, token: str, challenge_id: uuid.UUID, credential: dict[str, Any]
) -> None:
    rp_id, origins = _rp()
    challenge = await _challenge(db, challenge_id, "step_up")
    stored = await db.scalar(
        select(StaffCredential).where(
            StaffCredential.credential_id == _raw_id(credential),
            StaffCredential.revoked_at.is_(None),
        )
    )
    if stored is None or stored.user_id != challenge.user_id:
        raise StaffAuthError()
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge.challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            credential_public_key=stored.public_key,
            credential_current_sign_count=stored.sign_count,
            require_user_verification=True,
        )
    except (InvalidAuthenticationResponse, InvalidJSONStructure, ValueError, KeyError, TypeError):
        raise StaffAuthError() from None
    token_hash = sha256_hex(token)
    version, mac = attest(
        "step_up",
        str(challenge.id),
        stored.credential_id.hex(),
        str(verified.new_sign_count),
        token_hash,
    )
    await _call(
        db,
        "SELECT unibridge_staff_step_up(:c, :cred, :n, :t, :v, :m)",
        {
            "c": challenge.id,
            "cred": stored.credential_id,
            "n": verified.new_sign_count,
            "t": token_hash,
            "v": version,
            "m": mac,
        },
    )


# --- Enrollment --------------------------------------------------------------------------------


async def enroll_options(db: AsyncSession, enrollment_token: str) -> Options:
    rp_id, _ = _rp()
    challenge_id, challenge, user_id = await _open_challenge(
        db, "enroll", None, sha256_hex(enrollment_token)
    )
    user = await db.get(User, user_id)
    assert user is not None
    existing = await _credentials(db, user_id)
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name=get_settings().staff_rp_name,
        user_id=user_id.bytes,
        user_name=user.email,
        user_display_name=user.email,
        challenge=challenge,
        timeout=CHALLENGE_TIMEOUT_MS,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=c.credential_id) for c in existing],
    )
    return Options(challenge_id, json.loads(options_to_json(options)))


async def enroll_verify(
    db: AsyncSession,
    enrollment_token: str,
    challenge_id: uuid.UUID,
    credential: dict[str, Any],
    label: str | None,
) -> uuid.UUID:
    rp_id, origins = _rp()
    challenge = await _challenge(db, challenge_id, "enroll")
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=challenge.challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            require_user_verification=True,
        )
    except (InvalidRegistrationResponse, InvalidJSONStructure, ValueError, KeyError, TypeError):
        raise StaffAuthError() from None
    enrollment_hash = sha256_hex(enrollment_token)
    transports = ",".join(
        str(t) for t in (credential.get("response", {}) or {}).get("transports", []) or []
    )[:200]
    version, mac = attest(
        "enroll",
        str(challenge.id),
        verified.credential_id.hex(),
        str(verified.sign_count),
        enrollment_hash,
        hashlib.sha256(verified.credential_public_key).hexdigest(),
    )
    created = await _call(
        db,
        "SELECT unibridge_staff_credential_add(:e, :c, :cred, :pk, :n, :tr, :l, :v, :m)",
        {
            "e": enrollment_hash,
            "c": challenge.id,
            "cred": verified.credential_id,
            "pk": verified.credential_public_key,
            "n": verified.sign_count,
            "tr": transports or None,
            "l": (label or "").strip()[:80] or None,
            "v": version,
            "m": mac,
        },
    )
    return uuid.UUID(str(created))
