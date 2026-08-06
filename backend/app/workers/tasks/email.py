"""Email delivery task — `CELERY.md`.

PURPOSE
    Take a composed message off the queue and hand it to SMTP, retrying on
    transport failure.

RESPONSIBILITIES
    Scheduling and retry. `services/email.py` composes; `core/mailer.py` sends.

ARCHITECTURE DECISIONS

    SENDING IS QUEUED, NEVER INLINE. An SMTP handshake takes hundreds of
    milliseconds against a healthy server and blocks indefinitely against a sick
    one. Doing it inside the request means a password reset waits on a third party,
    and a provider outage turns into API latency and then into timeouts.

    THE MESSAGE IS PASSED AS FIELDS, NOT AS AN OBJECT. Celery serialises arguments
    to JSON (`CELERY.md` — pickle is disabled), so the task signature is four
    strings. It also means a queued message survives a deploy that changes the
    `Message` class.

    THE TASK NAME DETERMINES THE QUEUE. `celery_app.py` routes
    `app.workers.tasks.email.*` to `emails`, so a mail task cannot land on the scan
    queue and occupy a worker sized for thirty-second HTTP work.

    RETRY IS HERE AND NOWHERE ELSE. `core/mailer.py` deliberately does not retry:
    two retry loops multiply, and three transport attempts inside five task
    attempts is fifteen deliveries of a message that may already have arrived.

    A DISABLED MAILER IS A SUCCESS, NOT A RETRY. `send()` returns `False` when
    `EMAIL_ENABLED` is off, and retrying that would fill the queue with messages
    that can never be delivered until configuration changes.

SECURITY CONSIDERATIONS
    * A RESET TOKEN PASSES THROUGH THE QUEUE. Redis holds it for as long as the
      task is pending, which is why the token has a thirty-minute life and one use
      — the exposure is bounded by the credential's own design rather than by the
      queue being trusted.
    * Nothing here logs a body. The subject and the recipient's DOMAIN are logged;
      the address is personal data under `AUDIT_LOGGING.md`.
"""

from __future__ import annotations

from typing import Any

from app.core.logging import get_logger
from app.core.mailer import EmailDeliveryError, Message, send
from app.workers.celery_app import celery_app

logger = get_logger(__name__)

#: Five attempts over roughly ten minutes. A transactional email that has not
#: arrived in ten minutes has missed the moment it existed for — a user resetting a
#: password has already tried again — so further attempts spend queue capacity on a
#: message nobody is still waiting for.
MAX_EMAIL_RETRIES = 4
RETRY_BACKOFF_SECONDS = 30


@celery_app.task(
    name="app.workers.tasks.email.send",
    bind=True,
    max_retries=MAX_EMAIL_RETRIES,
    # NOT `acks_late`. A message acknowledged late and redelivered after a worker
    # crash sends TWICE, and a duplicate "your password was changed" notice is
    # exactly the alarm this system exists to raise honestly. Losing one is the
    # better failure: the user can request another reset, and the confirmation
    # emails are notifications rather than state.
    acks_late=False,
)
def send_email(
    self: Any,
    *,
    to: str,
    subject: str,
    text: str,
    html: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Deliver one message.

    Returns `{"sent": bool}` — `False` means email is disabled, which is a
    configured state and not a failure.
    """
    message = Message(to=to, subject=subject, text=text, html=html)

    try:
        sent = send(message)
    except EmailDeliveryError as exc:
        logger.warning(
            "email.retrying",
            subject=subject,
            attempt=self.request.retries + 1,
            max_attempts=MAX_EMAIL_RETRIES + 1,
            request_id=request_id,
        )
        # Linear backoff rather than exponential. The window is ten minutes; an
        # exponential schedule would spend most of it asleep and make the last
        # attempt land long after the message mattered.
        raise self.retry(exc=exc, countdown=RETRY_BACKOFF_SECONDS) from exc

    return {"sent": sent}


def queue(message: Message, *, request_id: str | None = None) -> None:
    """Enqueue a message. Never raises.

    THE CALLER MUST NOT FAIL BECAUSE MAIL COULD NOT BE QUEUED. A broker outage
    would otherwise turn "your password was changed" into "your password change
    failed" — and the password HAS changed by the time this is called, so an
    exception here would report a state the database disagrees with.

    The failure is logged at ERROR, which is where a queue outage should surface.
    """
    try:
        send_email.apply_async(
            kwargs={
                "to": message.to,
                "subject": message.subject,
                "text": message.text,
                "html": message.html,
                "request_id": request_id,
            }
        )
    except Exception as exc:
        logger.error(
            "email.enqueue_failed",
            error_class=type(exc).__name__,
            subject=message.subject,
            recipient_domain=message.to.rpartition("@")[2],
        )


__all__ = ["MAX_EMAIL_RETRIES", "queue", "send_email"]
