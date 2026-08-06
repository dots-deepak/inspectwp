"""Transactional email content — what InspectWP sends, and what it must never say.

PURPOSE
    Compose the four transactional messages the documented flows require.

RESPONSIBILITIES
    Content and wording. `core/mailer.py` puts it on the wire; the Celery task
    decides when and retries.

ARCHITECTURE DECISIONS

    FUNCTIONS, NOT A TEMPLATE ENGINE. There are four messages, each with content
    rules that matter more than their layout — a reset email must not name the
    account, a suspension notice must not quote the internal note. A function with
    a docstring stating the rule puts it where the next person will read it; a
    Jinja file puts the rule in a code review that already happened.

    It also avoids a dependency and keeps every value escaped by construction: the
    HTML bodies interpolate nothing a user controls except values passed through
    `_escape`.

    EVERY MESSAGE IS TEXT AND HTML. A missing text/plain alternative is one of the
    strongest spam signals a filter looks at, and for a password-reset mail that
    means the user never sees it.

    LINKS ARE BUILT FROM `FRONTEND_BASE_URL`, NEVER FROM THE REQUEST. A reset link
    assembled from a caller-supplied `Host` header is a redirect to an attacker's
    site carrying a live credential — the classic host-header poisoning attack on
    exactly this flow.

SECURITY CONSIDERATIONS
    * `password_reset` deliberately does NOT confirm that an account exists. It is
      sent only when one does, but its wording works for a reader who did not
      request it, because a forwarded or misdirected message must not become an
      account-existence oracle.
    * The confirmation messages carry a timestamp and source IP, per `users.md`
      §7.3 and `AUTHENTICATION.md` §9.3, so an unauthorized change is visible to
      the owner. That is their entire purpose — they exist to be noticed.
    * No message contains a password, a session token, or a finding.
"""

from __future__ import annotations

from datetime import datetime
from html import escape as _escape
from urllib.parse import quote

from app.config.settings import Settings, get_settings
from app.core.mailer import Message

#: A minimal, table-free shell. Deliberately plain: a security notice that looks
#: like marketing is a security notice people learn to ignore, and elaborate HTML
#: is what a phishing filter scores against.
_SHELL = """\
<!doctype html>
<html><body style="margin:0;padding:24px;background:#f6f6f6;font-family:-apple-system,\
BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;color:#111">
<div style="max-width:560px;margin:0 auto;background:#fff;border:1px solid #e5e5e5;\
border-radius:8px;padding:32px">
<p style="margin:0 0 24px;font-size:14px;font-weight:600;letter-spacing:-0.01em">InspectWP</p>
{body}
<p style="margin:32px 0 0;padding-top:16px;border-top:1px solid #eee;font-size:12px;color:#666">
This is an automated message from InspectWP. Please do not reply.
</p>
</div></body></html>"""


def _wrap(body: str) -> str:
    return _SHELL.format(body=body)


def _paragraph(text: str) -> str:
    return f'<p style="margin:0 0 16px;font-size:14px;line-height:1.6">{text}</p>'


def _button(url: str, label: str) -> str:
    """A near-black button. Colour means severity in this product, and an email is
    not the place to introduce a second meaning for it."""
    return (
        f'<p style="margin:24px 0"><a href="{_escape(url)}" '
        'style="display:inline-block;background:#111;color:#fff;text-decoration:none;'
        'padding:10px 18px;border-radius:6px;font-size:14px">'
        f"{_escape(label)}</a></p>"
    )


def _when(moment: datetime) -> str:
    """A readable UTC timestamp.

    UTC AND LABELLED. Rendering in the server's local zone means a user comparing
    "was that me?" against their own memory is comparing against an unstated
    offset, which is how a legitimate change gets reported as a compromise.
    """
    return moment.strftime("%d %B %Y at %H:%M UTC")


def password_reset(*, to: str, token: str, settings: Settings | None = None) -> Message:
    """The reset link — `AUTHENTICATION.md` §9.1.

    IT DOES NOT NAME THE ACCOUNT, and that is deliberate. §9.1 spends the whole
    endpoint refusing to disclose whether an address is registered; a message
    opening "Hello Priya" would hand that back to anyone who gained momentary
    access to a mailbox.

    IT SAYS WHAT TO DO IF THE READER DID NOT REQUEST IT. That sentence is the
    detection control — it is how a user learns someone else is trying to take
    the account.

    THE TOKEN IS URL-ENCODED. It is `token_urlsafe` output so encoding is a no-op
    today, but a link built by concatenation is one token-format change away from
    being silently truncated at a `+`.
    """
    settings = settings or get_settings()
    url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/reset-password?token={quote(token)}"

    text = (
        "Reset your InspectWP password\n\n"
        "Someone asked to reset the password for this address. Open the link below "
        "to choose a new one:\n\n"
        f"{url}\n\n"
        "The link is valid for 30 minutes and can be used once.\n\n"
        "If you did not ask for this, you can ignore this message — nothing has "
        "changed, and the link expires on its own."
    )
    html = _wrap(
        _paragraph("Someone asked to reset the password for this address.")
        + _button(url, "Choose a new password")
        + _paragraph("The link is valid for 30 minutes and can be used once.")
        + _paragraph(
            "If you did not ask for this, you can ignore this message — nothing has "
            "changed, and the link expires on its own."
        )
    )
    return Message(to=to, subject="Reset your InspectWP password", text=text, html=html)


