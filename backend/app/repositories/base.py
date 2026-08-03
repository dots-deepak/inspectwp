"""Generic repository — Step 4 Part 3.

WHY THIS MODULE EXISTS
----------------------
docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §5 places a Repository Layer
between business logic and PostgreSQL. Without one, `select()` statements
spread into services, and three things follow that are hard to reverse:

  1. Ownership filtering becomes a post-filter. `AUTHORIZATION.md §5.4`
     requires ownership to be a QUERY PREDICATE — the row must never be
     fetched — because a post-filter has already loaded another tenant's data
     into memory, where it reaches logs, error messages, and caches.
  2. Pagination is reimplemented per endpoint, and one of them uses OFFSET.
  3. Immutable tables acquire an `update()` call, because nothing stops one.

Centralizing data access makes each of those a single decision rather than a
per-endpoint one.

WHAT RESPONSIBILITY IT HAS
--------------------------
Fetching and persisting rows. Nothing else. It contains NO business logic:
no scoring, no scan orchestration, no permission decisions, no notifications.

The line is drawn precisely: a repository may take `owner_id` and apply it as
a predicate, but it may not DECIDE what `owner_id` should be. Applying the
filter is data access; choosing it is authorization.

HOW IT FITS CLEAN ARCHITECTURE
------------------------------
    API  ->  Service  ->  Repository  ->  SQLAlchemy  ->  PostgreSQL

Dependencies point inward only. A repository never imports from `app.api` or
`app.services`, never raises an HTTP exception, and never commits — the
service owns the transaction so it can compose several repositories into one
atomic unit of work (`app/db/utils.py`).

BEST PRACTICES USED
-------------------
  * Generic over the model, so nine repositories share one tested implementation.
  * `flush()` not `commit()` — the caller owns the transaction boundary.
  * Soft-deleted rows are excluded by DEFAULT; including them is explicit.
  * Cursor pagination only; there is no offset parameter to misuse.
  * Driver exceptions are translated at this boundary and never leak upward.
  * Sortable fields are allow-listed per repository, keeping queries indexed.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar
from uuid import UUID

from sqlalchemy import Select, func, inspect, select
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.logging import get_logger
from app.db.base import Base
from app.exceptions.database import RepositoryError, translate_database_error
from app.repositories.pagination import (
    Cursor,
    Page,
    SortSpec,
    apply_keyset,
    apply_ordering,
    build_cursor,
    filter_hash,
    validate_limit,
    verify_cursor,
)

logger = get_logger(__name__)

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """CRUD and querying for one model.

    Subclasses set `model`, `default_sort`, and `sortable_fields`, then add
    query methods specific to their entity. They do not re-implement the
    operations here.
    """

    #: The mapped class this repository serves.
    model: type[ModelT]

    #: Default ordering, in the public sort syntax (`-created_at`).
    #: Every collection has one so pagination is deterministic without client
    #: input — docs/04_API/PAGINATION.md §8.1.
    default_sort: str = "-created_at"

    #: Allow-listed sortable fields — §8.3. ONLY INDEXED COLUMNS belong here.
    #: An unindexed sort is a full table sort, which on a large findings
    #: history is both a latency failure and a trivial denial-of-service.
    sortable_fields: frozenset[str] = frozenset({"created_at", "id"})

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ── Introspection helpers ─────────────────────────────────────────

    @property
    def _supports_soft_delete(self) -> bool:
        """Whether this model has `deleted_at`.

        DATABASE_SCHEMA.md §12 permits soft delete on `users`, `projects`, and
        `websites` only. Detecting the column rather than maintaining a list
        means the two cannot drift apart — and means `delete()` physically
        cannot soft-delete an immutable table, because the column is absent.
        """
        return hasattr(self.model, "deleted_at")

    def _columns(self) -> dict[str, InstrumentedAttribute[Any]]:
        """Mapped attributes, for ordering and keyset predicates."""
        return {
            attr.key: getattr(self.model, attr.key)
            for attr in inspect(self.model).mapper.column_attrs
        }

    def _resolve_sort(self, sort: str | None) -> SortSpec:
        return SortSpec.parse(sort or self.default_sort, allowed=self.sortable_fields)

    # ── Query construction ────────────────────────────────────────────

    def _base_select(self, *, include_deleted: bool = False) -> Select[Any]:
        """Root SELECT, excluding soft-deleted rows unless asked otherwise.

        EXCLUDING BY DEFAULT IS THE IMPORTANT PART. If callers had to remember
        to filter `deleted_at IS NULL`, the one that forgets shows a deleted
        project to its former owner — and it will be found by a customer
        rather than by a test. Making the safe behaviour the default means the
        unsafe one has to be typed deliberately.
        """
        statement = select(self.model)
        if self._supports_soft_delete and not include_deleted:
            statement = statement.where(self.model.deleted_at.is_(None))
        return statement

    def _apply_filters(self, statement: Select[Any], filters: dict[str, Any] | None) -> Select[Any]:
        """Apply equality filters.

        Deliberately limited to equality against MAPPED COLUMNS. An unknown key
        raises rather than being ignored: silently dropping `owner_id` from a
        filter set would return every tenant's rows, which is the most
        dangerous possible response to a typo.

        Column identity is resolved through the mapper, so a filter key can
        never reach SQL as an identifier — this is the structural half of the
        parameterization requirement in docs/08_SECURITY/SQL_INJECTION.md.
        """
        if not filters:
            return statement

        columns = self._columns()
        for key, value in filters.items():
            if key not in columns:
                raise RepositoryError(
                    f"Unknown filter field {key!r} for {self.model.__name__}.",
                    details={"field": key},
                )
            column = columns[key]
            statement = statement.where(
                column.in_(value) if isinstance(value, (list, tuple, set)) else column == value
            )
        return statement

    # ── Read ──────────────────────────────────────────────────────────

    async def get_by_id(
        self,
        entity_id: UUID,
        *,
        include_deleted: bool = False,
        **scope: Any,
    ) -> ModelT | None:
        """Fetch one row by primary key, or None.

        `**scope` adds equality predicates, and it is how ownership is
        enforced:

            await repo.get_by_id(project_id, owner_id=current_user.id)

        The ownership check is part of the WHERE CLAUSE, so a row belonging to
        another tenant is never loaded — AUTHORIZATION.md §5.4. The caller then
        sees `None` and raises `NotFoundError`, which is exactly the behaviour
        §8.2 requires: a cross-tenant request must be indistinguishable from a
        genuine miss, or the 403 itself confirms the resource exists.

        RETURNS `None` RATHER THAN RAISING. Absence is a legitimate outcome of
        a lookup, not an error — and an existence check that must be written
        inside a `try` reads backwards. The caller decides whether `None` means
        404, an empty list, or a branch.
        """
        statement = self._base_select(include_deleted=include_deleted).where(
            self.model.id == entity_id
        )
        statement = self._apply_filters(statement, scope or None)
        try:
            result = await self.session.execute(statement)
            return result.scalar_one_or_none()
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

    async def get_all(
        self,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
        include_deleted: bool = False,
    ) -> list[ModelT]:
        """Fetch rows without pagination.

        FOR BOUNDED SETS ONLY — the scanner loading its rule catalog at
        startup, a seed script checking what exists. It is deliberately NOT the
        method behind a collection endpoint: `GET /findings` on a large history
        would materialize every row into memory.

        `limit` is a safety valve, not pagination. There is no `offset`
        parameter, because ADR-016 rejects offset traversal outright and the
        cleanest way to prevent it is to not provide it.
        """
        statement = self._base_select(include_deleted=include_deleted)
        statement = self._apply_filters(statement, filters)
        statement = apply_ordering(statement, self._columns(), self._resolve_sort(sort))
        if limit is not None:
            statement = statement.limit(limit)
        try:
            result = await self.session.execute(statement)
            return list(result.scalars().all())
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

    async def exists(self, *, include_deleted: bool = False, **filters: Any) -> bool:
        """Whether any matching row exists.

        `SELECT 1 ... LIMIT 1` rather than `COUNT(*)`: the question is
        existence, and the database can stop at the first match instead of
        scanning every row to produce a number the caller discards.
        """
        statement = self._base_select(include_deleted=include_deleted)
        statement = self._apply_filters(statement, filters or None)
        statement = statement.with_only_columns(self.model.id).limit(1)
        try:
            result = await self.session.execute(statement)
            return result.first() is not None
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

    async def count(
        self,
        *,
        filters: dict[str, Any] | None = None,
        include_deleted: bool = False,
    ) -> int:
        """Exact count of matching rows.

        EXPENSIVE ON LARGE TABLES, and PAGINATION.md §9.2 is explicit that this
        is why `total_count` is opt-in: "An exact count requires a second
        aggregate query over the entire filtered set. On a findings history of
        a hundred thousand rows this can cost more than the page itself."

        Use `exists()` when the question is really "any?", which it usually is.
        """
        statement = self._base_select(include_deleted=include_deleted)
        statement = self._apply_filters(statement, filters)
        statement = statement.with_only_columns(func.count(self.model.id)).order_by(None)
        try:
            result = await self.session.execute(statement)
            return int(result.scalar_one())
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

    async def paginate(
        self,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        max_limit: int | None = None,
        include_total: bool = False,
        include_deleted: bool = False,
    ) -> Page[ModelT]:
        """One page of results — the ONLY collection traversal available.

        There is no offset parameter anywhere in this signature. ADR-016
        rejects offset pagination, and the most reliable enforcement is that
        the mechanism does not exist to be reached for.

        `has_more` IS EXACT, NEVER ESTIMATED — §6.3. It is computed by
        requesting `limit + 1` rows and discarding the extra, so a client that
        trusts it will not terminate a traversal early. The sentinel is removed
        before the page is returned, so `data` never exceeds `limit`.
        """
        statement = self._base_select(include_deleted=include_deleted)
        statement = self._apply_filters(statement, filters)
        return await self._paginate_statement(
            statement,
            filters=filters,
            sort=sort,
            cursor=cursor,
            limit=limit,
            max_limit=max_limit,
            include_total=include_total,
            include_deleted=include_deleted,
        )

    async def _paginate_statement(
        self,
        statement: Select[Any],
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        max_limit: int | None = None,
        include_total: bool = False,
        include_deleted: bool = False,
    ) -> Page[ModelT]:
        """Apply keyset pagination to an ALREADY-FILTERED statement.

        Extracted from `paginate()` so a subclass that needs a predicate the
        generic filter dict cannot express — a free-text `ILIKE`, a join, a
        subquery — still gets the identical keyset machinery rather than
        reimplementing it.

        THAT MATTERS MORE THAN IT LOOKS. A subclass writing its own pagination
        is how a `LIMIT/OFFSET` gets into a codebase that decided against
        offset traversal (ADR-016): the generic path forbids it, so the
        temptation is to bypass the generic path.

        `filters` here is used ONLY for the cursor's filter hash, not to build
        predicates — the caller has already applied them. It must therefore
        describe every predicate in the statement, including a search term, or
        a cursor from one query would be accepted by a different one
        (PAGINATION.md §7.2).
        """
        spec = self._resolve_sort(sort)
        page_size = validate_limit(limit, maximum=max_limit or 100)
        fingerprint = filter_hash(filters)

        decoded: Cursor | None = None
        if cursor:
            decoded = Cursor.decode(cursor)
            verify_cursor(decoded, spec, fingerprint)

        # CAPTURED BEFORE THE KEYSET PREDICATE IS APPLIED. `total_count` means
        # the size of the whole filtered set, not what remains after the
        # cursor — counting post-keyset would make the total shrink on every
        # page, which is worse than omitting it.
        countable = statement

        columns = self._columns()
        if decoded is not None:
            statement = apply_keyset(statement, columns, spec, decoded)

        backward = bool(decoded and decoded.backward)
        statement = apply_ordering(statement, columns, spec, invert=backward)

        # The +1 sentinel row that makes `has_more` exact.
        statement = statement.limit(page_size + 1)

        try:
            result = await self.session.execute(statement)
            rows = list(result.scalars().all())
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

        has_more = len(rows) > page_size
        rows = rows[:page_size]

        if backward:
            # §7.4: backward traversal inverted the ORDER BY, so the rows come
            # back reversed. Restore the client's requested order before
            # serialization — `data` is always in the order they asked for.
            rows.reverse()

        total: int | None = None
        if include_total:
            # COUNTED FROM THE SAME STATEMENT, not re-derived from `filters`.
            #
            # Two reasons. First, correctness: a subclass may have applied a
            # predicate that `filters` cannot express — a free-text ILIKE, a
            # join — and a count rebuilt from the dict would silently report a
            # larger total than the page belongs to. In a security product a
            # count that disagrees with its own list is exactly the kind of
            # quiet inaccuracy that erodes trust in the numbers.
            #
            # Second, robustness: `filters` may carry non-column keys used only
            # for the cursor hash (`q`), which `count()` would reject.
            #
            # `order_by(None)` because ORDER BY on an aggregate is wasted work,
            # and PostgreSQL rejects ordering by a column not in the grouping.
            count_statement = countable.with_only_columns(func.count(self.model.id)).order_by(None)
            try:
                total = int((await self.session.execute(count_statement)).scalar_one())
            except (DBAPIError, SQLAlchemyError) as exc:
                raise translate_database_error(exc) from exc

        next_cursor: str | None = None
        prev_cursor: str | None = None
        if rows:
            # §6.3: `next_cursor` is null if and only if `has_more` is false.
            # These two fields never disagree.
            if has_more:
                next_cursor = build_cursor(rows[-1], spec, fingerprint)
            if decoded is not None:
                prev_cursor = build_cursor(rows[0], spec, fingerprint, backward=True)

        return Page(
            items=rows,
            limit=page_size,
            has_more=has_more,
            next_cursor=next_cursor,
            prev_cursor=prev_cursor,
            total_count=total,
            sort=spec.canonical(),
        )

    # ── Write ─────────────────────────────────────────────────────────

    async def create(self, **values: Any) -> ModelT:
        """Stage a new row and flush it.

        FLUSH, NOT COMMIT — and this is the central design decision of the
        layer. Flushing sends the INSERT so server-side defaults and generated
        keys are available, while leaving the transaction open so the CALLER
        decides the boundary.

        That is what lets a service create a scan session and its findings
        atomically, satisfying DATABASE_SCHEMA.md §19's requirement that a
        failed transaction "roll back completely". A repository that committed
        would make the scan session durable before its findings were written,
        so a later failure leaves a scan with no results and no error.
        """
        instance = self.model(**values)
        self.session.add(instance)
        try:
            await self.session.flush()
        except (DBAPIError, SQLAlchemyError) as exc:
            error = translate_database_error(exc)
            logger.warning(
                "repository.create_failed",
                model=self.model.__name__,
                error_class=type(exc).__name__,
                translated_to=type(error).__name__,
                **(error.details or {}),
            )
            raise error from exc
        return instance

    async def create_many(self, rows: list[dict[str, Any]]) -> list[ModelT]:
        """Stage several rows in one flush.

        For the scan pipeline, which writes a whole finding set at once. One
        flush rather than N round trips; still no commit.
        """
        instances = [self.model(**row) for row in rows]
        self.session.add_all(instances)
        try:
            await self.session.flush()
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc
        return instances

    async def update(self, instance: ModelT, **values: Any) -> ModelT:
        """Apply changes to a loaded instance and flush.

        TAKES AN INSTANCE, NOT AN ID, deliberately. An `update(id, **values)`
        signature would issue an UPDATE ... WHERE id = ? with no ownership
        predicate, and would therefore be capable of writing to another
        tenant's row. Requiring a loaded instance means the row was already
        fetched through `get_by_id`, where the ownership scope was applied.

        Unknown attributes raise rather than being silently ignored: a typo in
        a field name would otherwise report success while changing nothing.
        """
        columns = self._columns()
        for key, value in values.items():
            if key not in columns:
                raise RepositoryError(
                    f"Unknown field {key!r} for {self.model.__name__}.",
                    details={"field": key},
                )
            setattr(instance, key, value)

        try:
            await self.session.flush()
        except (DBAPIError, SQLAlchemyError) as exc:
            error = translate_database_error(exc)
            logger.warning(
                "repository.update_failed",
                model=self.model.__name__,
                error_class=type(exc).__name__,
                **(error.details or {}),
            )
            raise error from exc
        return instance

    async def delete(self, instance: ModelT, *, deleted_by_id: UUID | None = None) -> None:
        """Delete — SOFT where the schema permits it, HARD where it does not.

        The branch is decided by the presence of `deleted_at`, which
        DATABASE_SCHEMA.md §12 grants to `users`, `projects`, and `websites`
        only. For every other model the column does not exist, so there is
        nothing to set.

        THAT IS THE SAFEGUARD, and it is structural rather than procedural. An
        immutable table cannot be soft-deleted because it has no column to mark
        — exactly the arrangement `app/models/mixins.py` describes, where "the
        absence of the column is the control".

        A HARD delete on `scan_sessions`, `finding_instances`, or `reports`
        would destroy security history that relationships.md §15 requires to
        survive its owner. Those tables have no delete endpoint at all
        (ADR-010), so this path is reachable only from administrative code that
        has deliberately gone looking for it.
        """
        try:
            if self._supports_soft_delete:
                from datetime import UTC, datetime

                instance.deleted_at = datetime.now(UTC)
                if deleted_by_id is not None and hasattr(instance, "deleted_by_id"):
                    instance.deleted_by_id = deleted_by_id
            else:
                logger.warning(
                    "repository.hard_delete",
                    model=self.model.__name__,
                    reason="model has no deleted_at column",
                )
                await self.session.delete(instance)
            await self.session.flush()
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

    async def restore(self, instance: ModelT) -> ModelT:
        """Clear a soft delete."""
        if not self._supports_soft_delete:
            raise RepositoryError(f"{self.model.__name__} does not support soft delete.")
        instance.deleted_at = None
        if hasattr(instance, "deleted_by_id"):
            instance.deleted_by_id = None
        await self.session.flush()
        return instance


__all__ = ["BaseRepository"]
