"""Password reset schemas — `docs/04_API/AUTHENTICATION.md` §9.

ARCHITECTURE DECISIONS

    THE RESPONSE TO A RESET REQUEST CARRIES NOTHING BUT A FIXED SENTENCE.
    §9.1: "Response is always the same, regardless of whether the address exists."
    So there is no `user_id`, no `expires_at`, no `sent: true` — every one of those
    would leak the existence of the account, which is the single thing this endpoint
    is designed not to disclose. §9.1 draws the contrast with registration:
    "Registration requires an honest answer to be usable; reset does not, and an
    unauthenticated existence oracle here would let an attacker validate a
    harvested address list."

    THE MESSAGE IS A DEFAULT ON THE MODEL, NOT A STRING THE ROUTE PASSES.
    A route that composed it could compose a different one on the failure path,
    and the whole point is that both paths are indistinguishable byte for byte.

SECURITY CONSIDERATIONS
    * `token` and `new_password` are `SecretStr`, so neither survives an
      accidental `repr` of the request body in a log line.
    * The reset response says "Please sign in again" because §9.3 revokes every
      session. Telling the user that is not politeness — it explains why their
      other tab has stopped working.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.core.password_policy import MAX_LENGTH, MIN_LENGTH


class ForgotPasswordRequest(BaseModel):
    """§9.1's body."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=254, description="The address to send a reset link to.")


class ForgotPasswordResponse(BaseModel):
    """§9.1's body — identical whether or not the account exists."""

    message: str = "If an account exists for that address, a reset link has been sent."


class ResetPasswordRequest(BaseModel):
    """§9.2's body."""

    model_config = ConfigDict(extra="forbid")

    token: SecretStr = Field(description="The single-use token from the reset link.")
    new_password: SecretStr = Field(
        min_length=MIN_LENGTH,
        max_length=MAX_LENGTH,
        description=f"{MIN_LENGTH}-{MAX_LENGTH} characters. Policy per §6.2.",
    )


class ResetPasswordResponse(BaseModel):
    """§9.2's body.

    NO TOKENS ARE RETURNED, UNLIKE `POST /users/me/password`. §9.3 revokes every
    session, and issuing a fresh one here would undo that for whoever completed the
    reset — which, in the case this flow exists for, may be the attacker. The user
    signs in with the password they just set, which also proves they remember it.
    """

    message: str = "Password updated. Please sign in again."


__all__ = [
    "ForgotPasswordRequest",
    "ForgotPasswordResponse",
    "ResetPasswordRequest",
    "ResetPasswordResponse",
]
