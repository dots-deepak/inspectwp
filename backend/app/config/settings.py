"""Application configuration — the single place the environment is read.

All configuration comes from the environment
(docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §11). No other module calls
`os.environ`, for four reasons set out in
docs/10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md §3.2: a misspelled variable
fails at startup rather than at first use, types are parsed once, validation
lives in one place, and the Phase 3 migration to a secret manager touches
one module instead of every call site.

Validation FAILS THE PROCESS rather than warning
(docs/10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md §8.2). A service that starts
successfully while misconfigured is the worst available outcome, because
everything appears to work.
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AliasChoices,
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["local", "ci", "staging", "production"]

# ── .env discovery ────────────────────────────────────────────────────
# Resolved from THIS FILE's location, never from the current working
# directory. A bare `env_file=".env"` is CWD-relative, which silently changes
# meaning depending on where a command is invoked from:
#
#   docker compose  runs at the repo root  -> finds  <root>/.env
#   alembic         runs at backend/       -> finds  backend/.env
#   uvicorn         runs at backend/       -> finds  backend/.env
#
# `.env.example` lives at the repo root, so copying it to `.env` there — the
# obvious move — would leave Alembic and uvicorn unable to see it, failing
# with "SECRET_KEY: Field required" and no hint that the file exists one
# directory up.
#
# settings.py is at <root>/backend/app/config/settings.py, so:
#   parents[0]=config  parents[1]=app  parents[2]=backend  parents[3]=<root>
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Both are checked. pydantic-settings applies them in order and LATER files
# win, so a backend-local .env overrides the shared root one — useful for a
# developer overriding a single value without touching the shared file.
# Neither needs to exist: real environment variables take precedence over
# both, which is how the Docker containers are configured
# (docker-compose passes env_file at the container level).
_ENV_FILES = (_REPO_ROOT / ".env", _BACKEND_DIR / ".env")

#: Rejected outright at startup. docs/10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md §8.1 step 4.
#: A plausible-looking example value gets copied into production by someone in
#: a hurry; rejecting placeholders means that mistake cannot survive a deploy.
_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "changeme",
        "change_me",
        "secret",
        "password",
        "test",
        "example",
        "your-secret-key",
        "insecure",
    }
)

#: docs/08_SECURITY/PASSWORD_POLICY.md §4.1 — floors enforced at startup (§4.5).
#: Reviewed annually and on any hardware change (§5.4).
ARGON2_MEMORY_FLOOR_KIB = 32768
ARGON2_TIME_FLOOR = 2
ARGON2_PARALLELISM_FLOOR = 1


class Settings(BaseSettings):
    """Typed, validated configuration. Constructed once — see `get_settings()`."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── Application identity ──────────────────────────────────────────
    APP_NAME: str = "InspectWP"
    APP_VERSION: str = "0.1.0"

    # Mandatory major version segment. There is no unversioned alias —
    # docs/04_API/API_GUIDELINES.md §4.1, docs/04_API/VERSIONING.md.
    API_PREFIX: str = "/api/v1"

    ENVIRONMENT: Environment = "local"
    DEBUG: bool = False
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # ── URLs ──────────────────────────────────────────────────────────
    API_BASE_URL: str = "http://localhost:8000"
    APP_BASE_URL: str = "http://localhost:3000"

    # `NoDecode` is required: without it pydantic-settings tries to JSON-parse
    # the raw environment value BEFORE any validator runs, so a plain
    # comma-separated list raises before `_split_csv` is ever reached. .env
    # cannot express a JSON array conveniently, so CSV is the usable form.
    #
    # Exact-match list. A wildcard cannot be combined with credentialed
    # requests and is refused below — docs/08_SECURITY/API_SECURITY.md §5.2.
    CORS_ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # CIDRs whose X-Forwarded-For entries are trusted. Required outside local:
    # an empty set silently either buckets every user together or trusts
    # attacker-supplied headers — docs/08_SECURITY/API_SECURITY.md §12.4.
    TRUSTED_PROXIES: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # ── Email ─────────────────────────────────────────────────────────
    #
    # SMTP RATHER THAN A PROVIDER SDK. `SECRETS_MANAGEMENT.md` §4.2 names
    # `SMTP_PASSWORD` as the transactional-email secret, so SMTP is the documented
    # transport — and every provider worth using (SES, SendGrid, Postmark, Resend)
    # speaks it. Choosing one of their SDKs would add a dependency, a second auth
    # scheme, and a migration the day the contract changes; choosing SMTP makes the
    # provider a configuration value.
    #
    # DISABLED BY DEFAULT. An unconfigured deployment must not attempt to send —
    # a half-configured mailer that raises on every password reset is worse than
    # one that plainly is not sending, because the first looks like an outage.
    EMAIL_ENABLED: bool = False
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    #: STARTTLS on the standard submission port. Turned off only for a local
    #: catcher such as MailHog, which speaks plain SMTP on 1025.
    SMTP_USE_TLS: bool = True
    SMTP_TIMEOUT_SECONDS: int = 15

    EMAIL_FROM: str = "noreply@inspectwp.com"
    EMAIL_FROM_NAME: str = "InspectWP"

    #: Where the links in emails point. NOT derived from the request — a
    #: password-reset link built from a caller-supplied `Host` header is a
    #: redirect to an attacker's site carrying a live credential.
    FRONTEND_BASE_URL: str = "http://localhost:3000"

    # ── Datastores ────────────────────────────────────────────────────
    DATABASE_URL: PostgresDsn

    # Redis is an AUTHENTICATION DEPENDENCY, not a cache: the token denylist
    # check fails closed, so Redis being down stops authenticated requests
    # entirely — docs/10_DEPLOYMENT/REDIS.md §1, §8.4.
    REDIS_URL: RedisDsn

    # Two logical databases so eviction policy can differ per namespace:
    # DB 0 = Celery, DB 1 = application — docs/10_DEPLOYMENT/REDIS.md §4.2.
    REDIS_APP_DB: int = Field(default=1, ge=0, le=15)

    CELERY_BROKER_URL: RedisDsn | None = None
    CELERY_RESULT_BACKEND: RedisDsn | None = None

    # ── Connection pool ───────────────────────────────────────────────
    # docs/10_DEPLOYMENT/DATABASE.md §6.1. Totals must stay below the
    # server's max_connections — §6.2 budgets 78 of 100.
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0, le=25)
    DB_POOL_TIMEOUT: int = Field(default=10, ge=1, le=60)
    DB_POOL_RECYCLE: int = Field(default=1800, ge=60)
    DB_ECHO: bool = False

    # ── Secrets ───────────────────────────────────────────────────────
    # General-purpose signing (cursors, signed values). ≥32 bytes.
    # docs/10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md §6.1.
    SECRET_KEY: SecretStr

    # Token signing. Was optional in Step 2 because authentication did not
    # exist; STEP 5 MAKES IT REQUIRED — a validator below rejects startup
    # without it, rather than letting the application boot and fail on the
    # first login.
    #
    # It MUST differ from SECRET_KEY — §6.2, and docs/08_SECURITY/ENCRYPTION.md
    # §8.2: no key serves two purposes, or rotating one function's key breaks
    # the other.
    JWT_SECRET_KEY: SecretStr | None = None

    # Documented name is ACCESS_TOKEN_MINUTES (§6.4); ACCESS_TOKEN_EXPIRE_MINUTES
    # is accepted as an alias so both spellings resolve to one field.
    #
    # 15 minutes — docs/04_API/AUTHENTICATION.md §3.2. It bounds the window in
    # which a stolen token is useful, and §3.1 accepts the consequence: a
    # revoked user keeps a valid access token for at most this long, because
    # the alternative is a database round trip on every request.
    ACCESS_TOKEN_MINUTES: int = Field(
        default=15,
        ge=1,
        le=60,
        validation_alias=AliasChoices("ACCESS_TOKEN_MINUTES", "ACCESS_TOKEN_EXPIRE_MINUTES"),
    )

    # ── Refresh tokens and session lifetime — §3.2, §8.4 ──────────────
    # 30 days, SLIDING: each rotation issues a token expiring 30 days from
    # issuance, so an actively used session never prompts for login.
    REFRESH_TOKEN_DAYS: int = Field(default=30, ge=1, le=90)

    # Absolute ceiling from the ORIGINAL login, regardless of activity (§8.4).
    # Without it, sliding expiry means a session that is used daily never ends
    # — so a credential stolen once stays valid indefinitely.
    SESSION_ABSOLUTE_DAYS: int = Field(default=180, ge=1, le=365)

    # Grace window after a refresh token is consumed, during which the
    # immediately-succeeding token is returned instead of triggering reuse
    # detection (§8.5). Two browser tabs refreshing at once would otherwise be
    # indistinguishable from theft and would log the user out.
    #
    # Short by design: long enough for a tab race, too short for an attacker
    # to depend on.
    REFRESH_GRACE_SECONDS: int = Field(default=10, ge=0, le=60)

    # ── JWT claim validation — §4.1 ───────────────────────────────────
    # `iss` and `aud` are validated on EVERY request. They are what stops a
    # token minted by a different service — or for a different audience —
    # being accepted here, which matters once Phase 3 SSO introduces more than
    # one issuer.
    JWT_ISSUER: str = "https://api.inspectwp.com"
    JWT_AUDIENCE: str = "inspectwp-api"

    # Identifies the signing key in the `kid` header, so keys can be rotated
    # without invalidating outstanding tokens (§4.1). Phase 3 moves to RS256
    # with a published JWKS; `kid` exists now so that migration is additive.
    JWT_ACTIVE_KID: str = "2026-07-a"

    # ── Login lockout — §7.4, RATE_LIMITING.md §6 ─────────────────────
    # Ten consecutive failures for ONE EMAIL trigger a lockout; a successful
    # login clears the counter.
    LOGIN_MAX_ATTEMPTS: int = Field(default=10, ge=1, le=100)
    LOGIN_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)

    # ── Password hashing floors ───────────────────────────────────────
    # Not secrets: they travel in the PHC string beside every hash, so their
    # secrecy contributes nothing while their correctness contributes
    # everything — docs/08_SECURITY/SECRETS_MANAGEMENT.md §5.3.
    ARGON2_MEMORY_COST: int = Field(default=65536, ge=ARGON2_MEMORY_FLOOR_KIB)
    ARGON2_TIME_COST: int = Field(default=3, ge=ARGON2_TIME_FLOOR)
    ARGON2_PARALLELISM: int = Field(default=4, ge=ARGON2_PARALLELISM_FLOOR)

    # ─────────────────────────────────────────────────────────────────
    # Validators
    # ─────────────────────────────────────────────────────────────────

    @field_validator("CORS_ALLOWED_ORIGINS", "TRUSTED_PROXIES", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept a comma-separated string, since .env cannot express a list."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("CORS_ALLOWED_ORIGINS")
    @classmethod
    def _reject_cors_wildcard(cls, origins: list[str]) -> list[str]:
        """`*` cannot accompany credentialed requests and is never emitted.

        docs/08_SECURITY/API_SECURITY.md §5.2 — the wildcard is structurally
        unavailable because the refresh cookie requires credentialed requests.
        Prefix and suffix matching are also rejected (§5.3): suffix matching on
        `inspectwp.com` matches `evil-inspectwp.com`.
        """
        for origin in origins:
            if "*" in origin:
                raise ValueError(
                    f"CORS_ALLOWED_ORIGINS may not contain a wildcard: {origin!r}. "
                    "Origins are matched exactly (API_SECURITY.md §5.3)."
                )
        return origins

    @field_validator("SECRET_KEY", "JWT_SECRET_KEY")
    @classmethod
    def _validate_secret(cls, secret: SecretStr | None) -> SecretStr | None:
        """Enforce length and reject placeholders.

        Failure names the VARIABLE, never the value: startup output reaches CI
        logs and deployment consoles — docs/10_DEPLOYMENT/
        ENVIRONMENT_VARIABLES.md §8.3.
        """
        if secret is None:
            return None
        raw = secret.get_secret_value()
        if len(raw.encode("utf-8")) < 32:
            raise ValueError("must be at least 32 bytes; generate with `openssl rand -base64 32`")
        if raw.strip().lower() in _PLACEHOLDERS or "CHANGE_ME" in raw:
            raise ValueError("is set to a placeholder value and must be replaced")
        return secret

    @model_validator(mode="after")
    def _validate_cross_field(self) -> Settings:
        """Checks that span more than one variable.

        Each one exists because its failure is otherwise SILENT
        (docs/10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md §8.5–§8.6).
        """
        # DEBUG in production leaks stack traces containing connection strings,
        # and debug mode is exactly what someone enables mid-incident.
        # docs/08_SECURITY/SECRETS_MANAGEMENT.md §8.2.
        if self.ENVIRONMENT == "production" and self.DEBUG:
            raise ValueError("DEBUG must be false when ENVIRONMENT=production")

        # STEP 5 MAKES THIS REQUIRED. Authentication now exists, so a missing
        # signing key is not a deferred feature — it is an application that
        # boots successfully and then fails on the first login attempt, in
        # production, with an error nobody reproduced in staging because
        # staging had the variable set.
        #
        # Refusing to start converts that into a deployment that never rolls
        # out — ENVIRONMENT_VARIABLES.md §8.2's rule that a warning about
        # missing security configuration is a warning nobody reads.
        if self.JWT_SECRET_KEY is None:
            raise ValueError(
                "JWT_SECRET_KEY is required now that authentication is implemented "
                "(docs/04_API/AUTHENTICATION.md §4.1). Generate one with: "
                "openssl rand -base64 32"
            )

        # Reusing one key for two purposes works fine until a rotation breaks
        # the other function — docs/08_SECURITY/ENCRYPTION.md §8.2.
        if self.SECRET_KEY.get_secret_value() == self.JWT_SECRET_KEY.get_secret_value():
            raise ValueError("SECRET_KEY and JWT_SECRET_KEY must differ")

        # An empty trusted-proxy set produces no error and no symptom.
        if self.ENVIRONMENT in ("staging", "production") and not self.TRUSTED_PROXIES:
            raise ValueError(
                "TRUSTED_PROXIES must not be empty outside local/ci: an unset value "
                "means per-IP limits either bucket every user together or trust "
                "client-supplied headers (API_SECURITY.md §12.4)"
            )

        # verify-full checks the chain AND the hostname. `require` encrypts and
        # accepts any certificate — docs/08_SECURITY/ENCRYPTION.md §4.3.
        if self.ENVIRONMENT == "production" and "verify-full" not in str(self.DATABASE_URL):
            raise ValueError("DATABASE_URL must use sslmode=verify-full in production")

        return self

    # ─────────────────────────────────────────────────────────────────
    # Derived values
    # ─────────────────────────────────────────────────────────────────

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def celery_broker(self) -> str:
        """Celery broker URL, defaulting to logical DB 0."""
        return str(self.CELERY_BROKER_URL or self.REDIS_URL)

    @property
    def celery_backend(self) -> str:
        return str(self.CELERY_RESULT_BACKEND or self.celery_broker)

    @property
    def app_redis_url(self) -> str:
        """Application Redis URL, pinned to the non-Celery logical database."""
        base = str(self.REDIS_URL).rstrip("/")
        if base.count("/") > 2:  # scheme://host:port/db
            base = base.rsplit("/", 1)[0]
        return f"{base}/{self.REDIS_APP_DB}"

    def secret_fingerprints(self) -> dict[str, str]:
        """Truncated SHA-256 of each critical secret — never the value.

        Enough to confirm WHICH secret is loaded and which environment it
        belongs to; useless to anyone reading the log. Identical fingerprints
        between staging and production mean environment separation has failed
        and a staging token would authenticate against production.
        docs/08_SECURITY/SECRETS_MANAGEMENT.md §13.4, §11.4.
        """
        import hashlib

        out: dict[str, str] = {}
        for name in ("SECRET_KEY", "JWT_SECRET_KEY"):
            secret: SecretStr | None = getattr(self, name)
            if secret is not None:
                digest = hashlib.sha256(secret.get_secret_value().encode()).hexdigest()
                out[name.lower()] = f"sha256:{digest[:8]}"
        return out


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide Settings, constructing it on first call.

    Cached so the environment is parsed once. `lru_cache` also makes this a
    valid FastAPI dependency that can be overridden in tests via
    `app.dependency_overrides` — docs/01_ARCHITECTURE/
    DEVELOPMENT_BLUEPRINT.md §12.
    """
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        # Exit rather than warn. A warning about a weak signing key is a
        # warning nobody reads: the service starts, works, and is insecure
        # until someone notices — ENVIRONMENT_VARIABLES.md §8.2.
        print("FATAL: invalid configuration. The application will not start.\n", file=sys.stderr)
        for error in exc.errors():
            variable = ".".join(str(part) for part in error["loc"]) or "<root>"
            print(f"  {variable}: {error['msg']}", file=sys.stderr)
        print(
            "\nSee docs/10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md and .env.example.",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
