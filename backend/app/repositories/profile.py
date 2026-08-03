"""ProfileRepository — data access for `profiles`.

WHY IT EXISTS
    A profile is one row per user holding presentation preferences (theme,
    timezone, notification toggles). Its access pattern is almost entirely
    "fetch by user_id", which is a different key from the primary key and
    therefore worth naming once rather than repeating.

RESPONSIBILITY
    Row access for `profiles`. It does not validate a timezone string, decide
    a default theme, or send a notification.

CLEAN ARCHITECTURE
    Data layer. Profiles carry no security semantics — no permission or scan
    behaviour depends on them — so nothing here is authorization-sensitive
    beyond scoping to the owning user.

BEST PRACTICES
    `get_or_create` is written to be safe under concurrency rather than merely
    convenient; see its docstring.
"""

from __future__ import annotations

from uuid import UUID

from app.models.profile import Profile
from app.repositories.base import BaseRepository


class ProfileRepository(BaseRepository[Profile]):
    model = Profile
    default_sort = "-created_at"
    sortable_fields = frozenset({"created_at", "id"})

    async def get_by_user_id(self, user_id: UUID) -> Profile | None:
        """Fetch the profile belonging to a user.

        `profiles.user_id` is unique — one profile per user — so this is a
        single-row lookup, not a collection query.
        """
        statement = self._base_select().where(Profile.user_id == user_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def get_or_create(self, user_id: UUID, **defaults: object) -> Profile:
        """Return the user's profile, creating it if absent.

        THE RACE IS REAL AND IS HANDLED BY THE DATABASE, NOT BY THIS CODE. Two
        concurrent requests can both observe "no profile" and both attempt an
        INSERT. The check-then-act pattern below cannot prevent that — nothing
        in application code can.

        What makes it correct is the UNIQUE constraint on `user_id`: the second
        INSERT fails, `create()` translates it to `ResourceConflictError`, and
        this method re-reads instead of propagating. The database arbitrates,
        which is the only participant that can.

        This is DATABASE_SCHEMA.md §13 in practice — "Business rules should
        never rely solely on application logic."
        """
        from app.exceptions.database import ResourceConflictError

        existing = await self.get_by_user_id(user_id)
        if existing is not None:
            return existing

        try:
            return await self.create(user_id=user_id, **defaults)
        except ResourceConflictError:
            # Another transaction won. Its row is the correct one.
            profile = await self.get_by_user_id(user_id)
            if profile is None:
                # The conflict was on some OTHER constraint, so re-raising is
                # right — swallowing it would hide a genuine failure.
                raise
            return profile


__all__ = ["ProfileRepository"]
