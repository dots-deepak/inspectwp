"""SMTP delivery — the transport underneath every transactional email.

PURPOSE
    Put one composed message on the wire, or refuse to and say so.

RESPONSIBILITIES
    Transport only. It does not decide what to send, to whom, or when — those are
    `services/email.py` and the Celery task that calls it.

ARCHITECTURE DECISIONS

    SMTP RATHER THAN A PROVIDER SDK. `SECRETS_MANAGEMENT.md` §4.2 names
    `SMTP_PASSWORD` as the transactional-email secret, so SMTP is the documented
    transport — and SES, SendGrid, Postmark and Resend all speak it. A provider SDK
    would add a dependency, a second authentication scheme, and a rewrite the day
    the contract changes. This way the provider is a configuration value.

    SYNCHRONOUS `smtplib`, NOT AN ASYNC CLIENT. This runs inside a Celery task,
    which is a worker process with nothing else to do. Adding `aiosmtplib` would
    buy concurrency in a place that has none to spend, at the cost of a dependency.

    NOTHING HERE RETRIES. The Celery task owns retry, because it owns the backoff
    schedule and the dead-letter behaviour. A retry loop in both places multiplies:
    three transport attempts inside five task attempts is fifteen deliveries of a
    message that may already have arrived.

    DISABLED IS NOT AN ERROR. With `EMAIL_ENABLED=false` the message is logged and
    dropped, and `send()` returns `False`. A half-configured mailer that raises on
    every password reset is worse than one that plainly is not sending: the first
    looks like an outage and gets rolled back, the second looks like what it is.

SECURITY CONSIDERATIONS
    * `SMTP_PASSWORD` is a `SecretStr` and is never logged. §4.2: an SMTP
      credential "lets an attacker send mail as InspectWP — from the domain
      customers expect security notifications from."
    * STARTTLS is on by default and can only be turned off explicitly, for a local
      catcher. Sending a password-reset link over plaintext SMTP puts a live
      credential on the wire.
    * Header values are rejected if they contain a newline. An address or subject
      carrying `\\r\\n` is a header-injection attempt — it appends `Bcc:` lines to
      the message this system composed.
"""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from app.config.settings import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class EmailDeliveryError(RuntimeError):
    """Transport failed. The caller decides whether to retry."""


@dataclass(frozen=True, slots=True)
class Message:
    """One composed email.

    BOTH A TEXT AND AN HTML BODY, always. A text/plain alternative is what makes
    the message readable in a client that refuses HTML, and its absence is one of
    the strongest spam signals a filter looks at — which for a password-reset mail
    means the user never sees it.
    """

    to: str
    subject: str
    text: str
    html: str


def _reject_header_injection(value: str, *, field: str) -> str:
    """Refuse a header value containing a line break.

    An address or subject carrying `\\r\\n` appends arbitrary headers to the
    message — `Bcc:` being the obvious one. Every value here is composed from
    application data rather than raw user input, so this should never fire; it is
    here because "should never" is not a control.
    """
    if "\n" in value or "\r" in value:
        raise EmailDeliveryError(f"Refusing to send: {field} contains a line break.")
    return value


def build(message: Message, settings: Settings) -> EmailMessage:
    """Compose the MIME message."""
    email = EmailMessage()
    email["To"] = _reject_header_injection(message.to, field="recipient")
    email["Subject"] = _reject_header_injection(message.subject, field="subject")
    email["From"] = (
        f"{_reject_header_injection(settings.EMAIL_FROM_NAME, field='sender name')} "
        f"<{_reject_header_injection(settings.EMAIL_FROM, field='sender')}>"
    )
    # `Auto-Submitted` tells other mail systems this is machine-generated, which
    # stops an out-of-office reply bouncing back into the noreply mailbox.
    email["Auto-Submitted"] = "auto-generated"
    email.set_content(message.text)
    email.add_alternative(message.html, subtype="html")
    return email


def send(message: Message, settings: Settings | None = None) -> bool:
    """Deliver one message. Returns whether it was actually sent.

    `False` means DELIBERATELY NOT SENT — email is disabled. A transport failure
    raises `EmailDeliveryError` instead, because the two need opposite handling:
    one is the configured state and the other is worth retrying.
    """
    settings = settings or get_settings()

    if not settings.EMAIL_ENABLED:
        # Logged at INFO with the SUBJECT but not the body: a body may carry a
        # reset link, and this line exists to show that mail is off, not to
        # reconstruct the message.
        logger.info(
            "email.disabled_not_sent",
            subject=message.subject,
            recipient_domain=message.to.rpartition("@")[2],
        )
        return False

    composed = build(message, settings)

    try:
        with smtplib.SMTP(
            settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS
        ) as client:
            if settings.SMTP_USE_TLS:
                # `create_default_context` verifies the certificate and hostname.
                # An unverified context would accept any server presenting any
                # certificate, which for a channel carrying reset links is the
                # whole protection gone.
                client.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                client.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD.get_secret_value())
            client.send_message(composed)
    except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
        # The EXCEPTION CLASS is logged, never the message. An SMTP error string
        # can echo the envelope, which for a rejected recipient means the address
        # ends up in the log.
        logger.error(
            "email.delivery_failed",
            error_class=type(exc).__name__,
            subject=message.subject,
            recipient_domain=message.to.rpartition("@")[2],
        )
        raise EmailDeliveryError("SMTP delivery failed.") from exc

    logger.info(
        "email.sent",
        subject=message.subject,
        # NOT the address. `AUDIT_LOGGING.md` treats it as personal data, and the
        # domain is enough to diagnose a delivery problem.
        recipient_domain=message.to.rpartition("@")[2],
    )
    return True


__all__ = ["EmailDeliveryError", "Message", "build", "send"]
