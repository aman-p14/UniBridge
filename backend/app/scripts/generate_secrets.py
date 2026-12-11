"""Generate a fresh, complete set of deployment secrets for one environment (staging or production).

    python -m app.scripts.generate_secrets > unibridge-staging.secrets.env

Then copy each value into the host's secret store and delete the file.

Prints ``NAME=value`` lines (with comments saying which processes need each) to standard output
and nothing else: no file is written, nothing is logged. Every value comes from ``secrets`` and is
checked with the same parser the application uses, so a deployment never starts with a
malformed key. Run it once per environment; never reuse a set across environments.

The database passwords are for the login roles ``backend/db/roles.sql`` creates; set each with
``ALTER ROLE <role> PASSWORD '...'`` (or ``\\password <role>`` in psql) from the provider's
administrator connection.
"""

from __future__ import annotations

import base64
import secrets
import sys

from app.core import envelope, suppression_keys
from app.core.config import parse_webhook_credentials
from app.services.staff_auth import parse_attestation_keys

DATABASE_LOGIN_ROLES = (
    "unibridge_migrator",
    "unibridge_app",
    "unibridge_staff",
    "unibridge_mailer",
    "unibridge_maintenance",
)


def _b64url(nbytes: int) -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(nbytes)).decode("ascii").rstrip("=")


def generate() -> list[tuple[str, str, str]]:
    """``[(name, value, who needs it)]``, every value validated like the application reads it."""
    values = {
        "SECRET_KEY": secrets.token_urlsafe(48),
        "PROXY_SHARED_SECRET": secrets.token_urlsafe(48),
        "EMAIL_ENCRYPTION_KEYS": f"v1:{_b64url(32)}",
        "EMAIL_SUPPRESSION_KEYS": f"v1:{secrets.token_urlsafe(48)}",
        "STAFF_ATTESTATION_KEYS": f"v1:{_b64url(32)}",
        "EMAIL_WEBHOOK_CREDENTIALS": f"{secrets.token_urlsafe(18)}:{secrets.token_urlsafe(36)}",
    }
    # Fail here, not at the deployment's first start.
    assert len(values["SECRET_KEY"]) >= 32 and len(values["PROXY_SHARED_SECRET"]) >= 32
    envelope.parse_keys(values["EMAIL_ENCRYPTION_KEYS"])
    suppression_keys.parse_keys(values["EMAIL_SUPPRESSION_KEYS"])
    parse_attestation_keys(values["STAFF_ATTESTATION_KEYS"])
    parse_webhook_credentials(values["EMAIL_WEBHOOK_CREDENTIALS"])
    every_api_process = "public API, staff API and email worker (the same value on each)"
    rows = [
        ("SECRET_KEY", values["SECRET_KEY"], every_api_process),
        (
            "PROXY_SHARED_SECRET",
            values["PROXY_SHARED_SECRET"],
            "public and staff APIs; the web tier's API_PROXY_SECRET is the same value",
        ),
        ("EMAIL_ENCRYPTION_KEYS", values["EMAIL_ENCRYPTION_KEYS"], every_api_process),
        ("EMAIL_SUPPRESSION_KEYS", values["EMAIL_SUPPRESSION_KEYS"], every_api_process),
        (
            "STAFF_ATTESTATION_KEYS",
            values["STAFF_ATTESTATION_KEYS"],
            "staff API only; install it with `python -m app.scripts.staff_access keys`",
        ),
        (
            "EMAIL_WEBHOOK_CREDENTIALS",
            values["EMAIL_WEBHOOK_CREDENTIALS"],
            "public API with EMAIL_PROVIDER=postmark; the same user:password in Postmark's webhook",
        ),
    ]
    rows.append(
        (
            "STAGING_ACCESS_CREDENTIALS",
            f"staging:{secrets.token_urlsafe(24)}",
            "web tier on STAGING only (the sign-in prompt before the whole site); never production",
        )
    )
    for role in DATABASE_LOGIN_ROLES:
        rows.append(
            (
                f"{role.upper()}_PASSWORD",
                secrets.token_urlsafe(32),
                f"database password of {role}; goes into that process's connection URL only",
            )
        )
    return rows


def main() -> int:
    print("# UniBridge deployment secrets. Store in the host's secret manager, then delete.")
    print("# Never commit, paste into tickets or reuse across environments.")
    for name, value, who in generate():
        print(f"\n# {who}\n{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
