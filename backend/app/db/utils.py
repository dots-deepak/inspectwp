"""Transaction helpers — Step 4 Part 5.

WHY THIS MODULE EXISTS
----------------------
`app/db/session.py` deliberately does NOT commit. Its docstring explains why:
auto-committing would make every request a transaction boundary and would break
the enqueue-after-commit ordering docs/10_DEPLOYMENT/CELERY.md §6.7 requires.

That leaves a gap. Someone must own the unit of work, and if each call site
writes its own `try/commit/except/rollback`, they will differ — and the ones
that differ will be the ones that leave a half-written scan session behind.

This module is that owner. DATABASE_SCHEMA.md §19 names five operations that
REQUIRE a transaction (user registration, scan completion, report generation,
finding creation, verification scan updates) and states plainly: "Failed
transactions must roll back completely."

WHAT RESPONSIBILITY IT HAS
--------------------------
Transaction lifecycle, and nothing else. It does not know what a scan is. It
opens, commits, rolls back, and retries — the mechanics that every unit of work
shares regardless of what it writes.

HOW IT FITS CLEAN ARCHITECTURE
------------------------------
Repositories STAGE work (`session.add`, `session.flush`); services COMMIT it.
That split is what makes a service able to compose several repositories into
one atomic operation — creating a scan session and its findings together
succeeds or fails as a unit, which is precisely §19's requirement.

A repository that committed on its own would make that impossible: the scan
session would already be durable when the findings failed.

BEST PRACTICES USED
-------------------
  * One transaction per unit of work, not per statement.
  * Rollback is unconditional on failure — never conditional on error type.
  * Retry wraps the WHOLE transaction, because a deadlock rolls back all of it.
  * Retries are bounded and jittered, so contention does not synchronize.
  * Driver exceptions are translated at this boundary, never leaked upward.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, TypeVar

from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.exceptions.database import (
    ConcurrentUpdateError,
    DatabaseError,
    translate_database_error,
)

logger = get_logger(__name__)

T = TypeVar("T")

#: Deadlock retry budget. Three attempts, because a deadlock that survives
#: three randomized retries is not contention — it is a lock-ordering defect in
#: the code, and retrying harder hides the defect instead of fixing it.
MAX_TRANSACTION_RETRIES = 3

#: Base backoff. Deliberately small: the losing transaction has already been
#: rolled back and holds no locks, so waiting long serves nothing.
RETRY_BASE_DELAY_SECONDS = 0.05


@asynccontextmanager
async def transaction(session: AsyncSession) -> AsyncGenerator[AsyncSession]:
    """Run a block as one atomic unit of work.

        async with transaction(session):
            await repo_a.create(...)
            await repo_b.create(...)
        # committed here, or rolled back entirely

    COMMIT ON SUCCESS, ROLLBACK ON ANY EXCEPTION — including `CancelledError`.
    A cancelled request (client disconnect, worker shutdown) must not leave a
    partial write behind, and `except Exception` would miss it because
    `CancelledError` derives from `BaseException`.

    NESTING IS SAFE. An inner block joins the outer one, and the OUTERMOST
    block owns the commit. Without that, an inner block would commit work the
    outer block had not finished — and would do it silently.

    NESTING IS DETECTED BY OUR OWN MARKER, NOT BY `session.in_transaction()`.
    That distinction is the whole correctness of this function.

    SQLAlchemy AUTOBEGINS a transaction on the first statement of any kind, so
    `in_transaction()` returns True after a single SELECT:

        async with factory() as s:
            s.in_transaction()                    # False
            await s.execute(text("select 1"))
            s.in_transaction()                    # True

    Using it as the nesting test therefore misfires for the most ordinary
    shape there is — read, then write:

        if await repo.exists(...):     <- autobegins
            raise Conflict()
        async with transaction(session):
            await repo.create(...)     <- sees "already nested", NEVER COMMITS

    The request returns 201 and nothing is persisted. It is invisible to a test
    that reuses the same session, because that session reads its own
    uncommitted rows quite happily; it fails the moment a second connection
    looks. This was found exactly that way — passing tests, empty database.

    A marker in `session.info` records whether an OUTER `transaction()` block
    is active, which is the question actually being asked.
    """
    marker = "_inspectwp_txn_depth"
    depth = session.info.get(marker, 0)

    if depth > 0:
        # Genuinely nested inside another `transaction()` block. Join it; the
        # outermost block commits. A SAVEPOINT is deliberately NOT used —
        # partially rolling back a unit of work is what §19 forbids.
        session.info[marker] = depth + 1
        try:
            yield session
        finally:
            session.info[marker] = depth
        return

    session.info[marker] = 1
    try:
        yield session
        await session.commit()
    except BaseException:
        await session.rollback()
        raise
    finally:
        session.info[marker] = 0


async def commit(session: AsyncSession) -> None:
    """Commit, translating any driver exception.

    Rolls back before re-raising. A failed commit leaves the session in a
    FAILED state where every subsequent statement raises
    `InFailedSqlTransaction` — an error that names none of the real cause and
    sends the reader hunting in the wrong place.
    """
    try:
        await session.commit()
    except (DBAPIError, SQLAlchemyError) as exc:
        await session.rollback()
        error = translate_database_error(exc)
        logger.warning(
            "database.commit_failed",
            error_class=type(exc).__name__,
            translated_to=type(error).__name__,
            # The constraint NAME is safe and is the single most useful field
            # when diagnosing this; the offending VALUE is not, and is absent.
            **(error.details or {}),
        )
        raise error from exc


async def rollback(session: AsyncSession) -> None:
    """Roll back, never raising.

    Called from failure paths, including exception handlers. If rollback itself
    fails — typically because the connection is already gone — the ORIGINAL
    error is what the caller needs to see. Raising here would replace a precise
    diagnosis with a generic connection error.
    """
    try:
        await session.rollback()
    except Exception as exc:
        logger.warning("database.rollback_failed", error_class=type(exc).__name__)


async def refresh(
    session: AsyncSession, instance: Any, *, attributes: list[str] | None = None
) -> Any:
    """Reload an instance from the database.

    Needed because the session factory sets `expire_on_commit=False`, so
    attributes keep their pre-commit values after a commit. Anything computed
    by the DATABASE — a `server_default`, an `onupdate` timestamp, a trigger —
    is therefore stale in memory until refreshed.

    `attributes` limits the reload to named columns, which matters for models
    with large JSONB fields: refreshing a whole `finding_instances` row to read
    back one timestamp fetches the entire evidence blob with it.
    """
    try:
        await session.refresh(instance, attribute_names=attributes)
        return instance
    except (DBAPIError, SQLAlchemyError) as exc:
        raise translate_database_error(exc) from exc


async def safe_commit(session: AsyncSession) -> bool:
    """Commit, returning False instead of raising.

    FOR NON-CRITICAL WRITES ONLY. Legitimate uses are updates whose failure
    must not fail the surrounding operation: a `last_login_at` stamp, a
    `download_count` increment.

    DO NOT USE IT FOR ANYTHING IN DATABASE_SCHEMA.md §19. Swallowing a failed
    scan-completion commit means the API reports success for a scan that was
    never recorded, and the customer sees a scan that silently vanished.

    It still rolls back and still logs at WARNING — "safe" describes the
    caller's control flow, not the durability of the write.
    """
    try:
        await session.commit()
        return True
    except (DBAPIError, SQLAlchemyError) as exc:
        await rollback(session)
        logger.warning(
            "database.safe_commit_failed",
            error_class=type(exc).__name__,
            sqlstate=(translate_database_error(exc).details or {}).get("sqlstate"),
        )
        return False


async def run_in_transaction(
    session: AsyncSession,
    operation: Callable[[AsyncSession], Awaitable[T]],
    *,
    retries: int = MAX_TRANSACTION_RETRIES,
) -> T:
    """Run a unit of work, retrying on deadlock — Part 9's "Deadlock Handling".

        result = await run_in_transaction(session, lambda s: create_findings(s, rows))

    WHY `operation` IS A CALLABLE RATHER THAN A BLOCK. A deadlock rolls the
    whole transaction back, so a retry must REPLAY every statement. A context
    manager cannot re-execute its body; a callable can be invoked again.

    WHY THE DELAY IS RANDOMIZED. Two transactions that deadlock and then both
    back off by the same fixed interval will collide again at the same moment.
    Jitter is what breaks the synchronization — the same reasoning
    docs/10_DEPLOYMENT/CELERY.md applies to task retries.

    `secrets.randbelow` rather than `random.random()`: it needs no seeding and
    keeps a single source of randomness in the codebase. The choice is about
    consistency, not cryptography — jitter has no security requirement.

    Only `ConcurrentUpdateError` is retried. A unique violation would fail
    identically every time, and retrying it would turn one clear error into
    three identical ones and a delay.
    """
    last_error: ConcurrentUpdateError | None = None

    for attempt in range(1, retries + 1):
        try:
            async with transaction(session):
                return await operation(session)
        except ConcurrentUpdateError as exc:
            last_error = exc
            if attempt == retries:
                break
            delay = RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1))
            jitter = secrets.randbelow(1000) / 1000.0
            logger.info(
                "database.transaction_retry",
                attempt=attempt,
                max_attempts=retries,
                delay_seconds=round(delay * (1 + jitter), 4),
            )
            await asyncio.sleep(delay * (1 + jitter))
        except (DBAPIError, SQLAlchemyError) as exc:
            raise translate_database_error(exc) from exc

    logger.error("database.transaction_exhausted", attempts=retries)
    raise last_error or DatabaseError()


__all__ = [
    "MAX_TRANSACTION_RETRIES",
    "commit",
    "refresh",
    "rollback",
    "run_in_transaction",
    "safe_commit",
    "transaction",
]
