"""Memberships: create/update/delete, primary switching, immutability and validation."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import MembershipRelationship
from app.models.membership import UniversityMembership
from app.models.university import University
from app.models.user import UserPreferences
from app.services import memberships as memberships_service
from tests.factories import (
    arranged_by_owner,
    create_major,
    create_membership,
    create_university,
    create_user,
)
from tests.helpers_universities import API, ClientFactory, create_utd, reload_membership


async def add(client: httpx.AsyncClient, university: University, **fields: Any) -> httpx.Response:
    payload = {"university_id": str(university.id), "relationship": "enrolled", **fields}
    return await client.post(f"{API}/memberships", json=payload)


async def patch(client: httpx.AsyncClient, membership_id: Any, **fields: Any) -> httpx.Response:
    return await client.patch(f"{API}/memberships/{membership_id}", json=fields)


async def primary_ids(db: AsyncSession, user_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await db.execute(
        select(UniversityMembership.id).where(
            UniversityMembership.user_id == user_id, UniversityMembership.is_primary.is_(True)
        )
    )
    return list(rows.scalars())


async def test_requires_authentication(db: AsyncSession, client: httpx.AsyncClient) -> None:
    uni = await create_utd(db)
    await db.commit()
    assert (await client.get(f"{API}/memberships")).status_code == 401
    assert (await add(client, uni)).status_code == 401
    assert (await patch(client, uuid.uuid4(), is_public=True)).status_code == 401
    assert (await client.delete(f"{API}/memberships/{uuid.uuid4()}")).status_code == 401


async def test_first_membership_is_primary_and_defaults_visibility(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    rice = await create_university(db, name="Rice University")
    tamu = await create_university(db, name="Texas A&M University")
    cs = await create_major(db, "Computer Science")
    user = await create_user(db)
    client = await make_client(user)

    response = await add(client, utd, major_id=str(cs.id), start_year=2023, graduation_year=2027)
    assert response.status_code == 201, response.text
    first = response.json()
    assert first["is_primary"] is True
    assert first["is_public"] is True  # enrolled + primary
    assert first["verification_status"] == "unverified"
    assert first["university"]["slug"] == "ut-dallas"
    assert first["major"]["id"] == str(cs.id)
    assert (first["start_year"], first["graduation_year"]) == (2023, 2027)

    second = (await add(client, rice, relationship="prospective")).json()
    assert second["is_primary"] is False
    assert second["is_public"] is False  # pre-enrollment interest stays private
    third = (await add(client, tamu, relationship="admitted", is_public=True)).json()
    assert third["is_public"] is True  # explicit choice wins

    listed = (await client.get(f"{API}/memberships")).json()
    assert [m["id"] for m in listed] == [first["id"], third["id"], second["id"]]


async def test_prospective_first_membership_is_primary_but_private(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    client = await make_client(await create_user(db))
    body = (await add(client, uni, relationship="prospective", is_primary=False)).json()
    assert body["is_primary"] is True  # the first membership is always primary
    assert body["is_public"] is False


async def test_primary_switching_including_back_to_an_older_membership(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    rice = await create_university(db, name="Rice University")
    user = await create_user(db)
    client = await make_client(user)

    older = (await add(client, utd)).json()
    newer = (await add(client, rice, relationship="admitted", is_primary=True)).json()
    assert newer["is_primary"] is True
    assert newer["is_public"] is False  # admitted: private by default even when primary
    assert await primary_ids(db, user.id) == [uuid.UUID(newer["id"])]

    response = await patch(client, older["id"], is_primary=True)
    assert response.status_code == 200
    assert response.json()["is_primary"] is True
    assert await primary_ids(db, user.id) == [uuid.UUID(older["id"])]

    response = await patch(client, newer["id"], is_primary=True)
    assert response.json()["is_primary"] is True
    assert await primary_ids(db, user.id) == [uuid.UUID(newer["id"])]
    # Setting an already-primary membership primary again is a no-op.
    assert (await patch(client, newer["id"], is_primary=True)).status_code == 200
    assert await primary_ids(db, user.id) == [uuid.UUID(newer["id"])]

    response = await patch(client, newer["id"], is_primary=False)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "primary_required"
    assert (await patch(client, older["id"], is_primary=False)).status_code == 200
    assert await primary_ids(db, user.id) == [uuid.UUID(newer["id"])]


async def test_duplicate_membership_is_a_conflict(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    rice = await create_university(db, name="Rice University")
    user = await create_user(db)
    client = await make_client(user)
    assert (await add(client, uni)).status_code == 201
    primary = (await add(client, rice, is_primary=True)).json()
    response = await add(client, uni, relationship="alumni", is_primary=True)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "membership_exists"
    # The failed request rolled back entirely: the primary didn't move.
    assert await primary_ids(db, user.id) == [uuid.UUID(primary["id"])]


async def test_create_validation(db: AsyncSession, make_client: ClientFactory) -> None:
    uni = await create_utd(db)
    someone = await create_user(db)
    pending = await create_university(db, name="Someone's Suggestion")
    async with arranged_by_owner(db):  # directory data (stage C)
        pending.is_active = False
        pending.created_by_id = someone.id
    client = await make_client(await create_user(db))

    response = await add(client, uni, major_id=str(uuid.uuid4()))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_major"
    response = await add(client, uni, minor_id=str(uuid.uuid4()))
    assert response.json()["error"]["code"] == "invalid_major"
    response = await add(client, uni, start_year=2024, graduation_year=2020)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_years"
    for bad in (
        {"graduation_year": 1949},
        {"start_year": 2101},
        {"relationship": "student"},
        {"is_public": "maybe"},
    ):
        response = await add(client, uni, **bad)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "validation_error"
    response = await client.post(f"{API}/memberships", json={"relationship": "enrolled"})
    assert response.status_code == 422

    response = await client.post(
        f"{API}/memberships", json={"university_id": str(uuid.uuid4()), "relationship": "enrolled"}
    )
    assert response.status_code == 404
    assert (await add(client, pending)).status_code == 404  # someone else's pending suggestion
    assert (await client.get(f"{API}/memberships")).json() == []


async def test_transfer_fields(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    college = await create_university(db, name="Collin College")
    client = await make_client(await create_user(db))

    for fields in (
        {"transferred_from_university_id": str(college.id)},  # needs is_transfer
        {"is_transfer": True, "transferred_from_university_id": str(utd.id)},  # same university
        {"is_transfer": True, "transferred_from_university_id": str(uuid.uuid4())},
    ):
        response = await add(client, utd, **fields)
        assert response.status_code == 400, fields
        assert response.json()["error"]["code"] == "invalid_transfer"

    response = await add(
        client, utd, is_transfer=True, transferred_from_university_id=str(college.id)
    )
    assert response.status_code == 201
    body = response.json()
    assert body["is_transfer"] is True
    assert body["transferred_from"]["id"] == str(college.id)

    response = await patch(client, body["id"], is_transfer=False)
    assert response.json()["is_transfer"] is False
    assert response.json()["transferred_from"] is None
    response = await patch(client, body["id"], transferred_from_university_id=str(college.id))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_transfer"
    response = await patch(
        client, body["id"], is_transfer=True, transferred_from_university_id=str(college.id)
    )
    assert response.json()["transferred_from"]["id"] == str(college.id)


async def test_patch_updates_fields_and_university_is_immutable(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    rice = await create_university(db, name="Rice University")
    cs = await create_major(db, "Computer Science")
    math = await create_major(db, "Mathematics")
    client = await make_client(await create_user(db))
    created = (await add(client, utd, start_year=2020)).json()

    response = await patch(client, created["id"], university_id=str(rice.id))
    assert response.status_code == 422
    assert "university_id" in response.json()["error"]["details"][0]["field"]
    row = await reload_membership(db, uuid.UUID(created["id"]))
    assert row is not None and row.university_id == utd.id

    response = await patch(
        client,
        created["id"],
        relationship="alumni",
        major_id=str(cs.id),
        minor_id=str(math.id),
        graduation_year=2024,
        is_public=False,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["relationship"] == "alumni"
    assert body["major"]["id"] == str(cs.id) and body["minor"]["id"] == str(math.id)
    assert (body["start_year"], body["graduation_year"]) == (2020, 2024)
    assert body["is_public"] is False
    assert body["university"]["id"] == str(utd.id)

    body = (await patch(client, created["id"], major_id=None, start_year=None)).json()
    assert body["major"] is None and body["minor"]["id"] == str(math.id)
    assert body["start_year"] is None

    response = await patch(client, created["id"], graduation_year=2019, start_year=2021)
    assert response.json()["error"]["code"] == "invalid_years"
    for bad in ({"relationship": None}, {"is_public": None}, {"is_primary": None}):
        assert (await patch(client, created["id"], **bad)).status_code == 422, bad
    response = await patch(client, created["id"], major_id=str(uuid.uuid4()))
    assert response.json()["error"]["code"] == "invalid_major"


async def test_relationship_change_keeps_verification_evidence(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    user = await create_user(db)
    membership = await create_membership(
        db, user, uni, verified=True, verified_domain="utdallas.edu"
    )
    verified_at = membership.verified_at
    client = await make_client(user)

    body = (await patch(client, membership.id, relationship="alumni")).json()
    assert body["relationship"] == "alumni"
    assert body["verification_status"] == "verified"
    assert body["verified_domain"] == "utdallas.edu"
    row = await reload_membership(db, membership.id)
    assert row is not None and row.verified_at == verified_at


async def test_other_users_memberships_are_not_found(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    uni = await create_utd(db)
    owner = await create_user(db)
    membership = await create_membership(db, owner, uni)
    intruder = await make_client(await create_user(db))

    response = await patch(intruder, membership.id, relationship="alumni")
    assert response.status_code == 404
    assert (await intruder.delete(f"{API}/memberships/{membership.id}")).status_code == 404
    assert (await intruder.get(f"{API}/memberships")).json() == []
    row = await reload_membership(db, membership.id)
    assert row is not None and row.relationship_type is MembershipRelationship.ENROLLED


async def test_delete_promotes_the_best_remaining_membership(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    primary = await create_membership(
        db, user, await create_utd(db), relationship=MembershipRelationship.ADMITTED
    )
    prospective = await create_membership(
        db,
        user,
        await create_university(db),
        relationship=MembershipRelationship.PROSPECTIVE,
        is_primary=False,
    )
    alumni = await create_membership(
        db,
        user,
        await create_university(db),
        relationship=MembershipRelationship.ALUMNI,
        is_primary=False,
    )
    client = await make_client(user)

    assert (await client.delete(f"{API}/memberships/{primary.id}")).status_code == 204
    assert await primary_ids(db, user.id) == [alumni.id]  # alumni outranks prospective
    assert (await client.delete(f"{API}/memberships/{prospective.id}")).status_code == 204
    assert await primary_ids(db, user.id) == [alumni.id]
    assert (await client.delete(f"{API}/memberships/{alumni.id}")).status_code == 204
    assert (await client.get(f"{API}/memberships")).json() == []
    assert (await client.delete(f"{API}/memberships/{alumni.id}")).status_code == 404


async def test_delete_clears_active_membership_preference(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    user = await create_user(db)
    membership = await create_membership(db, user, await create_utd(db))
    prefs = await db.get(UserPreferences, user.id)
    assert prefs is not None
    prefs.active_membership_id = membership.id
    await db.flush()
    client = await make_client(user)

    assert (await client.delete(f"{API}/memberships/{membership.id}")).status_code == 204
    active = await db.scalar(
        select(UserPreferences.active_membership_id).where(UserPreferences.user_id == user.id)
    )
    assert active is None


async def test_membership_limit(
    db: AsyncSession, make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(memberships_service, "MAX_MEMBERSHIPS_PER_USER", 1)
    client = await make_client(await create_user(db))
    assert (await add(client, await create_utd(db))).status_code == 201
    response = await add(client, await create_university(db))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "membership_limit_reached"
