"""``python -m app.scripts.generate_secrets``: a complete set of deployment secrets that the
production configuration accepts as it is, fresh on every run."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.scripts import generate_secrets


def test_every_value_is_fresh_and_distinct() -> None:
    first = generate_secrets.generate()
    second = generate_secrets.generate()
    first_values = [value for _, value, _ in first]
    assert len(set(first_values)) == len(first_values)  # no secret reused for two purposes
    assert not set(first_values) & {value for _, value, _ in second}
    names = [name for name, _, _ in first]
    for role in generate_secrets.DATABASE_LOGIN_ROLES:
        assert f"{role.upper()}_PASSWORD" in names


@pytest.mark.parametrize("service", ["public", "staff", "worker"])
def test_a_deployment_starts_with_the_generated_secrets(service: str) -> None:
    secrets = {name: value for name, value, _ in generate_secrets.generate()}
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="production",
        service=service,
        enable_dev_endpoints=False,  # the test environment turns these on
        database_role=None,
        secret_key=secrets["SECRET_KEY"],
        proxy_shared_secret=secrets["PROXY_SHARED_SECRET"],
        email_encryption_keys=secrets["EMAIL_ENCRYPTION_KEYS"],
        email_suppression_keys=secrets["EMAIL_SUPPRESSION_KEYS"],
        email_provider="postmark",
        email_provider_server_id=1,
        email_webhook_credentials=secrets["EMAIL_WEBHOOK_CREDENTIALS"],
        staff_attestation_keys=secrets["STAFF_ATTESTATION_KEYS"] if service == "staff" else None,
        mailer_database_url="postgresql+asyncpg://m:p@db/u" if service == "worker" else None,
        run_email_worker=False,
        email_backend="smtp",
        smtp_starttls=True,
        email_from="UniBridge <no-reply@unibridge.org>",
        support_email="support@unibridge.org",
        frontend_url="https://unibridge.org",
        cors_origins=["https://unibridge.org"],
        allowed_hosts=["unibridge-api"],
        staff_origins=["https://unibridge.org"],
        staff_rp_id="unibridge.org",
    )
    assert settings.is_production


def test_it_prints_names_and_values_only_to_standard_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert generate_secrets.main() == 0
    out, err = capsys.readouterr()
    assert err == ""
    lines = [line for line in out.splitlines() if line and not line.startswith("#")]
    assert [line.split("=", 1)[0] for line in lines] == [
        name for name, _, _ in generate_secrets.generate()
    ]
