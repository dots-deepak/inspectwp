"""UserRepository — data access for `users`.

WHY IT EXISTS
    Authentication, registration, and profile features all need the same
    handful of user lookups. Centralizing them means email normalization
    happens in exactly one place — and email lookup is a correctness-critical
    path, because two users differing only in case must not both register.

RESPONSIBILITY
    Row access for `users`. It does NOT hash passwords, issue tokens, verify
    credentials, or decide whether a user may log in. Step 5 owns all of that;
    this module only reads and writes rows.

CLEAN ARCHITECTURE
    Innermost data layer. `password_hash` is a column it stores verbatim —
    the repository never learns what a plaintext password is.

BEST PRACTICES
    Case-insensitive email matching, mirroring the storage rule in users.md,
    so lookup and uniqueness agree.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select

from app.models.enums import UserStatus
from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User
    default_sort = "-created_at"
    #: Only indexed columns — docs/04_API/PAGINATION.md §8.3.
    #: `idx_users_created_at`, `idx_users_status`, `idx_users_last_login_at`.
    sortable_fields = frozenset({"created_at", "status", "last_login_at", "id"})

    async def get_by_email(self, email: str, *, include_deleted: bool = False) -> User | None:
        """Look up by email, case-insensitively.

        WHY `lower()` ON BOTH SIDES. An email address is case-insensitive in
        practice, and a case-sensitive lookup means `Alice@example.com` and
        `alice@example.com` are different accounts — which is both a
        registration bug and an account-takeover vector, since a victim may be
        unable to tell which one is theirs.

        This must stay consistent with whatever unique index enforces it. If
        the column is not stored pre-normalized, the index must be a functional
        one on `lower(email)`, or this query cannot use it and degrades to a
        sequential scan on the login path.
        """
        statement = self._base_select(include_deleted=include_deleted).where(
            func.lower(User.email) == email.strip().lower()
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def email_exists(self, email: str) -> bool:
        """Whether an account holds this address, INCLUDING soft-deleted ones.

        Deliberately includes deleted rows. A soft-deleted user still occupies
        the address as far as the unique index is concerned, so ignoring them
        here would let registration proceed and then fail on the INSERT with a
        constraint violation instead of a clear message.

        CALLERS ON PUBLIC ENDPOINTS MUST NOT ECHO THIS RESULT. Reporting "that
        email is taken" to an unauthenticated caller is a user-enumeration
        oracle (docs/08_SECURITY/AUTHENTICATION.md). This method answers the
        question truthfully; deciding who may hear the answer is Step 5's.
        """
        statement = select(User.id).where(func.lower(User.email) == email.strip().lower()).limit(1)
        result = await self.session.execute(statement)
        return result.first() is not None

    async def list_by_status(self, status: UserStatus, *, limit: int = 100) -> list[User]:
        """Users in a given lifecycle state — administrative queries."""
        return await self.get_all(filters={"status": status}, limit=limit)

    async def record_login(self, user: User) -> User:
        """Stamp a successful login.

        NON-CRITICAL BY DESIGN. Pair it with `safe_commit()`: a failed
        `last_login_at` write must never fail the login itself, because the
        authentication decision has already been made correctly and the user's
        access does not depend on the statistic.

        The increment is in Python rather than SQL because logins for one user
        do not race in practice. A shared counter would need
        `login_count + 1` evaluated server-side to be correct under
        concurrency.
        """
        user.last_login_at = datetime.now(UTC)
        user.login_count = (user.login_count or 0) + 1
        await self.session.flush()
        return user

    async def mark_email_verified(self, user: User) -> User:
        """Record email verification. The TOKEN check belongs to Step 5."""
        user.is_email_verified = True
        user.email_verified_at = datetime.now(UTC)
        await self.session.flush()
        return user

    async def get_with_profile(self, user_id: UUID) -> User | None:
        """Fetch a user and eagerly load the profile in one round trip.

        Models declare `lazy="raise"`, so touching an unloaded relationship
        raises rather than silently emitting a query. That is deliberate: an
        implicit lazy load inside a response serializer is the classic N+1, and
        under async SQLAlchemy it is worse than slow — it raises
        `MissingGreenlet` at serialization time, far from its cause.

        Eager loading must therefore be explicit, which makes every extra query
        visible in the code that asked for it.
        """
        from sqlalchemy.orm import selectinload

        statement = (
            self._base_select().where(User.id == user_id).options(selectinload(User.profile))
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()


__all__ = ["UserRepository"]
