"""D4e sub-batch E: the staging email-configuration check. Offline: DNS answers are injected,
nothing is resolved, sent or logged in to. Fictional domains only."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import Settings
from app.scripts.check_email_config import Check, config_checks, dns_checks
from tests.test_config import SECURE

WEBHOOK = "hook-user-fictional-01:hook-password-fictional-0001"
STAGING: dict[str, Any] = {
    **SECURE,
    "environment": "staging",
    "email_provider": "postmark",
    "email_from": "UniBridge Staging <no-reply@mail-staging.example.org>",
    "smtp_username": "server-token-fictional",
    "smtp_password": "server-token-fictional",
    "email_webhook_credentials": WEBHOOK,
    "smtp_host": "smtp.postmarkapp.com",
    "smtp_port": 587,
    "email_provider_server_id": 1234567,
}


def levels(checks: list[Check]) -> dict[str, str]:
    return {c.name: c.level for c in checks}


def test_a_complete_staging_configuration_passes_without_printing_secrets() -> None:
    checks = config_checks(Settings(_env_file=None, **STAGING))
    assert [c for c in checks if c.level == "FAIL"] == []
    rendered = " ".join(f"{c.name} {c.detail}" for c in checks)
    for secret in ("hook-password-fictional-0001", "server-token-fictional", "t" * 40):
        assert secret not in rendered
    assert "versions v1" in rendered


@pytest.mark.parametrize(
    ("overrides", "failing"),
    [
        ({"email_from": "UniBridge <no-reply@example.org>"}, "sending subdomain"),
        ({"email_provider": "generic"}, "provider"),
        ({"smtp_password": None}, "smtp credentials"),
        # Deployed settings refuse this at startup; the check reports it anywhere.
        ({"email_provider_server_id": None, "environment": "development"}, "provider server id"),
        ({"smtp_port": 465}, "postmark smtp port"),
        ({"email_webhook_credentials": f"hook-user-fictional-01:{'s' * 22}"}, None),
    ],
)
def test_missing_pieces_fail(overrides: dict[str, Any], failing: str | None) -> None:
    config = Settings(_env_file=None, **{**STAGING, **overrides})
    found = levels(config_checks(config))
    if failing:
        assert found[failing] == "FAIL"


def test_webhook_credentials_must_differ_from_the_smtp_token() -> None:
    reused = Settings(
        _env_file=None,
        **{**STAGING, "smtp_password": "hook-password-fictional-0001"},
    )
    assert any(c.name == "webhook credentials" and c.level == "FAIL" for c in config_checks(reused))


def resolver(records: dict[tuple[str, str], list[str]]) -> Any:
    def resolve(name: str, record: str) -> list[str]:
        return records.get((name, record), [])

    return resolve


GOOD = {
    ("mail-staging.example.org", "TXT"): ["v=spf1 a mx include:spf.mtasv.net ~all"],
    ("pm1._domainkey.mail-staging.example.org", "TXT"): ["k=rsa; p=MIGfMA0GCSqGSIb3DQEBAQUAA4"],
    ("_dmarc.example.org", "TXT"): ["v=DMARC1; p=quarantine; rua=mailto:dmarc@example.org"],
    ("pm-bounces.mail-staging.example.org", "CNAME"): ["pm.mtasv.net"],
}


def test_dns_records_pass_when_complete() -> None:
    checks = dns_checks(
        "mail-staging.example.org",
        dkim_selector="pm1",
        return_path="pm-bounces.mail-staging.example.org",
        resolve=resolver(GOOD),
    )
    assert levels(checks) == {"SPF": "PASS", "DKIM": "PASS", "DMARC": "PASS", "Return-Path": "PASS"}


@pytest.mark.parametrize(
    ("change", "name", "level"),
    [
        ({("pm1._domainkey.mail-staging.example.org", "TXT"): []}, "DKIM", "FAIL"),
        ({("pm1._domainkey.mail-staging.example.org", "TXT"): ["k=rsa; p="]}, "DKIM", "FAIL"),
        ({("_dmarc.example.org", "TXT"): []}, "DMARC", "FAIL"),
        ({("_dmarc.example.org", "TXT"): ["v=DMARC1; p=none"]}, "DMARC", "WARN"),
        (
            {("pm-bounces.mail-staging.example.org", "CNAME"): ["elsewhere.example.net"]},
            "Return-Path",
            "FAIL",
        ),
        (
            {("mail-staging.example.org", "TXT"): ["v=spf1 -all", "v=spf1 include:x ~all"]},
            "SPF",
            "FAIL",
        ),
    ],
)
def test_dns_problems_are_reported(change: dict[Any, list[str]], name: str, level: str) -> None:
    checks = dns_checks(
        "mail-staging.example.org",
        dkim_selector="pm1",
        return_path="pm-bounces.mail-staging.example.org",
        resolve=resolver({**GOOD, **change}),
    )
    assert levels(checks)[name] == level


def test_dns_requires_a_selector_and_a_return_path_under_the_domain() -> None:
    checks = dns_checks(
        "mail-staging.example.org",
        dkim_selector=None,
        return_path="pm-bounces.other.example.net",
        resolve=resolver(GOOD),
    )
    found = [(c.name, c.level) for c in checks]
    assert ("DKIM", "FAIL") in found and ("Return-Path", "FAIL") in found


def test_a_dns_lookup_failure_fails_closed() -> None:
    def broken(name: str, record: str) -> list[str]:
        raise LookupError("Timeout")

    checks = dns_checks(
        "mail-staging.example.org", dkim_selector="pm1", return_path=None, resolve=broken
    )
    assert any(c.level == "FAIL" and "lookup failed" in c.detail for c in checks)
