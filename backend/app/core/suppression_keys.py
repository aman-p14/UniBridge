"""Versioned keys for suppression hashes (D4e-11): separate from SECRET_KEY (identity hashes).

``EMAIL_SUPPRESSION_KEYS`` = ``v2:<secret>,v1:<secret>`` (each 32+ characters); the first hashes
new suppressions, all are checked. Outside staging and production with none configured, a local
``v0`` key is derived from SECRET_KEY with a distinct label.
"""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

from app.core.config import get_settings

LOCAL_VERSION = "v0"


def parse_keys(raw: str | None) -> list[tuple[str, bytes]]:
    if not raw or not raw.strip():
        return []
    keys: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for item in raw.split(","):
        version, sep, secret = item.strip().partition(":")
        if not sep or not version.startswith("v") or not version[1:].isdigit():
            raise ValueError("each key must look like v<number>:<secret>")
        if version == LOCAL_VERSION or version in seen:
            raise ValueError("key versions must be unique and not v0")
        if len(secret) < 32:
            raise ValueError(f"key {version} must be at least 32 characters")
        seen.add(version)
        keys.append((version, secret.encode("utf-8")))
    return keys


@lru_cache
def keyring() -> tuple[tuple[str, bytes], ...]:
    settings = get_settings()
    keys = parse_keys(settings.email_suppression_keys)
    if keys:
        return tuple(keys)
    if settings.is_deployed:
        raise RuntimeError("no email suppression keys configured")
    local = hmac.new(
        settings.secret_key.encode("utf-8"), b"unibridge/email-suppression/v0", hashlib.sha256
    ).digest()
    return ((LOCAL_VERSION, local),)


def reset_keyring() -> None:
    keyring.cache_clear()


def canonical(address: str) -> str:
    """Suppression is per exact mailbox (as the provider sees it), case-insensitive."""
    return address.strip().lower()


def address_hash(address: str, version: str) -> str:
    for candidate, key in keyring():
        if candidate == version:
            return hmac.new(key, canonical(address).encode("utf-8"), hashlib.sha256).hexdigest()
    raise KeyError(version)


def all_hashes(address: str) -> list[tuple[str, str]]:
    """``[(version, hash)]`` for every configured key, current first."""
    return [(version, address_hash(address, version)) for version, _ in keyring()]
