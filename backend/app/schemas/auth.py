"""Authentication request and response schemas.

PURPOSE
    Define the wire contract for `/api/v1/auth`, matching
    docs/04_API/AUTHENTICATION.md §6 to §11 field for field.

RESPONSIBILITIES
    Shape and validate input; shape output. No business logic, no database
    access, no hashing.

SECURITY CONSIDERATIONS
    * `extra="forbid"` on every request model. An unexpected field is rejected
      rather than ignored, so a client sending `{"role": "administrator"}` to
      register gets a 422 instead of having it silently dropped — and so a
      typo'd field name never passes silently as a default.
    * `SecretStr` for passwords, so a password cannot be printed by an
      accidental `repr()` of a request model in a log or a traceback.
    * Response models never contain `password_hash`, tokens the caller did not
      earn, or another user's data. They are built explicitly rather than by
      dumping an ORM object, so a column added later cannot leak by default.
    * Email is normalised to lowercase at the schema boundary, so every layer
      below sees one canonical form and lookup cannot disagree with the
      uniqueness constraint.

BEST PRACTICES
    Password policy lives in `core/password_policy.py` and is CALLED here, not
    duplicated. Registration and reset therefore cannot drift apart.

WHY THIS ARCHITECTURE
    Validation at the edge means the service layer receives values that are
    already well-formed, and the 422 for malformed input is produced once by
    FastAPI rather than by hand-written checks scattered through handlers.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from app.core.password_policy import MAX_LENGTH, MIN_LENGTH, validate_password
from app.models.enums import ClientType, UserRole, UserStatus


class _Request(BaseModel):
    """Base for request bodies.

    `extra="forbid"` is the important setting. Pydantic's default silently
    ignores unknown fields, which means a client that misspells `password` as
    `passwrod` gets "field required" for password — confusing but survivable —
    while a client sending a field the API does not accept gets no signal at
    all that it was disregarded.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ── Registration ──────────────────────────────────────────────────────


class RegisterRequest(_Request):
    """`POST /auth/register` — §6.1."""

    email: EmailStr = Field(
        max_length=254,
        description="RFC 5322. Normalised to lowercase. Must be unique.",
    )
    password: SecretStr = Field(
        min_length=MIN_LENGTH,
        max_length=MAX_LENGTH,
        description=f"{MIN_LENGTH}-{MAX_LENGTH} characters. No composition rules (§6.2).",
    )
    display_name: str | None = Field(
        default=None, min_length=1, max_length=100, description="1-100 characters."
    )
    accepted_terms: bool = Field(description="Must be true — §6.1.")

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        """Lowercase — §6.1 and docs/03_DATABASE/users.md §6.

        NORMALISING HERE, AT THE BOUNDARY, is what keeps lookup and uniqueness
        in agreement. If the schema accepted `Priya@Example.com` verbatim, the
        unique index would treat it as distinct from `priya@example.com` and
        the same person could register twice.
        """
        return value.strip().lower()

    @field_validator("accepted_terms")
    @classmethod
    def _must_accept(cls, value: bool) -> bool:
        """§6.1 requires `true`.

        Enforced rather than merely recorded: an account created without
        acceptance is a contractual problem that surfaces long after the fact,
        and the field is worthless if `false` is accepted.
        """
        if not value:
            raise ValueError("The terms of service must be accepted.")
        return value

    @field_validator("display_name")
    @classmethod
    def _reject_html(cls, value: str | None) -> str | None:
        """§6.1: "HTML rejected".

        A display name is rendered in the application shell and in reports.
        Output encoding (docs/08_SECURITY/OUTPUT_ENCODING.md) is the control
        that makes rendering safe; rejecting angle brackets at input is defence
        in depth, and costs a user nothing real — `<` has no place in a name.
        """
        if value and ("<" in value or ">" in value):
            raise ValueError("Display name must not contain HTML.")
        return value

    def policy_violations(self) -> list[str]:
        """Run the full policy, including the checks Pydantic cannot express.

        Length is enforced by `Field` above; the SIMILARITY check needs the
        email and display name from the same payload, which a field validator
        cannot see. This is called by the service, which raises
        `WeakPasswordError` with the specific rules — §16 requires naming them.
        """
        violations = validate_password(
            self.password.get_secret_value(),
            email=self.email,
            display_name=self.display_name,
        )
        return [v.rule for v in violations]


