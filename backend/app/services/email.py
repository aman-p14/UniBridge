"""Email: transactional outbox writes and the message templates.

* Emails are *enqueued* in the same transaction as the business event (sent iff it commits)
  and delivered by ``app.workers.email_worker``.
* Subject and bodies are encrypted at rest; rows are scrubbed after a terminal state.
* Links are built only from ``FRONTEND_URL`` (never request headers), and single-use tokens
  travel in the URL *fragment* (``#token=``) so they never reach server logs or Referer.
* Templates never include sender-written text or message content; display names are
  HTML-escaped.
"""

from __future__ import annotations

import html
import uuid
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import envelope, suppression_keys
from app.core.config import get_settings
from app.core.security import decrypt_text
from app.core.text import clean_single_line
from app.db.types import uuid7
from app.models.notification import EmailOutbox


@dataclass(frozen=True)
class EmailContent:
    subject: str
    text: str
    html: str


async def enqueue_email(
    db: AsyncSession,
    *,
    to_email: str,
    content: EmailContent,
    category: str,
    user_id: uuid.UUID | None = None,
    dedupe_key: str | None = None,
    deliver_by: datetime | None = None,
    verification_request_id: uuid.UUID | None = None,
) -> bool:
    """Queue an email. Returns False if an email with the same ``dedupe_key`` already exists.

    Pass ``user_id=None`` for mail that must survive account deletion (deletion receipts).
    ``deliver_by``: never send after this. ``verification_request_id``: the verification whose
    code this carries (its validity is checked just before every attempt).
    """
    row_id = uuid7()
    recipient_version, recipient_hash = suppression_keys.all_hashes(to_email)[0]

    def seal(field: str, value: str | None) -> str | None:
        return seal_field(row_id, field, value)

    stmt = (
        insert(EmailOutbox)
        .values(
            id=row_id,
            to_email=seal("to_email", to_email),
            subject=seal("subject", clean_single_line(content.subject)[:200]),
            body_text=seal("body_text", content.text),
            body_html=seal("body_html", content.html),
            category=category,
            user_id=user_id,
            dedupe_key=dedupe_key,
            deliver_by=deliver_by,
            verification_request_id=verification_request_id,
            recipient_hash=recipient_hash,
            recipient_key_version=recipient_version,
        )
        .on_conflict_do_nothing(index_elements=[EmailOutbox.dedupe_key])
    )
    result = await db.execute(stmt)
    return bool(result.rowcount)  # type: ignore[attr-defined]


def seal_field(row_id: uuid.UUID, field: str, value: str | None) -> str | None:
    """Encrypt one outbox field under the current key, bound to its row and field."""
    if value is None:
        return None
    return envelope.encrypt(value, associated=envelope.aad(row_id, field))


def open_field(row: EmailOutbox, field: str) -> str | None:
    """Decrypt one outbox field. Raises ``envelope.EnvelopeError`` if it can't be authenticated.
    Rows queued before D4e hold a Fernet token (content) or plain text (recipient)."""
    value = getattr(row, field)
    if value is None:
        return None
    if envelope.is_envelope(value):
        return envelope.decrypt(value, associated=envelope.aad(row.id, field))
    if field == "to_email":
        # A plain recipient is accepted only on a row queued before D4e (legacy content too);
        # beside encrypted content it would be a redirected recipient, so it's refused.
        # Legacy means legacy content too: a non-empty Fernet body (authenticated when opened).
        if (
            row.body_text is None
            or envelope.is_envelope(row.body_text)
            or envelope.is_envelope(row.subject)
        ):
            raise envelope.EnvelopeError("plain recipient on an encrypted row")
        return value  # legacy plain recipient; re-encrypted by the maintenance job
    legacy = decrypt_text(value)
    if legacy is None:
        raise envelope.EnvelopeError("legacy value failed authentication")
    return legacy


def read_field(row: EmailOutbox, field: str) -> str | None:
    """``open_field`` for display and diagnostics: None instead of an error."""
    try:
        return open_field(row, field)
    except envelope.EnvelopeError:
        return None


def frontend_link(path: str, *, fragment: dict[str, str] | None = None, **params: str) -> str:
    base = get_settings().frontend_url.rstrip("/")
    query = f"?{urlencode(params)}" if params else ""
    anchor = f"#{urlencode(fragment)}" if fragment else ""
    return f"{base}{path}{query}{anchor}"


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    visible = local[:1] if len(local) <= 3 else local[:2]
    return f"{visible}{'•' * max(1, min(6, len(local) - len(visible)))}@{domain}"


