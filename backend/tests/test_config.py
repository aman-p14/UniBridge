"""Production refuses insecure configuration at startup (design notes D39)."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import INSECURE_DEV_SECRET, Settings

SECURE: dict[str, Any] = {
    "environment": "production",
    "secret_key": "s" * 48,
    "proxy_shared_secret": "p" * 48,
    "allowed_hosts": "api.example.org",
    "cors_origins": "https://app.example.org",
    "email_backend": "smtp",
    "enable_dev_endpoints": False,
    "email_retain_sent_bodies": False,
    "cookie_secure": None,
    "enable_api_docs": None,
    "frontend_url": "https://app.example.org",
    "support_email": "support@example.org",
    "smtp_starttls": True,
    "email_from": "UniBridge <no-reply@example.org>",
    # Fictional test-only keys (D4e): 32 bytes of 0x01 and a 40-character secret.
    "email_encryption_keys": "v1:AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE",
    "email_suppression_keys": "v1:" + "t" * 40,
    # The test environment sets the staff signing key and DATABASE_ROLE; a deployed public
    # service holds neither (stages C, D), and runs its email worker as its own service.
    "staff_attestation_keys": None,
    "database_role": None,
    "run_email_worker": False,
}


def settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **{**SECURE, **overrides})


def test_a_secure_production_configuration_starts_with_safe_defaults() -> None:
    config = settings()
    assert config.is_production
    assert config.secure_cookies
    assert config.session_cookie_name == "__Host-ub_session"
    assert config.csrf_cookie_name == "__Host-ub_csrf"
    assert not config.dev_endpoints_enabled
    assert not config.retain_sent_email_bodies
    assert not config.api_docs_enabled  # interactive docs are off unless explicitly enabled
    assert settings(enable_api_docs=True).api_docs_enabled
    assert settings(smtp_starttls=False, smtp_ssl=True).is_production  # implicit TLS is fine


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        ({"secret_key": INSECURE_DEV_SECRET}, "SECRET_KEY"),
        ({"secret_key": "short"}, "SECRET_KEY"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"enable_dev_endpoints": True}, "ENABLE_DEV_ENDPOINTS"),
        ({"email_retain_sent_bodies": True}, "EMAIL_RETAIN_SENT_BODIES"),
        ({"email_backend": "console"}, "EMAIL_BACKEND"),
        ({"email_backend": "none"}, "EMAIL_BACKEND"),
        ({"allowed_hosts": "*"}, "ALLOWED_HOSTS"),
        ({"proxy_shared_secret": None}, "PROXY_SHARED_SECRET"),
        ({"proxy_shared_secret": "too-short"}, "PROXY_SHARED_SECRET"),
        ({"cors_origins": "https://*.example.org"}, "CORS_ORIGINS"),
        ({"frontend_url": "http://localhost:3000"}, "FRONTEND_URL"),
        ({"support_email": "support@unibridge.example"}, "SUPPORT_EMAIL"),
        ({"smtp_starttls": False, "smtp_ssl": False}, "SMTP_STARTTLS"),
        ({"email_from": "UniBridge <no-reply@unibridge.local>"}, "EMAIL_FROM"),
    ],
)
def test_production_refuses_each_insecure_setting(override: dict[str, Any], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        settings(**override)


def test_development_keeps_local_conveniences() -> None:
    config = Settings(
        _env_file=None, environment="development", enable_dev_endpoints=True, enable_api_docs=None
    )
    assert config.api_docs_enabled
    assert config.dev_endpoints_enabled
    assert not config.secure_cookies
    assert config.session_cookie_name == "ub_session"


def test_the_api_servers_never_take_the_peer_from_x_forwarded_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hosts may set FORWARDED_ALLOW_IPS=* (Render's Python default); the client address comes
    only from the proxy's X-UB-Client-IP with the shared secret."""
    import app.__main__ as entry

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **kw: calls.append(kw))
    entry.main([])
    entry.main(["--service", "staff"])
    assert [call["proxy_headers"] for call in calls] == [False, False]
