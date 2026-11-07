"""User-text hygiene: normalization, invisible/control character stripping, impersonation guards.

React escapes output, so this is not XSS defense; it prevents spoofing (bidi overrides,
zero-width characters, fake "verified" badges, staff impersonation) and header injection.
"""

from __future__ import annotations

import re
import unicodedata

# Bidi controls and zero-width characters used for spoofing (all category Cf).
_INVISIBLE = {
    *(chr(c) for c in range(0x202A, 0x202F)),  # LRE..RLO, PDF
    *(chr(c) for c in range(0x2066, 0x206A)),  # LRI..PDI
    *(chr(c) for c in range(0x200B, 0x2010)),  # ZWSP, ZWNJ, ZWJ, LRM, RLM
    "⁠",
    "﻿",
    "­",
}

# Glyphs that imitate verification or staff badges.
BADGE_GLYPHS = set("✓✔☑✅☑\U0001f6e1⭐☆★\U0001f4af")

# Tokens that may not appear in display names (after confusable folding).
RESERVED_NAME_TOKENS = frozenset(
    {
        "unibridge",
        "admin",
        "administrator",
        "moderator",
        "mod",
        "support",
        "official",
        "staff",
        "verified",
        "system",
    }
)
# Headlines may mention "support" or "staff" (e.g. a campus job), but never claim status.
RESERVED_HEADLINE_TOKENS = frozenset(
    {"unibridge", "admin", "administrator", "moderator", "official", "verified"}
)

_CONFUSABLES = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "!": "i",
        "|": "l",
        "3": "e",
        "4": "a",
        "@": "a",
        "5": "s",
        "$": "s",
        "7": "t",
        "8": "b",
    }
)
_MAX_COMBINING_RUN = 2


def clean_text(value: str) -> str:
    """NFC-normalize, drop control/invisible characters (keeping newlines and tabs), trim."""
    normalized = unicodedata.normalize("NFC", value)
    kept: list[str] = []
    combining_run = 0
    for ch in normalized:
        if ch in _INVISIBLE:
            continue
        if ch in "\n\t":
            kept.append(ch)
            combining_run = 0
            continue
        if not ch.isprintable():
            continue
        if unicodedata.combining(ch):
            combining_run += 1
            if combining_run > _MAX_COMBINING_RUN:  # "Zalgo" text
                continue
        else:
            combining_run = 0
        kept.append(ch)
    return "".join(kept).strip()


def clean_single_line(value: str) -> str:
    return " ".join(clean_text(value).split())


def _folded_tokens(value: str) -> list[str]:
    folded = unicodedata.normalize("NFKC", value).casefold().translate(_CONFUSABLES)
    return re.findall(r"[a-z]+", folded)


def check_identity_text(value: str, *, headline: bool = False) -> str:
    """Validate a display name or headline; raise ValueError with a user-facing message."""
    cleaned = clean_single_line(unicodedata.normalize("NFKC", value))
    if any(ch in BADGE_GLYPHS for ch in cleaned):
        raise ValueError("Badge-like symbols aren't allowed here.")
    reserved = RESERVED_HEADLINE_TOKENS if headline else RESERVED_NAME_TOKENS
    tokens = _folded_tokens(cleaned)
    if any(token in reserved for token in tokens) or "unibridge" in "".join(tokens):
        raise ValueError(
            "Please don't use words that suggest an official role or verification status."
        )
    return cleaned
