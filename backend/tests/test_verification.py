"""Institutional email verification: strict domain matching, code attempts, link tokens,
supersession, ownership and the cross-account address conflict."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_errors import CONSTRAINT_ERRORS
from app.core.enums import NotificationType, UserRole, UserStatus, VerificationMethod
from app.models.domains import EmailDomainInstitution
from app.models.membership import UniversityMembership, VerificationRequest
from app.models.notification import EmailOutbox, Notification
from app.models.safety import AuditLog, SanctionedIdentifier
from app.models.university import University
from app.models.user import User
from app.services import staff_context
from app.services.email import mask_email
from app.services.identity import normalize_institutional_email
from tests.factories import (
    arranged_by_owner,
    create_membership,
    create_university,
    create_user,
    set_status,
)
from tests.helpers_universities import (
    API,
    ClientFactory,
    attempts_used,
    create_utd,
    only_verification_email,
    reload_membership,
    wrong_code,
)

UTD_NAME = "The University of Texas at Dallas"
IN_USE_MESSAGE = CONSTRAINT_ERRORS["uq_university_memberships_university_id_verified_email_hash"][1]


async def start(client: httpx.AsyncClient, membership: Any, email: str) -> httpx.Response:
    membership_id = getattr(membership, "id", membership)
    return await client.post(
        f"{API}/memberships/{membership_id}/verify-email", json={"email": email}
    )


async def confirm(client: httpx.AsyncClient, **payload: Any) -> httpx.Response:
    return await client.post(f"{API}/verifications/confirm", json=payload)


async def member(
    db: AsyncSession, make_client: ClientFactory, university: University, **user_kwargs: Any
) -> tuple[User, UniversityMembership, httpx.AsyncClient]:
    user = await create_user(db, **user_kwargs)
    membership = await create_membership(db, user, university)
    return user, membership, await make_client(user)


async def request_row(db: AsyncSession, verification_id: str) -> VerificationRequest:
    row = await db.scalar(
        select(VerificationRequest)
        .where(VerificationRequest.id == uuid.UUID(verification_id))
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


async def verification_email_count(db: AsyncSession) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(EmailOutbox)
            .where(EmailOutbox.category == "membership_verification")
        )
        or 0
    )


# --- Requesting a code ----------------------------------------------------------------------


async def test_code_verification_success(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    user, membership, client = await member(db, make_client, utd)

    response = await start(client, membership, "  NetID123@UTDallas.edu ")
    assert response.status_code == 201, response.text
    started = response.json()
    assert started["masked_email"] == mask_email("netid123@utdallas.edu")
    assert "netid123" not in started["masked_email"]
    _, code = await only_verification_email(db, "netid123@utdallas.edu")
    pending = await request_row(db, started["verification_id"])
    assert pending.email_domain == "utdallas.edu"
    # Stage D1: nothing the public role can read holds the code, token or attempts.
    assert not {"code_hash", "token_hash", "attempts"} & set(VerificationRequest.__table__.c.keys())

    response = await confirm(client, verification_id=started["verification_id"], code=code)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(membership.id)
    assert body["verification_status"] == "verified"
    assert body["verified_domain"] == "utdallas.edu"
    assert body["verification_expires_at"] is not None

    row = await reload_membership(db, membership.id)
    assert row is not None
    assert row.verification_method is VerificationMethod.INSTITUTIONAL_EMAIL
    assert row.verified_email_hash == (
        normalize_institutional_email("netid123@utdallas.edu").identity_hash
    )
    pending = await request_row(db, started["verification_id"])
    assert pending.verified_at is not None
    assert await attempts_used(db, started["verification_id"]) is None  # counter removed

    notification = await db.scalar(select(Notification).where(Notification.user_id == user.id))
    assert notification is not None
    assert notification.type is NotificationType.VERIFICATION_COMPLETED
    assert notification.entity_id == membership.id
    assert notification.data == {"membership_id": str(membership.id), "university_id": str(utd.id)}
    audit = await db.scalar(select(AuditLog).where(AuditLog.action == "membership.verified"))
    assert audit is not None and audit.target_id == membership.id
    assert "netid" not in str(audit.details)


async def test_spoofed_domains_are_rejected(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)

    for email in ("x@evilutdallas.edu", "x@utdallas.edu.evil.com", "x@cs.utdallas.edu"):
        response = await start(client, membership, email)
        assert response.status_code == 400, email
        error = response.json()["error"]
        assert error["code"] == "domain_not_accepted"
        assert UTD_NAME in error["message"]
        assert "evil" not in error["message"]
    assert await verification_email_count(db) == 0


async def test_malformed_addresses_are_rejected(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)

    for email in (
        "UT Dallas <x@utdallas.edu>",  # display-name form
        "jöhn@utdallas.edu",  # non-ASCII local part
        '"x y"@utdallas.edu',  # quoted local part
        "x@[127.0.0.1]",  # domain literal
    ):
        response = await start(client, membership, email)
        assert response.status_code == 400, email
        assert response.json()["error"]["code"] == "invalid_email"
    assert await verification_email_count(db) == 0
    assert (await start(client, membership, "x" * 321)).status_code == 422


async def test_subdomains_only_when_allowed(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db, allow_subdomains=True)
    _, membership, client = await member(db, make_client, utd)

    response = await start(client, membership, "student@mail.utdallas.edu")
    assert response.status_code == 201
    _, code = await only_verification_email(db, "student@mail.utdallas.edu")
    response = await confirm(client, verification_id=response.json()["verification_id"], code=code)
    assert response.status_code == 200
    assert response.json()["verified_domain"] == "mail.utdallas.edu"


async def test_start_guards(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    _, unverified_membership, unverified = await member(db, make_client, utd, verified=False)
    restricted_user, restricted_membership, restricted = await member(db, make_client, utd)
    await set_status(db, restricted_user, UserStatus.RESTRICTED)
    _, owned, intruder = await member(db, make_client, await create_university(db))
    _, victim_membership, _ = await member(db, make_client, utd)
    await db.commit()

    response = await start(unverified, unverified_membership, "a@utdallas.edu")
    assert response.json()["error"]["code"] == "email_not_verified"
    response = await start(restricted, restricted_membership, "b@utdallas.edu")
    assert response.json()["error"]["code"] == "account_restricted"
    assert (await start(intruder, victim_membership, "c@utdallas.edu")).status_code == 404
    assert (await start(intruder, uuid.uuid4(), "c@utdallas.edu")).status_code == 404
    assert (await start(await make_client(), owned, "d@utdallas.edu")).status_code == 401
    assert await verification_email_count(db) == 0


async def test_requests_are_rate_limited_per_address(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    for _ in range(3):
        assert (await start(client, membership, "same@utdallas.edu")).status_code == 201
    # "+tags" are the same mailbox.
    response = await start(client, membership, "same+again@utdallas.edu")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert (await start(client, membership, "other@utdallas.edu")).status_code == 201


# --- Confirming -----------------------------------------------------------------------------


async def test_wrong_codes_count_and_exhaust_attempts(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    started = (await start(client, membership, "guess@utdallas.edu")).json()
    verification_id = started["verification_id"]
    _, code = await only_verification_email(db, "guess@utdallas.edu")

    for attempt in range(1, 6):
        response = await confirm(client, verification_id=verification_id, code=wrong_code(code))
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["code"] == "invalid_code"
        assert error["details"] == {"attempts_remaining": 5 - attempt}
        # The attempt counts even though the request failed (and was rolled back).
        assert await attempts_used(db, verification_id) == attempt

    response = await confirm(client, verification_id=verification_id, code=code)
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "too_many_attempts"
    assert await attempts_used(db, verification_id) == 6  # refused, still counted
    row = await reload_membership(db, membership.id)
    assert row is not None and row.verified_at is None


async def test_link_token_success_and_single_use(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    started = (await start(client, membership, "linker@utdallas.edu")).json()
    token, _ = await only_verification_email(db, "linker@utdallas.edu")

    response = await confirm(client, token=token)
    assert response.status_code == 200, response.text
    assert response.json()["verification_status"] == "verified"
    assert (await request_row(db, started["verification_id"])).verified_at is not None

    response = await confirm(client, token=token)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_token"


async def test_another_users_verification_is_not_found(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, owner = await member(db, make_client, utd)
    _, _, intruder = await member(db, make_client, utd)
    started = (await start(owner, membership, "owner@utdallas.edu")).json()
    token, code = await only_verification_email(db, "owner@utdallas.edu")

    response = await confirm(intruder, verification_id=started["verification_id"], code=code)
    assert response.status_code == 404
    assert (await confirm(intruder, token=token)).status_code == 404
    assert await attempts_used(db, started["verification_id"]) == 0
    # Still usable by its owner.
    response = await confirm(owner, verification_id=started["verification_id"], code=code)
    assert response.status_code == 200


async def test_superseded_requests_are_rejected(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    first = (await start(client, membership, "first@utdallas.edu")).json()
    second = (await start(client, membership, "second@utdallas.edu")).json()
    first_token, first_code = await only_verification_email(db, "first@utdallas.edu")
    _, second_code = await only_verification_email(db, "second@utdallas.edu")
    assert (await request_row(db, first["verification_id"])).superseded_at is not None

    response = await confirm(client, verification_id=first["verification_id"], code=first_code)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_token"
    assert (await confirm(client, token=first_token)).json()["error"]["code"] == "invalid_token"

    response = await confirm(client, verification_id=second["verification_id"], code=second_code)
    assert response.status_code == 200
    row = await reload_membership(db, membership.id)
    assert row is not None
    assert row.verified_email_hash == (
        normalize_institutional_email("second@utdallas.edu").identity_hash
    )


async def test_expired_requests_are_rejected(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    started = (await start(client, membership, "late@utdallas.edu")).json()
    token, code = await only_verification_email(db, "late@utdallas.edu")
    async with arranged_by_owner(db):  # requests are read-only to the public role
        await db.execute(
            update(VerificationRequest)
            .where(VerificationRequest.id == uuid.UUID(started["verification_id"]))
            .values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )
    await db.commit()

    response = await confirm(client, verification_id=started["verification_id"], code=code)
    assert response.json()["error"]["code"] == "invalid_token"
    assert (await confirm(client, token=token)).json()["error"]["code"] == "invalid_token"


async def test_same_address_on_a_second_account_conflicts_at_confirm(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, first_membership, first = await member(db, make_client, utd)
    _, second_membership, second = await member(db, make_client, utd)

    started = (await start(first, first_membership, "shared@utdallas.edu")).json()
    _, code = await only_verification_email(db, "shared@utdallas.edu")
    response = await confirm(first, verification_id=started["verification_id"], code=code)
    assert response.status_code == 200

    # Requesting is allowed and the code is still sent (no account-existence oracle).
    response = await start(second, second_membership, "Shared+alt@utdallas.edu")
    assert response.status_code == 201
    started = response.json()
    _, code = await only_verification_email(db, "shared+alt@utdallas.edu")

    response = await confirm(second, verification_id=started["verification_id"], code=code)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "institutional_email_in_use"
    assert error["message"] == IN_USE_MESSAGE
    row = await reload_membership(db, second_membership.id)
    assert row is not None and row.verified_at is None
    assert (await request_row(db, started["verification_id"])).verified_at is None


async def test_sanctioned_address_is_rejected(db: AsyncSession, make_client: ClientFactory) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    db.add(
        SanctionedIdentifier(
            kind="institutional_email",
            identifier_hmac=normalize_institutional_email("banned@utdallas.edu").identity_hash,
            reason_code="ban_evasion",
        )
    )
    await db.commit()

    started = (await start(client, membership, "banned@utdallas.edu")).json()
    token, _ = await only_verification_email(db, "banned@utdallas.edu")
    response = await confirm(client, token=token)
    assert response.status_code == 409
    error = response.json()["error"]
    assert (error["code"], error["message"]) == ("institutional_email_in_use", IN_USE_MESSAGE)
    assert (await request_row(db, started["verification_id"])).verified_at is None


async def test_domain_must_still_be_accepted_at_confirm(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    await start(client, membership, "moving@utdallas.edu")
    token, _ = await only_verification_email(db, "moving@utdallas.edu")
    # The association ends (removed, an administrator's decision) between start and confirm.
    await staff_context.begin(db, await create_user(db, role=UserRole.ADMIN))
    await db.execute(
        update(EmailDomainInstitution)
        .where(EmailDomainInstitution.university_id == utd.id)
        .values(status="removed", ended_at=func.now(), status_reason="moved")
    )
    await db.commit()

    response = await confirm(client, token=token)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "domain_not_accepted"


async def test_deleting_the_membership_invalidates_its_requests(
    db: AsyncSession, make_client: ClientFactory
) -> None:
    utd = await create_utd(db)
    _, membership, client = await member(db, make_client, utd)
    started = (await start(client, membership, "gone@utdallas.edu")).json()
    token, code = await only_verification_email(db, "gone@utdallas.edu")
    assert (await client.delete(f"{API}/memberships/{membership.id}")).status_code == 204

    response = await confirm(client, verification_id=started["verification_id"], code=code)
    assert response.status_code == 404
    assert (await confirm(client, token=token)).json()["error"]["code"] == "invalid_token"


async def test_confirm_validation_and_auth(db: AsyncSession, make_client: ClientFactory) -> None:
    client = await make_client(await create_user(db))
    some_id = str(uuid.uuid4())
    for payload in (
        {},
        {"verification_id": some_id},
        {"code": "123456"},
        {"verification_id": some_id, "code": "12345"},
        {"verification_id": some_id, "code": "abcdef"},
        {"token": "x" * 43, "verification_id": some_id, "code": "123456"},
        {"token": "has spaces and !!" * 3},
    ):
        response = await confirm(client, **payload)
        assert response.status_code == 422, payload
    # Codes may be typed with spaces.
    response = await confirm(client, verification_id=some_id, code="123 456")
    assert response.status_code == 404
    response = await confirm(client, token="A" * 43)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_token"
    assert (await confirm(await make_client(), token="A" * 43)).status_code == 401
