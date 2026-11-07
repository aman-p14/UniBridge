"""Slugs for catalog entries (skills, interests, majors, universities)."""

from __future__ import annotations

import re
import unicodedata

_REPLACEMENTS = (("++", "-plus-plus"), ("+", "-plus"), ("#", "-sharp"), ("&", "-and-"), (".", "-"))


def slugify(value: str, *, max_length: int = 60) -> str:
    """ASCII, lower-case, hyphen-separated. Keeps distinct names distinct ("C", "C++", "C#")."""
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    for old, new in _REPLACEMENTS:
        text = text.replace(old, new)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:max_length].strip("-") or "item"
