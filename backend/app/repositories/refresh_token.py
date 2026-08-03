"""RefreshTokenRepository — data access for `refresh_tokens`.

PURPOSE
    Look up, rotate, and revoke refresh tokens. These are credential
    operations, so the query shapes matter more than usual: a lookup that
    matches too broadly is an authentication bypass.

RESPONSIBILITIES
    Row access only. It does NOT decide whether a token is valid, detect
    reuse, or mint replacements — those are decisions, and they live in
    `services/auth.py`. This layer answers "what does the database say".

SECURITY CONSIDERATIONS
    * LOOKUP IS BY HASH, NEVER BY PLAINTEXT. The plaintext never reaches a
      query, so it cannot reach a query log or a slow-query report.
    * Family revocation is one indexed UPDATE, so "log out everywhere" cannot
      partially fail — it either revokes the session or it does not.
    * Revocation always records a REASON. §4.3 stores it because the reasons
      demand different follow-up: `reuse_detected` notifies the account owner,
      `logout` does not.

BEST PRACTICES
    No `delete()` for revocation. A revoked token is retained so the audit
    trail survives — deleting it would erase the evidence that a session was
    terminated for security reasons, which is exactly the record an incident
    review needs.

WHY THIS ARCHITECTURE
    Keeping the decisions out of here means reuse detection is written once,
    in one readable place, rather than being implied by which repository method
    a caller happened to choose.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import update

from app.models.enums import ClientType, RevocationReason
from app.models.refresh_token import RefreshToken
from app.repositories.base import BaseRepository


class RefreshTokenRepository(BaseRepository[RefreshToken]):
    model = RefreshToken
    default_sort = "-created_at"
    sortable_fields = frozenset({"created_at", "last_used_at", "expires_at", "id"})

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Find a token row by its SHA-256 hash.

        THE ONLY LOOKUP PATH, and it deliberately does not filter on
        `revoked_at`, `consumed_at`, or `expires_at`.

        That looks wrong and is essential. §8.2's rotation flow needs to
        distinguish "no such token" from "revoked" from "expired" from
        "already consumed" — and the last one is REUSE DETECTION, the security
        event the whole design exists to catch. A query that returned only
        live tokens would make a replayed token indistinguishable from a
        fabricated one, and the family would never be revoked.
        """
        rows = await self.get_all(filters={"token_hash": token_hash}, limit=1)
        return rows[0] if rows else None

    async def create_for_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        token_hash: str,
        expires_at: datetime,
        session_expires_at: datetime,
        client_type: ClientType,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> RefreshToken:
        """Persist a newly issued token.

        `session_expires_at` is passed in rather than computed here because it
        must be COPIED FORWARD unchanged through every rotation — §8.4's
        absolute ceiling is measured from the original login. Recomputing it
        per token would make each rotation extend the ceiling, and the session
        would never end.
        """
        now = datetime.now(UTC)
        return await self.create(
            user_id=user_id,
            session_id=session_id,
            token_hash=token_hash,
            issued_at=now,
            expires_at=expires_at,
            session_expires_at=session_expires_at,
            client_type=client_type,
            # Bounded at the column width. A user agent is attacker-controlled
            # input, and passing an over-long value would raise a driver error
            # rather than being silently truncated.
            user_agent=user_agent[:512] if user_agent else None,
            ip_address=ip_address,
            last_used_at=now,
        )

    async def mark_consumed(self, token: RefreshToken, replacement: RefreshToken) -> RefreshToken:
        """Mark a token used and link it to its successor.

        `replaced_by_id` is what makes §8.5's grace window implementable. When
        two browser tabs refresh simultaneously the loser presents a
        just-consumed token, and returning ITS SUCCESSOR is what distinguishes
        a tab race from theft. Without the link, the only options are to reject
        (logging the user out for using their own application normally) or to
        accept blindly (which is the theft case).
        """
        token.consumed_at = datetime.now(UTC)
        token.replaced_by_id = replacement.id
        await self.session.flush()
        return token

    async def revoke(self, token: RefreshToken, reason: RevocationReason) -> RefreshToken:
        """Revoke a single token.

        Idempotent: re-revoking keeps the ORIGINAL timestamp and reason. The
        first revocation is the one that explains what happened, and
        overwriting `reuse_detected` with a later `logout` would destroy the
        security record.
        """
        if token.revoked_at is None:
            token.revoked_at = datetime.now(UTC)
            token.revocation_reason = reason
            await self.session.flush()
        return token

    async def revoke_session_family(self, session_id: UUID, reason: RevocationReason) -> int:
        """Revoke every token in one session family. Returns the row count.

        ONE UPDATE, NOT A LOOP. This runs on reuse detection (§8.2), where a
        credential is known to be compromised — a per-row loop could fail
        partway and leave some of the family live, which is the one outcome
        this operation must not produce.

        `revoked_at IS NULL` in the predicate preserves earlier revocation
        reasons rather than overwriting them.
        """
        statement = (
            update(RefreshToken)
            .where(
                RefreshToken.session_id == session_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC), revocation_reason=reason)
        )
        result = await self.session.execute(statement)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def revoke_all_for_user(self, user_id: UUID, reason: RevocationReason) -> int:
        """Revoke every token for a user. Returns the row count.

        Backs logout-all (§11.2) and the password-reset side effect (§9.3):
        "A password reset is the standard response to suspected compromise, so
        it must terminate all existing access."
        """
        statement = (
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC), revocation_reason=reason)
        )
        result = await self.session.execute(statement)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def list_active_sessions(self, user_id: UUID) -> list[RefreshToken]:
        """Live sessions for the session-management view — §11.3.

        Returns the CURRENT token of each family. A user with a month-old
        session has rotated it hundreds of times, and showing every rotation
        would present hundreds of rows for one device — making the view
        useless for its actual purpose, which is spotting a device you do not
        recognise.
        """
        now = datetime.now(UTC)
        rows = await self.get_all(filters={"user_id": user_id}, sort="-created_at")
        return [
            row
            for row in rows
            if row.revoked_at is None and row.consumed_at is None and row.expires_at > now
        ]

    async def touch(self, token: RefreshToken, ip_address: str | None = None) -> RefreshToken:
        """Record use, for the session-management display."""
        token.last_used_at = datetime.now(UTC)
        if ip_address:
            token.ip_address = ip_address
        await self.session.flush()
        return token

    async def purge_expired(self, *, before: datetime | None = None) -> int:
        """Delete tokens that expired before a cutoff. Returns the count.

        HARD DELETE, and the only one in the repository layer. A refresh token
        past its expiry is inert — it cannot authenticate anything — so
        retaining it stores a credential hash for no benefit.

        Not called automatically. Retention is an operational decision, so this
        exists to be driven by a scheduled job rather than firing as a side
        effect of a user request.
        """
        from sqlalchemy import delete

        cutoff = before or datetime.now(UTC)
        statement = delete(RefreshToken).where(RefreshToken.expires_at < cutoff)
        result = await self.session.execute(statement)
        await self.session.flush()
        return int(result.rowcount or 0)


__all__ = ["RefreshTokenRepository"]