class RegisterResponse(BaseModel):
    """`201 Created` — §6.3.

    NO TOKENS, and this is a deliberate divergence from the Step 5 brief,
    which asked registration to "Return JWT". §6.3 states: "Registration
    returns no tokens. The client is expected to call `/auth/login`.
    Separating the two keeps one code path for session creation and prevents a
    partially initialized session existing during the transaction."

    One code path for session creation is the substantive part. Minting tokens
    here would duplicate refresh-token creation, cookie handling, and audit
    logging — and the duplicate would be the one that drifts.
    """

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    email: str
    display_name: str | None
    role: UserRole
    status: UserStatus
    email_verified: bool
    created_at: datetime


# ── Login ─────────────────────────────────────────────────────────────


class LoginRequest(_Request):
    """`POST /auth/login` — §7.1."""

    email: EmailStr = Field(max_length=254, description="Case-insensitive.")
    password: SecretStr = Field(
        # NO `min_length` HERE, unlike registration.
        #
        # Rejecting a short password at login with a 422 would tell an attacker
        # that the policy minimum is 12 — but worse, it would give a DIFFERENT
        # response for a short guess than for a long wrong one, which is a
        # timing and status oracle on the login endpoint. Every wrong password
        # must fail identically (§7.4).
        max_length=MAX_LENGTH,
        description="Never logged.",
    )
    client_type: ClientType = Field(
        default=ClientType.BROWSER,
        description="`browser` gets an HttpOnly cookie; `service` gets the token in the body (§3.4).",
    )

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class AuthenticatedUser(BaseModel):
    """The user object embedded in the login response — §7.2.

    Embedded "so the frontend can render an authenticated shell without a
    second request" (§7.2). Deliberately a small, fixed set of fields rather
    than the full user resource, which lives at `/users/me`.
    """

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    email: str
    display_name: str | None
    role: UserRole
    status: UserStatus
    email_verified: bool


class TokenResponse(BaseModel):
    """Login and refresh response — §7.2, §7.3, §8.3.

    `refresh_token` is present ONLY for `client_type=service` (§7.3). For a
    browser it is `None` and travels as an HttpOnly cookie instead, because
    §3.4 keeps long-lived credentials out of reach of any script on the
    origin. Returning it in the body to a browser would defeat that entirely.

    `user` is present on login and absent on refresh (§8.3).
    """

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: str = "Bearer"
    expires_in: int = Field(description="Access token lifetime in seconds.")
    refresh_token: str | None = Field(
        default=None, description="Service clients only — §7.3. Never sent to browsers."
    )
    refresh_expires_in: int | None = Field(default=None, description="Service clients only.")
    user: AuthenticatedUser | None = Field(default=None, description="Login only, not refresh.")


# ── Refresh ───────────────────────────────────────────────────────────


class RefreshRequest(_Request):
    """`POST /auth/refresh` — §8.1.

    The body is OPTIONAL. Browser clients present the cookie automatically and
    send nothing; service clients send the token here. One endpoint serves
    both, so the field is nullable rather than there being two routes.
    """

    refresh_token: str | None = Field(
        default=None,
        max_length=256,
        description="Service clients only. Browser clients use the cookie.",
    )


# ── Current user ──────────────────────────────────────────────────────


class ProfileSummary(BaseModel):
    """Profile fields returned with `/auth/me`.

    A SUMMARY, not the whole profile resource. `/auth/me` answers "who am I
    and what should the shell look like"; the full profile with every
    notification toggle lives at `/users/me/profile` and is Step 6's.
    """

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    first_name: str | None = None
    last_name: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    timezone: str | None = None
    language: str | None = None
    theme: str | None = None


class CurrentUserResponse(BaseModel):
    """`GET /auth/me` — user and profile.

    Step 5 requires this endpoint to return "User, Profile". The profile is
    nullable in the model even though §6.4 makes registration create one
    transactionally, because an account created before that invariant existed
    — or by a fixture — would otherwise 500 on a read. Failing to render a
    profile is not worth failing the request.
    """

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    email: str
    display_name: str | None
    role: UserRole
    status: UserStatus
    email_verified: bool
    created_at: datetime
    last_login_at: datetime | None
    profile: ProfileSummary | None


__all__ = [
    "AuthenticatedUser",
    "CurrentUserResponse",
    "LoginRequest",
    "ProfileSummary",
    "RefreshRequest",
    "RegisterRequest",
    "RegisterResponse",
    "TokenResponse",
]
