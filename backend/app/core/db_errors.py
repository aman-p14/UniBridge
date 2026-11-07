"""Translate database constraint violations into stable API errors.

Wrap inserts that can race on a unique key in a SAVEPOINT so the request can continue:

    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError as exc:
        raise conflict_from_integrity_error(exc) from exc
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError, ConflictError

UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"

# constraint name -> (error code, user-facing message)
CONSTRAINT_ERRORS: dict[str, tuple[str, str]] = {
    "uq_users_email": ("email_taken", "An account with this email already exists."),
    "uq_users_email_canonical": ("email_taken", "An account with this email already exists."),
    "uq_university_memberships_user_id_university_id": (
        "membership_exists",
        "You already have an affiliation with this university.",
    ),
    "uq_university_memberships_one_primary": (
        "membership_conflict",
        "Your affiliations were changed at the same time. Refresh and try again.",
    ),
    "uq_university_memberships_university_id_verified_email_hash": (
        "institutional_email_in_use",
        "This university email can't be used for verification. Contact support if you think "
        "this is a mistake.",
    ),
    "uq_connection_requests_pending_pair": (
        "request_pending",
        "There's already a pending request between you and this member.",
    ),
    "uq_reports_open_per_reporter_target": (
        "report_already_open",
        "You've already reported this. Our moderators will review it.",
    ),
    "uq_courses_university_id_subject_number": ("course_exists", "This course already exists."),
    "uq_university_email_domains_domain": ("domain_exists", "This domain is already in use."),
}


def constraint_name(exc: IntegrityError) -> str | None:
    """Name of the violated constraint (asyncpg exposes it on the original exception)."""
    orig = getattr(exc, "orig", None)
    cause = getattr(orig, "__cause__", None)
    return getattr(cause, "constraint_name", None) or getattr(orig, "constraint_name", None)


def sqlstate(exc: IntegrityError) -> str | None:
    orig = getattr(exc, "orig", None)
    cause = getattr(orig, "__cause__", None)
    return getattr(cause, "sqlstate", None) or getattr(orig, "sqlstate", None)


def conflict_from_integrity_error(exc: IntegrityError) -> AppError:
    name = constraint_name(exc)
    if name and name in CONSTRAINT_ERRORS:
        code, message = CONSTRAINT_ERRORS[name]
        return ConflictError(message, code=code)
    return ConflictError()
