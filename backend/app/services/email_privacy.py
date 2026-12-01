"""Small, dependency-free privacy helpers for email delivery code."""

from __future__ import annotations


def mask_address(address: str | None) -> str:
    """``j…@school.edu``: enough to recognize your own address, never the whole of it."""
    if not address or "@" not in address:
        return "(none)"
    local, domain = address.rsplit("@", 1)
    return f"{local[:1]}…@{domain}"
