"""Authenticated, versioned encryption for outbox fields (D4e-3).

* AES-256-GCM with a random 96-bit nonce per value. The associated data binds each ciphertext to
  its row and field (``email_outbox:<id>:<field>``), so values can't be swapped between rows or
  fields without failing authentication.
* Keys come from ``EMAIL_ENCRYPTION_KEYS`` (deployment secret, never the database):
  ``v2:<base64url 32 bytes>,v1:<...>``. The first encrypts; every listed key decrypts. Rotation:
  add the new key first, let ``reencrypt_outbox`` move pending rows to it, then remove the old
  one (the launch gate refuses removal while rows still use it).
* Outside staging and production, with no keys configured, a local key (``v0``) is derived from
  SECRET_KEY so development and tests work without setup. Deployed settings refuse that.
* Format: ``enc1:<version>:<nonce b64url>:<ciphertext b64url>``. Older rows may hold a Fernet
  token (subject and bodies before D4e) or, for the recipient, plain text: both are still read so
  queued mail survives the upgrade, and the maintenance job re-encrypts them.
* Failures raise ``EnvelopeError`` (unknown key version, tampering, malformed input); the error
  text never contains the value.
"""

from __future__ import annotations

import base64
import binascii
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings

PREFIX = "enc1"
LOCAL_VERSION = "v0"


class EnvelopeError(Exception):
    """A value couldn't be decrypted (never includes the value)."""


def _b64decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def parse_keys(raw: str | None) -> list[tuple[str, bytes]]:
    """``[(version, 32-byte key), ...]``, first = current. Raises ValueError on malformed input."""
    if not raw or not raw.strip():
        return []
    keys: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for item in raw.split(","):
        version, sep, encoded = item.strip().partition(":")
        if not sep or not version.startswith("v") or not version[1:].isdigit():
            raise ValueError("each key must look like v<number>:<base64url>")
        if version == LOCAL_VERSION or version in seen:
            raise ValueError("key versions must be unique and not v0")
        try:
            key = _b64decode(encoded.strip())
        except (binascii.Error, ValueError):
            raise ValueError(f"key {version} isn't base64url") from None
        if len(key) != 32:
            raise ValueError(f"key {version} must be 32 bytes")
        seen.add(version)
        keys.append((version, key))
    return keys


@lru_cache
def _keyring() -> tuple[tuple[str, bytes], ...]:
    settings = get_settings()
    keys = parse_keys(settings.email_encryption_keys)
    if keys:
        return tuple(keys)
    if settings.is_deployed:  # settings validation refuses this; never fall back silently
        raise EnvelopeError("no email encryption keys configured")
    local = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"unibridge/outbox-envelope/v0"
    ).derive(settings.secret_key.encode("utf-8"))
    return ((LOCAL_VERSION, local),)


def reset_keyring() -> None:
    """For tests that change the configured keys."""
    _keyring.cache_clear()


def current_version() -> str:
    return _keyring()[0][0]


def active_versions() -> list[str]:
    return [version for version, _ in _keyring()]


def _key(version: str) -> bytes:
    for candidate, key in _keyring():
        if candidate == version:
            return key
    raise EnvelopeError(f"unknown key version {version}")


def aad(row_id: object, field: str) -> bytes:
    return f"email_outbox:{row_id}:{field}".encode()


def encrypt(value: str, *, associated: bytes) -> str:
    version, key = _keyring()[0]
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, value.encode("utf-8"), associated)
    return f"{PREFIX}:{version}:{_b64encode(nonce)}:{_b64encode(ciphertext)}"


def is_envelope(token: str | None) -> bool:
    return bool(token) and token.startswith(f"{PREFIX}:")  # type: ignore[union-attr]


def version_of(token: str) -> str | None:
    if not is_envelope(token):
        return None
    return token.split(":", 3)[1]


def decrypt(token: str, *, associated: bytes) -> str:
    parts = token.split(":")
    if len(parts) != 4 or parts[0] != PREFIX:
        raise EnvelopeError("malformed value")
    _, version, nonce, ciphertext = parts
    try:
        plain = AESGCM(_key(version)).decrypt(_b64decode(nonce), _b64decode(ciphertext), associated)
    except (InvalidTag, binascii.Error, ValueError):
        raise EnvelopeError("value failed authentication") from None
    return plain.decode("utf-8")