# --- Templates ---------------------------------------------------------------------------

_FOOTER_TEXT = (
    "\n\n—\nUniBridge · Discover Your University. Find Your People.\n"
    "You can manage email preferences in Settings → Notifications."
)


def _render(
    subject: str,
    greeting_name: str,
    paragraphs: list[str],
    action: tuple[str, str] | None,
) -> EmailContent:
    """Build plain-text + simple HTML versions. ``paragraphs`` must already be plain text."""
    name = clean_single_line(greeting_name) or "there"
    text_parts = [f"Hi {name},", *paragraphs]
    if action:
        text_parts.append(f"{action[0]}: {action[1]}")
    text = "\n\n".join(text_parts) + _FOOTER_TEXT

    esc = html.escape
    body = "".join(f'<p style="margin:0 0 16px">{esc(p)}</p>' for p in paragraphs)
    button = ""
    if action:
        button = (
            f'<p style="margin:24px 0"><a href="{esc(action[1], quote=True)}" '
            'style="background:#4f46e5;color:#fff;padding:12px 20px;border-radius:10px;'
            f'text-decoration:none;font-weight:600">{esc(action[0])}</a></p>'
            '<p style="margin:0 0 16px;color:#64748b;font-size:13px">Or paste this link into '
            f"your browser: {esc(action[1])}</p>"
        )
    html_body = (
        '<div style="font-family:Inter,Segoe UI,Arial,sans-serif;max-width:560px;margin:0 auto;'
        'padding:32px 24px;color:#0f172a;line-height:1.55">'
        '<p style="font-weight:700;color:#4f46e5;font-size:18px;margin:0 0 24px">UniBridge</p>'
        f'<p style="margin:0 0 16px">Hi {esc(name)},</p>{body}{button}'
        '<hr style="border:none;border-top:1px solid #e2e8f0;margin:32px 0 16px">'
        '<p style="color:#64748b;font-size:12px;margin:0">UniBridge · Discover Your University. '
        "Find Your People.<br>Manage email preferences in Settings → Notifications.</p></div>"
    )
    return EmailContent(subject=subject, text=text, html=html_body)


def verify_account_email(display_name: str, token: str) -> EmailContent:
    hours = get_settings().email_verification_ttl_hours
    return _render(
        "Confirm your UniBridge email",
        display_name,
        [
            "Welcome to UniBridge! Please confirm your email address to finish creating your "
            "account.",
            f"This link expires in {hours} hours. If you didn't create an account, you can "
            "ignore this email.",
        ],
        ("Confirm email", frontend_link("/verify-email", fragment={"token": token})),
    )


def already_registered_email(display_name: str) -> EmailContent:
    return _render(
        "You already have a UniBridge account",
        display_name,
        [
            "Someone (hopefully you) tried to create a UniBridge account with this email "
            "address, but an account already exists.",
            "If you forgot your password, you can reset it. If this wasn't you, you can "
            "safely ignore this email.",
        ],
        ("Reset password", frontend_link("/forgot-password")),
    )


def password_reset_email(display_name: str, token: str) -> EmailContent:
    minutes = get_settings().password_reset_ttl_minutes
    return _render(
        "Reset your UniBridge password",
        display_name,
        [
            "We received a request to reset your password.",
            f"This link expires in {minutes} minutes and can be used once. If you didn't ask "
            "for this, you can ignore this email; your password won't change.",
        ],
        ("Reset password", frontend_link("/reset-password", fragment={"token": token})),
    )


def email_change_confirm_email(display_name: str, token: str) -> EmailContent:
    hours = get_settings().email_change_ttl_hours
    return _render(
        "Confirm your new UniBridge email",
        display_name,
        [
            "Confirm this address to make it your UniBridge sign-in and notification email.",
            f"This link expires in {hours} hours. If you didn't request this, ignore this email.",
        ],
        ("Confirm new email", frontend_link("/confirm-email-change", fragment={"token": token})),
    )


def email_change_notice_email(display_name: str, new_email_masked: str) -> EmailContent:
    return _render(
        "Your UniBridge email is being changed",
        display_name,
        [
            f"A request was made to change your UniBridge email to {new_email_masked}.",
            "If this wasn't you, reset your password immediately and review your active sessions.",
        ],
        ("Review account", frontend_link("/settings/account")),
    )


