"""Members asking UniBridge to review their school's email domain (D4c-1, D4c-4).

* The member must have the institution among their affiliations (selected or claimed; verified
  or not). A request grants nothing: no badge, count, filter or community access.
* Only a normalized domain is accepted. Anything containing ``@`` is refused before it is
  processed, so a full address can't reach storage, logs or audit records.
* The response is identical whether the domain is new, already requested, under review,
  approved, rejected or revoked (members can't probe review state). Recording it reuses
  ``domains.request_domain`` (candidate + proposed link, never trusted, deduplicated per member)
  inside a savepoint; if that refuses for any state-dependent reason, the answer is still the same.
* Malformed, consumer-provider and public-suffix domains get one generic 400. That reveals no
  review state: the blocklist is public knowledge.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError, BadRequestError, NotFoundError
from app.core.logging import get_request_id
from app.models.membership import UniversityMembership
from app.models.user import User
from app.services import domains

logger = logging.getLogger(__name__)


class DomainNotRequestableError(BadRequestError):
    code = "domain_not_requestable"
    message = (
        "Enter your school's email domain, like college.edu. Personal email providers can't be "
        "reviewed."
    )


class MembershipRequiredError(NotFoundError):
    code = "membership_required"
    message = "Add this school to your affiliations first."


def requestable_domain(raw: str) -> str:
    """The normalized domain, or the generic refusal. Never logs or echoes the input."""
    if "@" in raw:
        raise DomainNotRequestableError()
    try:
        name = domains.normalize_domain(raw)
    except AppError:
        raise DomainNotRequestableError() from None
    if domains.blocked_reason(name) is not None:
        raise DomainNotRequestableError()
    return name


async def submit(db: AsyncSession, user: User, university_id: uuid.UUID, raw: str) -> None:
    has_membership = await db.scalar(
        select(UniversityMembership.id).where(
            UniversityMembership.user_id == user.id,
            UniversityMembership.university_id == university_id,
        )
    )
    if has_membership is None:
        raise MembershipRequiredError()
    name = requestable_domain(raw)
    try:
        async with db.begin_nested():
            await domains.request_domain(db, user, university_id, name)
    except (AppError, IntegrityError) as exc:
        # Same answer to the member. Logged without the domain or the member.
        logger.info(
            "domain_review_request_not_recorded",
            extra={"request_id": get_request_id(), "reason": type(exc).__name__},
        )
