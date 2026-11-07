"""Cryptographic helpers: password hashing (Argon2id), opaque tokens, HMAC digests.

Raw tokens are only ever sent to the user (cookie or email). The database stores SHA-256
hashes (for high-entropy tokens) or keyed HMACs (for low-entropy values such as 6-digit codes
and institutional email addresses).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings

_hash_semaphore: asyncio.Semaphore | None = None


def _hashing_slot() -> asyncio.Semaphore:
    """Bound concurrent Argon2 work (each hash allocates ~64 MiB) to avoid memory exhaustion."""
    global _hash_semaphore
    if _hash_semaphore is None:
        _hash_semaphore = asyncio.Semaphore(get_settings().password_hash_concurrency)
    return _hash_semaphore


@lru_cache
def _password_hasher() -> PasswordHasher:
    settings = get_settings()
    return PasswordHasher(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost,
        parallelism=settings.argon2_parallelism,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


async def hash_password(password: str) -> str:
    """Hash a password with Argon2id in a worker thread (hashing is deliberately slow)."""
    async with _hashing_slot():
        return await asyncio.to_thread(_password_hasher().hash, password)


async def verify_password(password_hash: str, password: str) -> tuple[bool, str | None]:
    """Verify a password. Returns ``(ok, new_hash)``; ``new_hash`` set if params changed."""

    def _verify() -> tuple[bool, str | None]:
        hasher = _password_hasher()
        try:
            hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False, None
        if hasher.check_needs_rehash(password_hash):
            return True, hasher.hash(password)
        return True, None

    async with _hashing_slot():
        return await asyncio.to_thread(_verify)


@lru_cache
def _dummy_hash() -> str:
    return _password_hasher().hash(secrets.token_urlsafe(16))


async def burn_password_check(password: str) -> None:
    """Spend the same time as a real verification so unknown emails can't be detected by timing."""
    await verify_password(_dummy_hash(), password)


def generate_token(nbytes: int = 32) -> str:
    """URL-safe random token (256 bits by default)."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """SHA-256 hex digest for storing high-entropy tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def keyed_digest(value: str, *, purpose: str) -> str:
    """HMAC-SHA256 keyed with SECRET_KEY and domain-separated by ``purpose``."""
    key = get_settings().secret_key.encode("utf-8")
    message = f"{purpose}:{value}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def generate_numeric_code(digits: int = 6) -> str:
    return f"{secrets.randbelow(10**digits):0{digits}d}"


def constant_time_equals(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


@lru_cache
def _fernet() -> Fernet:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"unibridge/outbox/v1").derive(
        get_settings().secret_key.encode("utf-8")
    )
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_text(value: str | None) -> str | None:
    """Encrypt data at rest (e.g. outbox email bodies that contain single-use links)."""
    if value is None:
        return None
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(token: str | None) -> str | None:
    if token is None:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return None