def security_alert_email(display_name: str, event: str) -> EmailContent:
    return _render(
        "Security alert for your UniBridge account",
        display_name,
        [
            event,
            "If this was you, no action is needed. If it wasn't, reset your password "
            "immediately and review your active sessions in Settings → Account.",
        ],
        ("Review account", frontend_link("/settings/account")),
    )


# Stage D1: the public API never knows the code or link token. The email is queued with these
# placeholders, and the email worker (mailer role) fills them in after the database releases
# them for the address the request was issued to.
VERIFICATION_TOKEN_SLOT = "UBVERIFICATIONTOKENSLOT"  # noqa: S105 - a placeholder
VERIFICATION_CODE_SLOT = "UBVERIFICATIONCODESLOT"


def membership_verification_email(
    display_name: str, university_name: str, token: str, code: str
) -> EmailContent:
    minutes = get_settings().membership_verification_ttl_minutes
    return _render(
        f"Verify your {university_name} email on UniBridge",
        display_name,
        [
            f"You are verifying this {university_name} email address for the UniBridge account "
            f'"{clean_single_line(display_name)}". Never share this code with anyone.',
            f"Your verification code: {code}",
            f"The code and link expire in {minutes} minutes. UniBridge only records that you "
            "confirmed an address at this domain. We never show this address on your profile.",
        ],
        ("Verify email", frontend_link("/verify-university", fragment={"token": token})),
    )


def connection_request_email(recipient_name: str, sender_name: str) -> EmailContent:
    return _render(
        f"{clean_single_line(sender_name)} wants to connect on UniBridge",
        recipient_name,
        [f"{clean_single_line(sender_name)} sent you a connection request on UniBridge."],
        ("Review request", frontend_link("/connections", tab="received")),
    )


def connection_accepted_email(sender_name: str, accepter_name: str) -> EmailContent:
    name = clean_single_line(accepter_name)
    return _render(
        f"{name} accepted your connection request",
        sender_name,
        [f"{name} accepted your request. You're now connected on UniBridge."],
        ("View your connections", frontend_link("/connections")),
    )


_MODERATION_NOTICES: dict[str, tuple[str, str]] = {
    "warn": (
        "A note from the UniBridge moderators",
        "A moderator reviewed activity on your account and is reminding you of the community "
        "guidelines. No restriction was applied.",
    ),
    "restrict": (
        "Your UniBridge account is restricted",
        "A moderator restricted your account: you can still sign in and manage your account, "
        "but you can't post, send requests or messages, or browse members.",
    ),
    "suspend": (
        "Your UniBridge account is suspended",
        "A moderator suspended your account, so you can't sign in for now.",
    ),
    "disable": (
        "Your UniBridge account is disabled",
        "Your account was disabled after a review by our team, so you can't sign in.",
    ),
    "reinstate": (
        "Your UniBridge account is fully active again",
        "The restriction on your account was lifted. Thanks for your patience.",
    ),
}


def moderation_notice_email(name: str, kind: str, until: datetime | None) -> EmailContent:
    """Generic notice about an action on the member's account: never names a reporter or quotes
    a report. Always includes the support path for questions or a review request."""
    subject, summary = _MODERATION_NOTICES[kind]
    paragraphs = [summary]
    if until is not None:
        paragraphs.append(f"This ends on {until.strftime('%d %B %Y at %H:%M UTC')}.")
    if kind != "reinstate":
        paragraphs.append(
            "If you think this is a mistake or want it reviewed, reply to this email or write to "
            f"{get_settings().support_email}."
        )
    return _render(
        subject, name, paragraphs, ("Community guidelines", frontend_link("/guidelines"))
    )


def new_message_email(recipient_name: str, sender_name: str, conversation_id: str) -> EmailContent:
    name = clean_single_line(sender_name)
    return _render(
        f"New message from {name}",
        recipient_name,
        [f"{name} sent you a message on UniBridge."],
        ("Read message", frontend_link(f"/messages/{conversation_id}")),
    )


def question_answered_email(author_name: str, question_id: str) -> EmailContent:
    return _render(
        "Your question has a new answer",
        author_name,
        ["Someone answered your question on UniBridge."],
        ("View answer", frontend_link(f"/questions/{question_id}")),
    )


def account_deleted_email(display_name: str) -> EmailContent:
    return _render(
        "Your UniBridge account was deleted",
        display_name,
        [
            "Your UniBridge account and personal data have been deleted as you requested.",
            "If you didn't do this, contact support immediately.",
        ],
        None,
    )