def password_changed(
    *,
    to: str,
    changed_at: datetime,
    ip_address: str | None,
    settings: Settings | None = None,
) -> Message:
    """Confirmation that a password changed — `users.md` §7.3, `AUTHENTICATION.md` §9.3.

    THIS MESSAGE EXISTS TO BE NOTICED. §7.3: it carries "the timestamp and source
    IP, so an unauthorized change is visible to the owner." It is not a courtesy —
    it is the only signal a user gets that somebody else changed their credentials,
    and it is why the wording ends with an instruction rather than a pleasantry.
    """
    settings = settings or get_settings()
    where = ip_address or "an unknown address"
    sign_in = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/login"

    text = (
        "Your InspectWP password was changed\n\n"
        f"The password for this account was changed on {_when(changed_at)} "
        f"from {where}.\n\n"
        "All other sessions were signed out.\n\n"
        "If this was not you, reset your password immediately and review your "
        f"active sessions:\n\n{sign_in}"
    )
    html = _wrap(
        _paragraph(
            f"The password for this account was changed on <strong>{_escape(_when(changed_at))}"
            f"</strong> from <strong>{_escape(where)}</strong>."
        )
        + _paragraph("All other sessions were signed out.")
        + _paragraph(
            "If this was not you, reset your password immediately and review your active sessions."
        )
        + _button(sign_in, "Sign in to InspectWP")
    )
    return Message(to=to, subject="Your InspectWP password was changed", text=text, html=html)


def password_reset_completed(
    *,
    to: str,
    completed_at: datetime,
    ip_address: str | None,
    settings: Settings | None = None,
) -> Message:
    """Confirmation that a reset completed — `AUTHENTICATION.md` §9.3.

    SEPARATE FROM `password_changed`, because the two describe different events to
    a reader deciding whether to panic. A change was made by someone holding the
    old password; a reset was made by someone holding this mailbox. If a user did
    not do it, those imply different things about what the attacker already has.
    """
    settings = settings or get_settings()
    where = ip_address or "an unknown address"
    sign_in = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/login"

    text = (
        "Your InspectWP password was reset\n\n"
        f"A password reset was completed for this account on {_when(completed_at)} "
        f"from {where}.\n\n"
        "Every session was signed out. Sign in with your new password.\n\n"
        f"{sign_in}\n\n"
        "If this was not you, someone has access to this mailbox. Reset your "
        "password again and secure your email account."
    )
    html = _wrap(
        _paragraph(
            f"A password reset was completed for this account on "
            f"<strong>{_escape(_when(completed_at))}</strong> from "
            f"<strong>{_escape(where)}</strong>."
        )
        + _paragraph("Every session was signed out. Sign in with your new password.")
        + _button(sign_in, "Sign in to InspectWP")
        + _paragraph(
            "If this was not you, someone has access to this mailbox. Reset your "
            "password again and secure your email account."
        )
    )
    return Message(to=to, subject="Your InspectWP password was reset", text=text, html=html)


def account_suspended(*, to: str, reason: str, settings: Settings | None = None) -> Message:
    """Suspension notice — `users.md` §10.4's `notify_user`.

    THE INTERNAL NOTE IS NOT INCLUDED, only the reason code. §10.3 records the note
    "in the audit event" — it is written by an administrator for other
    administrators, and may name a complainant, quote an investigation, or be
    blunter than anything that should reach the account holder. The reason is a
    short code chosen for exactly this.
    """
    settings = settings or get_settings()
    readable = reason.replace("_", " ")

    text = (
        "Your InspectWP account has been suspended\n\n"
        f"Reason: {readable}\n\n"
        "You have been signed out on every device and cannot sign in while the "
        "suspension is in place. Your projects, websites and scan history are "
        "preserved.\n\n"
        "If you believe this is a mistake, reply to your usual support contact."
    )
    html = _wrap(
        _paragraph("Your InspectWP account has been suspended.")
        + _paragraph(f"<strong>Reason:</strong> {_escape(readable)}")
        + _paragraph(
            "You have been signed out on every device and cannot sign in while the "
            "suspension is in place. Your projects, websites and scan history are "
            "preserved."
        )
        + _paragraph("If you believe this is a mistake, contact support.")
    )
    return Message(to=to, subject="Your InspectWP account has been suspended", text=text, html=html)


__all__ = [
    "account_suspended",
    "password_changed",
    "password_reset",
    "password_reset_completed",
]
