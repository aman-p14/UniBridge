"""Provider-neutral email transports and failure classification (D4e).

``send(OutgoingEmail)`` either returns (delivered to the provider) or raises; ``classify`` turns
the exception into a ``SendResult``: temporary (retry with backoff) or permanent (never retried),
with a fixed reason code. Provider response text is never stored or shown: only the reason code
and the numeric SMTP code.

The ``postmark`` profile adds Postmark's SMTP headers **(confirm names at account setup)**: the
message stream, correlation metadata (the outbox id) and **open/link tracking off** for every
message (D4e-7: verification links never go through a click redirector).
"""

from __future__ import annotations

import asyncio
import enum
import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from app.core.config import get_settings
from app.services.email_privacy import mask_address

logger = logging.getLogger("app.email_transport")


class Outcome(enum.StrEnum):
    SENT = "sent"
    TEMPORARY = "temporary"
    PERMANENT = "permanent"


@dataclass(frozen=True)
class OutgoingEmail:
    outbox_id: str
    attempt: int
    to: str
    subject: str
    text: str
    html: str | None
    category: str


@dataclass(frozen=True)
class SendResult:
    outcome: Outcome
    reason: str  # fixed code, e.g. "connection", "recipient_rejected"
    smtp_code: int | None = None
    recipient_rejected: bool = False

    @property
    def summary(self) -> str:
        code = f":{self.smtp_code}" if self.smtp_code else ""
        return f"{self.outcome.value}:{self.reason}{code}"


SENT = SendResult(Outcome.SENT, "accepted")


def _code_class(code: int | None) -> Outcome:
    return Outcome.PERMANENT if code is not None and 500 <= code < 600 else Outcome.TEMPORARY


def classify(exc: BaseException) -> SendResult:
    """Temporary (retry) or permanent (stop) for an exception raised while sending."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in exc.recipients.values()]
        if codes and all(400 <= c < 500 for c in codes):
            return SendResult(Outcome.TEMPORARY, "recipient_deferred", codes[0])
        return SendResult(
            Outcome.PERMANENT, "recipient_rejected", codes[0] if codes else None, True
        )
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        # A configuration problem, not this message's fault: keep it queued and alert.
        return SendResult(Outcome.TEMPORARY, "provider_authentication", exc.smtp_code)
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return SendResult(_code_class(exc.smtp_code), "sender_refused", exc.smtp_code)
    if isinstance(exc, smtplib.SMTPResponseException):
        return SendResult(_code_class(exc.smtp_code), "message_refused", exc.smtp_code)
    if isinstance(
        exc,
        smtplib.SMTPServerDisconnected
        | smtplib.SMTPConnectError
        | ConnectionError
        | TimeoutError
        | ssl.SSLError
        | OSError,
    ):
        return SendResult(Outcome.TEMPORARY, "connection")
    return SendResult(Outcome.TEMPORARY, "unexpected")


def build_message(email: OutgoingEmail) -> EmailMessage:
    settings = get_settings()
    domain = settings.email_from.rsplit("@", 1)[-1].strip(">").strip()
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = email.to
    message["Subject"] = email.subject
    # One Message-ID per outbox row, the same on every attempt: if a crash makes us send a row
    # twice, mail clients that collapse identical Message-IDs show it once. (Postmark replaces it
    # unless X-PM-KeepID is set.) This reduces, but can't eliminate, duplicate delivery.
    message["Message-ID"] = f"<{email.outbox_id}@{domain}>"
    message["X-UniBridge-Outbox-Id"] = email.outbox_id
    if settings.email_provider == "postmark":
        message["X-PM-Message-Stream"] = settings.email_message_stream
        message["X-PM-KeepID"] = "true"
        message["X-PM-Metadata-outbox_id"] = email.outbox_id
        message["X-PM-Metadata-category"] = email.category
        message["X-PM-TrackOpens"] = "false"
        message["X-PM-TrackLinks"] = "None"
    message.set_content(email.text)
    if email.html:
        message.add_alternative(email.html, subtype="html")
    return message


def _send_smtp(email: OutgoingEmail) -> None:
    settings = get_settings()
    message = build_message(email)
    context = ssl.create_default_context()
    if settings.smtp_ssl:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        )
    else:
        client = smtplib.SMTP(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )
    with client:
        if settings.smtp_starttls and not settings.smtp_ssl:
            client.starttls(context=context)
        if settings.smtp_username and settings.smtp_password:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)


async def send(email: OutgoingEmail) -> None:
    """Hand one message to the configured backend; raises on failure (see ``classify``)."""
    backend = get_settings().email_backend
    if backend == "smtp":
        await asyncio.to_thread(_send_smtp, email)
    elif backend == "console":
        # Development only (deployed settings require smtp). Never the body: verification codes
        # and links stay out of logs; read them from /api/v1/dev/outbox.
        logger.info(
            "email_console_delivery",
            extra={
                "to": mask_address(email.to),
                "subject": email.subject,
                "category": email.category,
                "outbox_id": email.outbox_id,
                "body": "(see /api/v1/dev/outbox)",
            },
        )
    # backend == "none": drop silently (tests)
