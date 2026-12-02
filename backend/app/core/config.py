"""Application settings, loaded from environment variables (and an optional `.env` file).

Four environments are supported: ``development`` (default), ``test``, ``staging`` and
``production``. Staging and production are *deployed* environments: both refuse to start with
insecure defaults (see ``_validate_production``) and both refuse demo data
(``app.services.production_data``).
"""

from __future__ import annotations

import os
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


INSECURE_DEV_SECRET = "dev-insecure-secret-change-me"  # noqa: S105 - development default only


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True
    )

    # --- Application -------------------------------------------------------------------
    app_name: str = "UniBridge"
    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    log_json: bool = True
    # Interactive docs (/docs, /redoc, /openapi.json). Default: on, except in production.
    enable_api_docs: bool | None = None
    # Mounts /api/v1/dev/* (read the outbox locally / in E2E). Only honored in dev/test.
    enable_dev_endpoints: bool = False

    # --- Database -------------------------------------------------------------------------
    database_url: str = "postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge"
    # Security plan, stage A. Deployed: DATABASE_URL logs in as unibridge_app (public API,
    # worker) or unibridge_staff (staff service), and MIGRATION_DATABASE_URL as
    # unibridge_migrator (migrations and the staff-grant CLI only). Shared-login development and
    # tests instead set DATABASE_ROLE, and each transaction starts with SET LOCAL ROLE to it.
    migration_database_url: str | None = None
    database_role: Literal["unibridge_app", "unibridge_staff"] | None = None
    # Stage D1: the email worker's delivery connection logs in as unibridge_mailer, the only role
    # that receives verification codes. Deployed: required by the worker, refused anywhere else.
    mailer_database_url: str | None = None
    test_database_url: str = (
        "postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_test"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_echo: bool = False

    # --- HTTP / proxy ------------------------------------------------------------------------
    frontend_url: str = "http://localhost:3000"  # emailed links are built ONLY from this
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    allowed_hosts: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["*"])
    # Shared secret the Next.js proxy sends (X-UB-Proxy-Secret) with the real client IP
    # (X-UB-Client-IP). Without a matching secret the socket peer address is used.
    proxy_shared_secret: str | None = None
    max_request_body_bytes: int = 64 * 1024

    # --- Security --------------------------------------------------------------------------
    secret_key: str = INSECURE_DEV_SECRET
    csrf_header_name: str = "X-CSRF-Token"
    # Cookie names default to "__Host-ub_session"/"__Host-ub_csrf" when cookies are secure
    # (prevents sibling-subdomain cookie injection) and "ub_session"/"ub_csrf" otherwise.
    session_cookie_name_override: str | None = Field(default=None, alias="SESSION_COOKIE_NAME")
    csrf_cookie_name_override: str | None = Field(default=None, alias="CSRF_COOKIE_NAME")
    cookie_secure: bool | None = None  # None -> secure everywhere except development/test
    session_idle_days: int = 14
    session_absolute_days: int = 30
    reauth_window_minutes: int = 10
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536  # KiB: 64 MiB (RFC 9106 low-memory recommendation)
    argon2_parallelism: int = 4
    password_hash_concurrency: int = 4  # max concurrent Argon2 operations per process
    password_min_length: int = 10
    password_max_length: int = 128

    # --- Token lifetimes -------------------------------------------------------------------
    email_verification_ttl_hours: int = 48
    password_reset_ttl_minutes: int = 60
    email_change_ttl_hours: int = 24
    # The database enforces ceilings of 60 minutes and 5 attempts (stage D1).
    membership_verification_ttl_minutes: int = Field(default=30, ge=1, le=60)
    membership_verification_max_attempts: int = Field(default=5, ge=1, le=5)
    membership_verification_valid_days: int = 365
    # D4c-2 emergency override: true forces new school-email verifications OFF regardless of the
    # administrators' switch. It can never force them on (there is no "force on" setting).
    verification_force_paused: bool = False
    # D4d-2: how long after its normal expiry an eligible alumni verification stays visible as a
    # historical verification. At most 5 (the approved cap): a higher value is refused at
    # startup, never silently accepted. 0 turns the extension off.
    alumni_grace_years: int = Field(default=5, ge=0, le=5)

    # --- Email -----------------------------------------------------------------------------
    email_backend: Literal["console", "smtp", "none"] = "console"
    email_from: str = "UniBridge <no-reply@unibridge.local>"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = False
    smtp_ssl: bool = False
    smtp_timeout_seconds: float = 15.0
    email_retain_sent_bodies: bool | None = None  # None -> retain only in development/test
    run_email_worker: bool = True  # run the outbox worker inside the API process
    email_worker_poll_seconds: float = 2.0
    email_max_attempts: int = 6
    message_email_cooldown_hours: int = 6
    answer_email_cooldown_hours: int = 6  # at most one "new answers" email per question
    # D4e: "postmark" adds Postmark's SMTP headers (message stream, correlation metadata,
    # tracking off) to the generic SMTP transport.
    email_provider: Literal["generic", "postmark"] = "generic"
    email_message_stream: str = "outbound"
    # D4e-10: this environment's provider server id (Postmark "ServerID"). When set, events from
    # any other server (e.g. staging's) are recorded and ignored. Strongly recommended.
    email_provider_server_id: int | None = None
    # D4e-3: outbox encryption keys, "v2:<base64url 32 bytes>,v1:<...>"; the first is used for new
    # rows, all are tried for reading. Unset outside deployed environments = a local key derived
    # from SECRET_KEY. Never stored in the database.
    email_encryption_keys: str | None = None
    # D4e-11: suppression hashing keys, "v2:<secret>,v1:<secret>"; separate from the identity
    # hash key (SECRET_KEY). The first hashes new suppressions; all are checked.
    email_suppression_keys: str | None = None
    # D4e-2: Postmark webhook HTTP Basic credentials, "user:password[,user2:password2]" (two
    # during rotation). Unset = the webhook endpoint refuses everything (404).
    email_webhook_credentials: str | None = None
    # Optional CIDR allowlist for webhook senders ("1.2.3.0/24,..."); unset = no IP check.
    email_webhook_allowed_networks: str | None = None

    # --- Abuse controls ---------------------------------------------------------------------
    rate_limit_enabled: bool = True
    max_pending_outgoing_requests: int = 25
    max_incoming_requests_per_day: int = 20
    declined_request_cooldown_days: int = 30
    canceled_request_cooldown_days: int = 7
    # The member who removed a connection isn't asked again by the other member for a while.
    removed_connection_cooldown_days: int = 30

    # --- Safety & moderation ----------------------------------------------------------------
    # Shown to suspended members (sign-in error) and in moderation emails.
    support_email: str = "support@unibridge.example"
    moderator_max_suspension_days: int = 30  # longer (and indefinite) suspensions: admins
    max_suspension_days: int = 365
    auto_hide_report_threshold: int = 3
    trusted_reporter_min_account_age_days: int = 7
    people_search_max_offset: int = 500

    # --- Staff service (security plan, stage C) ------------------------------------------------
    # Which service this process is: the public API (and worker) or the staff service. Staff
    # routes exist only in the staff service, which authenticates staff with passkeys.
    service: Literal["public", "staff", "worker"] = "public"
    # WebAuthn relying party: the registrable domain the staff pages are served from, and the
    # exact origins allowed (scheme://host[:port]).
    staff_rp_id: str = "localhost"
    staff_rp_name: str = "UniBridge staff"
    staff_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    # "v2:<base64url, 32+ bytes>,v1:<...>": attests verified passkey checks to the database (the
    # first signs; every listed one must also be installed in the database by the migration
    # identity: python -m app.scripts.staff_access keys). Required by a deployed staff service.
    staff_attestation_keys: str | None = None
    staff_session_hours: int = 8
    staff_csrf_header_name: str = "X-Staff-CSRF-Token"

    # --- Data retention (docs/architecture.md §12; app/services/retention.py) ---------------
    # Off = dry run: the worker only logs how many rows are due. Enable only after reviewing a
    # dry run (`python -m app.scripts.retention`) against the real database.
    retention_purge_enabled: bool = False
    report_evidence_retention_days: int = Field(default=365, ge=30)
    deleted_post_retention_days: int = Field(default=30, ge=1)

    # --- Matching (weights are configurable, see docs/architecture.md §5) -------------------
    match_weight_major: int = 30
    match_weight_courses: int = 30
    match_weight_interests: int = 20
    match_weight_journey: int = 20
    recommendations_require_verified: bool = True

    @field_validator("cors_origins", "allowed_hosts", "staff_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _validate_production(self) -> Settings:
        # Staging rehearses production, so it gets the same checks.
        if self.is_deployed:
            problems: list[str] = []
            if self.secret_key == INSECURE_DEV_SECRET or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be a random value of at least 32 characters")
            if self.cookie_secure is False:
                problems.append("COOKIE_SECURE cannot be false in production")
            if self.enable_dev_endpoints:
                problems.append("ENABLE_DEV_ENDPOINTS must be false in production")
            if self.email_retain_sent_bodies:
                problems.append("EMAIL_RETAIN_SENT_BODIES must be false in production")
            if self.email_backend != "smtp":
                problems.append("EMAIL_BACKEND must be smtp in production (real email delivery)")
            elif not (self.smtp_starttls or self.smtp_ssl):
                problems.append("SMTP_STARTTLS or SMTP_SSL must be on (credentials and links)")
            if self.email_from.rstrip(">").endswith(".local"):
                problems.append("EMAIL_FROM must be an address at your sending domain")
            # D4e: the delivery keys and webhook credentials are required, never derived.
            problems += _email_secret_problems(self)
            problems += _service_problems(self)
            if "*" in self.allowed_hosts:
                problems.append("ALLOWED_HOSTS must list the API hostnames in production")
            if not self.proxy_shared_secret or len(self.proxy_shared_secret) < 32:
                problems.append("PROXY_SHARED_SECRET (32+ chars) is required in production")
            if any("*" in origin for origin in self.cors_origins):
                problems.append("CORS_ORIGINS cannot contain wildcards")
            if not self.frontend_url.startswith("https://"):
                problems.append("FRONTEND_URL must be the https:// address of the web app")
            if self.support_email.endswith(".example"):
                problems.append("SUPPORT_EMAIL must be a real, monitored address")
            if problems:
                raise ValueError(
                    f"Invalid {self.environment.value} configuration: " + "; ".join(problems)
                )
        return self

    # --- Derived values ----------------------------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @property
    def is_deployed(self) -> bool:
        """Staging or production: real infrastructure, so production rules and no demo data."""
        return self.environment in (Environment.STAGING, Environment.PRODUCTION)

    @property
    def api_docs_enabled(self) -> bool:
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return not self.is_deployed

    @property
    def is_test(self) -> bool:
        return self.environment is Environment.TEST

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_deployed

    @property
    def session_cookie_name(self) -> str:
        if self.session_cookie_name_override:
            return self.session_cookie_name_override
        return "__Host-ub_session" if self.secure_cookies else "ub_session"

    @property
    def csrf_cookie_name(self) -> str:
        if self.csrf_cookie_name_override:
            return self.csrf_cookie_name_override
        return "__Host-ub_csrf" if self.secure_cookies else "ub_csrf"

    @property
    def staff_session_cookie_name(self) -> str:
        return "__Host-ub_staff" if self.secure_cookies else "ub_staff"

    @property
    def staff_csrf_cookie_name(self) -> str:
        return "__Host-ub_staff_csrf" if self.secure_cookies else "ub_staff_csrf"

    @property
    def retain_sent_email_bodies(self) -> bool:
        if self.is_deployed:
            return False
        if self.email_retain_sent_bodies is not None:
            return self.email_retain_sent_bodies
        return True

    @property
    def dev_endpoints_enabled(self) -> bool:
        """Allow-list, not deny-list: only development/test with the explicit flag."""
        return self.enable_dev_endpoints and self.environment in (
            Environment.DEVELOPMENT,
            Environment.TEST,
        )


@lru_cache
def get_settings() -> Settings:
    # Tests must be deterministic: ignore any developer `.env` file in the test environment.
    if os.environ.get("ENVIRONMENT") == Environment.TEST.value:
        return Settings(_env_file=None)
    return Settings()


def _service_problems(settings: Settings) -> list[str]:
    """Each deployed process holds only its own credentials (stages C and D). Messages name the
    setting, never its value."""
    problems: list[str] = []
    if settings.database_role is not None:
        problems.append("DATABASE_ROLE is for shared-login development only")
    if settings.service == "staff":
        problems += _staff_problems(settings)
    elif settings.staff_attestation_keys:
        # Stage C: the signing key that makes passkey results acceptable to the database lives
        # only in the staff service.
        problems.append("STAFF_ATTESTATION_KEYS belongs only to the staff service")
    if settings.service == "worker":
        if not settings.mailer_database_url:
            problems.append("MAILER_DATABASE_URL is required by the email worker")
    elif settings.mailer_database_url:
        problems.append("MAILER_DATABASE_URL belongs only to the email worker")
    if settings.service == "public" and settings.run_email_worker:
        # The in-process worker would need the mailer credential inside the public API.
        problems.append("RUN_EMAIL_WORKER must be false: run the worker as its own service")
    return problems


def _staff_problems(settings: Settings) -> list[str]:
    """A deployed staff service (stage C). Messages name the setting, never its value."""
    from app.services.staff_auth import parse_attestation_keys

    problems: list[str] = []
    try:
        if not parse_attestation_keys(settings.staff_attestation_keys):
            problems.append("STAFF_ATTESTATION_KEYS is required by the staff service")
    except ValueError as exc:
        problems.append(f"STAFF_ATTESTATION_KEYS is malformed: {exc}")
    if not settings.staff_origins or any(
        not origin.startswith("https://") for origin in settings.staff_origins
    ):
        problems.append("STAFF_ORIGINS must list the https:// origins of the staff pages")
    if settings.staff_rp_id in ("localhost", "") or "/" in settings.staff_rp_id:
        problems.append("STAFF_RP_ID must be the staff pages' registrable domain")
    return problems


def _email_secret_problems(settings: Settings) -> list[str]:
    """Deployed email secrets (D4e). Messages name the setting, never its value."""
    from app.core import envelope, suppression_keys

    problems: list[str] = []
    try:
        if not envelope.parse_keys(settings.email_encryption_keys):
            problems.append("EMAIL_ENCRYPTION_KEYS is required (versioned 32-byte keys)")
    except ValueError as exc:
        problems.append(f"EMAIL_ENCRYPTION_KEYS is malformed: {exc}")
    try:
        if not suppression_keys.parse_keys(settings.email_suppression_keys):
            problems.append("EMAIL_SUPPRESSION_KEYS is required (versioned secrets)")
    except ValueError as exc:
        problems.append(f"EMAIL_SUPPRESSION_KEYS is malformed: {exc}")
    if settings.email_provider == "postmark":
        if settings.email_provider_server_id is None:
            problems.append("EMAIL_PROVIDER_SERVER_ID is required with the postmark provider")
        try:
            if not parse_webhook_credentials(settings.email_webhook_credentials):
                problems.append("EMAIL_WEBHOOK_CREDENTIALS is required with the postmark provider")
        except ValueError as exc:
            problems.append(f"EMAIL_WEBHOOK_CREDENTIALS is malformed: {exc}")
    return problems


def parse_webhook_credentials(raw: str | None) -> list[tuple[str, str]]:
    """``user:password`` pairs; each part at least 16 characters. Raises ValueError (without the
    value) on anything malformed."""
    if not raw or not raw.strip():
        return []
    pairs: list[tuple[str, str]] = []
    for item in raw.split(","):
        user, sep, password = item.strip().partition(":")
        if not sep or len(user) < 16 or len(password) < 16:
            raise ValueError("each entry must be user:password, both 16+ characters")
        pairs.append((user, password))
    if len(pairs) > 2:
        raise ValueError("at most two credentials (current and previous)")
    return pairs
