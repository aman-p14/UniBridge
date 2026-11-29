"""University memberships: create, update (including the primary switch) and delete.

``university_id`` never changes after creation (verification evidence is tied to it). At most
one membership per user is primary (partial unique index); switching is two ordered UPDATEs in
one transaction: unset the others, then set the target.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import case, delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.db_errors import conflict_from_integrity_error
from app.core.enums import EXPERIENCED_RELATIONSHIPS
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.membership import UniversityMembership
from app.models.university import Major
from app.models.user import User
from app.schemas.membership import MembershipOut
from app.schemas.memberships import MembershipCreate, MembershipUpdate
from app.services.membership_reads import (
    membership_load_options,
    to_membership_out,
    verification_explanations,
)
from app.services.universities import UniversityNotFoundError, get_visible_university
from app.services.user_summaries import RELATIONSHIP_PRIORITY

MAX_MEMBERSHIPS_PER_USER = 25


class MembershipNotFoundError(NotFoundError):
    message = "This affiliation doesn't exist."


async def get_owned_membership(
    db: AsyncSession, user_id: uuid.UUID, membership_id: uuid.UUID, *, for_update: bool = False
) -> UniversityMembership:
    """The caller's membership, or 404 (another user's membership is indistinguishable)."""
    stmt = select(UniversityMembership).where(
        UniversityMembership.id == membership_id, UniversityMembership.user_id == user_id
    )
    if for_update:
        stmt = stmt.with_for_update()
    membership = await db.scalar(stmt)
    if membership is None:
        raise MembershipNotFoundError()
    return membership


async def get_membership_out(
    db: AsyncSession, user_id: uuid.UUID, membership_id: uuid.UUID
) -> MembershipOut:
    membership = await db.scalar(
        select(UniversityMembership)
        .where(UniversityMembership.id == membership_id, UniversityMembership.user_id == user_id)
        .options(*membership_load_options())
        .execution_options(populate_existing=True)
    )
    if membership is None:
        raise MembershipNotFoundError()
    now = datetime.now(UTC)
    explained = await verification_explanations(db, [membership], now)
    return to_membership_out(membership, now, explained.get(membership.id))


async def _validate_majors(db: AsyncSession, *major_ids: uuid.UUID | None) -> None:
    wanted = {major_id for major_id in major_ids if major_id is not None}
    if not wanted:
        return
    found = set((await db.execute(select(Major.id).where(Major.id.in_(wanted)))).scalars())
    if found != wanted:
        raise BadRequestError("Choose a major from the list.", code="invalid_major")


def _validate_years(start_year: int | None, graduation_year: int | None) -> None:
    if start_year is not None and graduation_year is not None and graduation_year < start_year:
        raise BadRequestError(
            "The graduation year can't be earlier than the start year.", code="invalid_years"
        )


async def _validate_transfer_source(
    db: AsyncSession, user_id: uuid.UUID, university_id: uuid.UUID, source_id: uuid.UUID
) -> None:
    if source_id == university_id:
        raise BadRequestError(
            "The university you transferred from must be a different one.",
            code="invalid_transfer",
        )
    try:
        await get_visible_university(db, source_id, user_id)
    except UniversityNotFoundError as exc:
        raise BadRequestError(
            "Choose the university you transferred from.", code="invalid_transfer"
        ) from exc


def _transfer_requires_flag() -> BadRequestError:
    return BadRequestError(
        "Mark this affiliation as a transfer to add the university you transferred from.",
        code="invalid_transfer",
    )


async def _switch_primary(db: AsyncSession, user_id: uuid.UUID, membership_id: uuid.UUID) -> None:
    """Make ``membership_id`` the only primary: unset the others first, then set it."""
    try:
        async with db.begin_nested():
            await db.execute(
                update(UniversityMembership)
                .where(
                    UniversityMembership.user_id == user_id,
                    UniversityMembership.is_primary.is_(True),
                    UniversityMembership.id != membership_id,
                )
                .values(is_primary=False)
                .execution_options(synchronize_session=False)
            )
            await db.execute(
                update(UniversityMembership)
                .where(
                    UniversityMembership.id == membership_id,
                    UniversityMembership.user_id == user_id,
                )
                .values(is_primary=True)
                .execution_options(synchronize_session=False)
            )
    except IntegrityError as exc:  # a concurrent switch won the partial unique index
        raise conflict_from_integrity_error(exc) from exc


async def create_membership(
    db: AsyncSession, user: User, payload: MembershipCreate
) -> MembershipOut:
    university = await get_visible_university(db, payload.university_id, user.id)
    await _validate_majors(db, payload.major_id, payload.minor_id)
    _validate_years(payload.start_year, payload.graduation_year)
    if payload.transferred_from_university_id is not None:
        if not payload.is_transfer:
            raise _transfer_requires_flag()
        await _validate_transfer_source(
            db, user.id, university.id, payload.transferred_from_university_id
        )

    total, primaries = (
        await db.execute(
            select(
                func.count(), func.count().filter(UniversityMembership.is_primary.is_(True))
            ).where(UniversityMembership.user_id == user.id)
        )
    ).one()
    if total >= MAX_MEMBERSHIPS_PER_USER:
        raise BadRequestError(
            "You've reached the maximum number of university affiliations. Remove one first.",
            code="membership_limit_reached",
        )
    make_primary = payload.is_primary is True or primaries == 0
    if make_primary and primaries:
        await db.execute(
            update(UniversityMembership)
            .where(
                UniversityMembership.user_id == user.id,
                UniversityMembership.is_primary.is_(True),
            )
            .values(is_primary=False)
            .execution_options(synchronize_session=False)
        )
    is_public = (
        payload.is_public
        if payload.is_public is not None
        else (payload.relationship in EXPERIENCED_RELATIONSHIPS and make_primary)
    )
    membership = UniversityMembership(
        user_id=user.id,
        university_id=university.id,
        relationship_type=payload.relationship,
        is_primary=make_primary,
        major_id=payload.major_id,
        minor_id=payload.minor_id,
        start_year=payload.start_year,
        graduation_year=payload.graduation_year,
        is_transfer=payload.is_transfer,
        transferred_from_university_id=payload.transferred_from_university_id,
        is_public=is_public,
    )
    try:
        async with db.begin_nested():
            db.add(membership)
            await db.flush()
    except IntegrityError as exc:
        # Duplicate (user, university) -> membership_exists; a racing first membership
        # -> membership_conflict. The request then rolls back, primary unset included.
        raise conflict_from_integrity_error(exc) from exc
    return await get_membership_out(db, user.id, membership.id)


async def update_membership(
    db: AsyncSession, user: User, membership_id: uuid.UUID, payload: MembershipUpdate
) -> MembershipOut:
    membership = await get_owned_membership(db, user.id, membership_id, for_update=True)
    fields = payload.model_fields_set

    if "relationship" in fields and payload.relationship is not None:
        # Verification evidence is kept: it proves the address, not the relationship.
        membership.relationship_type = payload.relationship
    if "major_id" in fields or "minor_id" in fields:
        await _validate_majors(
            db,
            payload.major_id if "major_id" in fields else None,
            payload.minor_id if "minor_id" in fields else None,
        )
        if "major_id" in fields:
            membership.major_id = payload.major_id
        if "minor_id" in fields:
            membership.minor_id = payload.minor_id
    if "start_year" in fields or "graduation_year" in fields:
        start = payload.start_year if "start_year" in fields else membership.start_year
        graduation = (
            payload.graduation_year if "graduation_year" in fields else membership.graduation_year
        )
        _validate_years(start, graduation)
        membership.start_year = start
        membership.graduation_year = graduation
    if "is_transfer" in fields or "transferred_from_university_id" in fields:
        is_transfer = (
            bool(payload.is_transfer) if "is_transfer" in fields else membership.is_transfer
        )
        source_given = "transferred_from_university_id" in fields
        source_id = (
            payload.transferred_from_university_id
            if source_given
            else membership.transferred_from_university_id
        )
        if not is_transfer:
            if source_given and source_id is not None:
                raise _transfer_requires_flag()
            source_id = None  # no longer a transfer: forget the previous university
        elif source_given and source_id is not None:
            await _validate_transfer_source(db, user.id, membership.university_id, source_id)
        membership.is_transfer = is_transfer
        membership.transferred_from_university_id = source_id
    if "is_public" in fields and payload.is_public is not None:
        membership.is_public = payload.is_public
    await db.flush()

    if "is_primary" in fields:
        if payload.is_primary and not membership.is_primary:
            await _switch_primary(db, user.id, membership.id)
        elif payload.is_primary is False and membership.is_primary:
            raise BadRequestError(
                "Choose another affiliation as your primary one instead.",
                code="primary_required",
            )
    return await get_membership_out(db, user.id, membership.id)


async def promote_best_primary(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Make the user's best remaining membership primary (enrolled > alumni > admitted >
    applied > prospective, then oldest) unless one is already primary."""
    priority = case(
        *(
            (UniversityMembership.relationship_type == relationship, rank)
            for relationship, rank in RELATIONSHIP_PRIORITY.items()
        ),
        else_=len(RELATIONSHIP_PRIORITY),
    )
    best = (
        select(UniversityMembership.id)
        .where(UniversityMembership.user_id == user_id)
        .order_by(priority, UniversityMembership.created_at, UniversityMembership.id)
        .limit(1)
        .scalar_subquery()
    )
    other = aliased(UniversityMembership)
    try:
        async with db.begin_nested():
            await db.execute(
                update(UniversityMembership)
                .where(
                    UniversityMembership.id == best,
                    ~exists().where(other.user_id == user_id, other.is_primary.is_(True)),
                )
                .values(is_primary=True)
                .execution_options(synchronize_session=False)
            )
    except IntegrityError:
        pass  # a concurrent request already made another membership primary


async def delete_membership(db: AsyncSession, user_id: uuid.UUID, membership_id: uuid.UUID) -> None:
    """Delete one of the caller's memberships. Pending verifications cascade, and an
    ``active_membership_id`` preference pointing at it is nulled by the database."""
    was_primary = await db.scalar(
        delete(UniversityMembership)
        .where(UniversityMembership.id == membership_id, UniversityMembership.user_id == user_id)
        .returning(UniversityMembership.is_primary)
        .execution_options(synchronize_session=False)
    )
    if was_primary is None:
        raise MembershipNotFoundError()
    if was_primary:
        await promote_best_primary(db, user_id)
