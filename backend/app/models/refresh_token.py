"""RefreshToken — the stateful half of the token model.

PURPOSE
    docs/04_API/AUTHENTICATION.md §3.1 splits the token model deliberately:
    access tokens are stateless JWTs verified by signature alone, refresh
    tokens are "opaque, stored server-side as hashes, and revocable".

    Revocation is the property that makes "log out everywhere" and
    credential-compromise response possible. A JWT cannot be revoked — that is
    the entire reason this table exists rather than a second signed token.

RESPONSIBILITIES
    Persist the attributes §4.3 enumerates: token hash, owning user, session
    family, lifetime bounds, consumption, revocation, client type, and the
    user agent and IP shown in session management.

SECURITY CONSIDERATIONS
    * ONLY A HASH IS STORED. §4.3: "A database disclosure therefore does not
      yield usable refresh tokens." A dump of this table is inert.
    * `consumed_at` is what makes reuse detection possible. Presenting an
      already-consumed token is treated as evidence of theft (§3.3), and the
      whole family is revoked.
    * `session_id` groups every rotation of one login, so revoking a family is
      one indexed UPDATE rather than a walk down a chain of tokens.
    * IP and user agent are stored to be SHOWN TO THE ACCOUNT OWNER (§11.3).
      They are truncated in application logs per the privacy rules, but the
      owner seeing their own sessions is what lets them spot a device they do
      not recognise.

BEST PRACTICES
    No `SoftDeleteMixin`. A revoked credential must actually stop working, and
    a `deleted_at` column would invite a query that forgets to filter it —
    which for a credential means it still authenticates.

WHY THIS ARCHITECTURE
    The alternative — self-contained refresh JWTs — removes this table and the
    lookup, and in exchange makes logout impossible. §3.1 accepts one database
    round trip on refresh (every 15 minutes) to gain revocation, while keeping
    the per-request path free of it.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ClientType, RevocationReason, pg_enum
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.user import User


class RefreshToken(Base, UUIDMixin, TimestampMixin):
    """One issued refresh token — docs/04_API/AUTHENTICATION.md §4.3."""

    __tablename__ = "refresh_tokens"

    # ── Ownership ─────────────────────────────────────────────────────
    # CASCADE, unlike most foreign keys in this schema. A refresh token has no
    # historical value — it is a live credential — so it should not outlive its
    # user the way scan history must.
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # ── The credential ────────────────────────────────────────────────
    # SHA-256 of the presented value, hex-encoded — 64 characters.
    #
    # WHY SHA-256 AND NOT ARGON2ID. This looks like an inconsistency with
    # PASSWORD_POLICY.md §4, and is not. A password is low-entropy and
    # human-chosen, so a stolen hash must be made expensive to attack. A
    # refresh token is 256 bits of cryptographic randomness (§4.3): brute
    # force is infeasible regardless of the hash's cost, so a slow KDF would
    # add latency to every refresh and buy nothing.
    #
    # UNIQUE so a lookup is an index probe, and so two tokens cannot collide.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    # The family identifier shared by every rotation of one login (§4.3).
    # NOT a foreign key — it names a logical grouping, not a row. Access tokens
    # carry it as the `sid` claim so a whole session can be denylisted at once.
    session_id: Mapped[UUID] = mapped_column(nullable=False)

    # ── Lifetime ──────────────────────────────────────────────────────
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # §8.4's absolute ceiling. Carried on every token in the family and copied
    # forward unchanged through rotations, so sliding expiry cannot extend a
    # session indefinitely. Without it a session used daily never ends, and a
    # credential stolen once stays valid forever.
    session_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # ── Rotation and revocation ───────────────────────────────────────
    # Set when this token is exchanged. A SECOND presentation is the signal
    # §3.3 acts on: "Presenting an already-consumed refresh token is treated as
    # evidence of theft."
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Points at the token issued in exchange for this one. Exists to serve
    # §8.5's grace window: when two browser tabs refresh simultaneously, the
    # loser presents a just-consumed token, and returning its successor is what
    # distinguishes a tab race from theft.
    replaced_by_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("refresh_tokens.id", ondelete="SET NULL"), nullable=True
    )

    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[RevocationReason | None] = mapped_column(
        pg_enum(RevocationReason, "revocation_reason"), nullable=True
    )

    # ── Client context (§4.3) ─────────────────────────────────────────
    client_type: Mapped[ClientType] = mapped_column(
        pg_enum(ClientType, "client_type"),
        nullable=False,
        default=ClientType.BROWSER,
        server_default=ClientType.BROWSER.value,
    )

    # Shown in session management (§11.3) so a user can recognise their own
    # devices. Bounded at 512: a user agent is attacker-controlled input, and
    # an unbounded string is an unbounded write.
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # INET rather than a string: PostgreSQL validates the value, stores it
    # compactly, and supports subnet operators for the anomaly detection §4.3
    # anticipates. A malformed address is rejected by the database rather than
    # stored and discovered later.
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)

    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── Relationships ─────────────────────────────────────────────────
    user: Mapped[User] = relationship(back_populates="refresh_tokens", lazy="raise")

    __table_args__ = (
        # The hot path: hash lookup on every refresh. Already covered by the
        # unique constraint; named here for intent.
        Index("idx_refresh_tokens_user_id", "user_id"),
        # Family revocation — "log out everywhere" and reuse detection both
        # update every row sharing a session.
        Index("idx_refresh_tokens_session_id", "session_id"),
        # Expiry sweep. A partial index over LIVE tokens only, because the
        # cleanup job asks "what is still valid and now past expiry" and never
        # asks about rows it already revoked. It stays small as revoked tokens
        # accumulate, since revoked rows are simply not in it.
        Index(
            "idx_refresh_tokens_active",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL AND consumed_at IS NULL"),
        ),
    )

    def __repr__(self) -> str:
        # NEVER the hash, even truncated. A repr reaches logs and debuggers,
        # and this object exists to keep a credential out of both.
        return f"<RefreshToken user={self.user_id} session={self.session_id}>"


__all__ = ["RefreshToken"]
