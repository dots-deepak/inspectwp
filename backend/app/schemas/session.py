"""Session and password-change schemas — `AUTHENTICATION.md` §11.3–§11.4, `users.md` §7.

PURPOSE
    The wire contract for the two things a user does to their own credentials:
    see where they are logged in, and change their password.

RESPONSIBILITIES
    Shape and validation. `AuthService` decides what a session is, which one is
    current, and what revoking means.

ARCHITECTURE DECISIONS

    A SESSION IS PRESENTED AS A DEVICE, NOT AS A TOKEN.
    `refresh_tokens` holds one row per ROTATION — a session that has refreshed
    fifty times has fifty rows sharing a `session_id`. The user has one session on
    one laptop. So the response is keyed by `session_id` and says nothing about
    rotation, because "you have 50 sessions" would be alarming and false.

    `is_current` IS THE FIELD THAT MAKES THE SCREEN USABLE.
    Without it, a user looking at four similar browser sessions cannot tell which
    one they are about to revoke, and revoking your own session while reading the
    page is a confusing way to be logged out. §11.3 lists it for that reason.

    `ip_address` IS PUBLISHED HERE AND TRUNCATED IN LOGS.
    §11.3: "IP addresses are shown to the account owner only, and are truncated in
    application logs per the privacy rules in `../08_SECURITY/`." The owner needs
    the full address to recognise an unfamiliar location; an operator reading logs
    does not.

SECURITY CONSIDERATIONS
    * `current_password` is required to change a password even though the caller
      already holds a valid access token. §7.3: "An access token proves possession
      of a session; it does not prove knowledge of the password. Without this
      requirement, a fifteen-minute token stolen from a browser could be escalated
      into permanent account takeover."
    * No field in `PasswordChangeRequest` is ever logged. Both are `SecretStr`, so
      an accidental `logger.info(payload)` renders `**********` rather than the
      credential.
    * `token_hash` never appears in a session response. A session is described by
      where it is, never by the secret that authenticates it.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.core.password_policy import MAX_LENGTH, MIN_LENGTH


class SessionSummary(BaseModel):
    """§11.3's `data` entry — one device, not one token.

    EVERY FIELD IS SOMETHING A USER CAN RECOGNISE THEMSELVES BY. That is the whole
    design goal: `AUTHENTICATION.md` §795 says session visibility exists so "users
    detect unfamiliar devices", and a list of opaque identifiers would not serve
    that. User agent, IP, when it started, when it was last used.
    """

    model_config = ConfigDict(from_attributes=True)

    session_id: UUID
    client_type: str
    user_agent: str | None = None
    ip_address: str | None = None
    created_at: datetime
    last_used_at: datetime | None = None
    expires_at: datetime
    is_current: bool


class PasswordChangeRequest(BaseModel):
    """§7.1's body.

    `revoke_other_sessions` DEFAULTS TO `true`, and §7.3 gives the reason: "the
    usual reason to change a password is suspected compromise." A default of
    `false` would make the safe outcome the one the user has to ask for.
    """

    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(
        description="The password in use now. Required, and never logged.",
    )
    new_password: SecretStr = Field(
        min_length=MIN_LENGTH,
        max_length=MAX_LENGTH,
        description=f"{MIN_LENGTH}-{MAX_LENGTH} characters. Policy per AUTHENTICATION.md §6.2.",
    )
    revoke_other_sessions: bool = Field(
        default=True,
        description="Revoke every OTHER session. Defaults to true — §7.3.",
    )


class PasswordChangeResponse(BaseModel):
    """§7.2's body.

    IT CARRIES A NEW ACCESS TOKEN, WHICH IS THE POINT OF THE WHOLE FLOW.
    §7.3: "The current session is deliberately preserved and reissued, so the user
    is not logged out of the tab they just used — a small detail that avoids the
    most common support complaint about this flow." The refresh token is reissued
    too, as a cookie, because the old one was revoked along with the others.
    """

    message: str = "Password updated."
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    sessions_revoked: int


__all__ = [
    "PasswordChangeRequest",
    "PasswordChangeResponse",
    "SessionSummary",
]
