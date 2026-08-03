"""Database, repository, and migration exceptions — Step 4 Part 9.

WHY THIS MODULE EXISTS
----------------------
SQLAlchemy and psycopg raise driver exceptions. Those exceptions are useful to
a developer and dangerous to a client: `psycopg.errors.UniqueViolation` carries
the constraint name, the table, the column, and frequently the offending value,
and `OperationalError` routinely carries the entire connection string —
password included (docs/08_SECURITY/SECRETS_MANAGEMENT.md §7.4).

So there is a translation boundary, and this module defines the far side of it.
Every repository catches driver exceptions and re-raises one of these. Nothing
above the repository layer ever imports from `sqlalchemy.exc` or `psycopg`.

WHAT RESPONSIBILITY IT HAS
--------------------------
It answers one question per failure: *what should the caller do about it?*

  * `ResourceConflictError`        the caller sent a value that already exists
  * `ReferencedResourceMissingError` the caller referenced something absent
  * `ConstraintViolationError`     the caller sent data the schema forbids
  * `ConcurrentUpdateError`        nobody did anything wrong; retry
  * `DatabaseUnavailableError`     the database is not reachable; retry later
  * `MigrationError`               the deployment is broken; a human must look

That grouping is the design. It is not a mirror of PostgreSQL's SQLSTATE
taxonomy, because a client cannot act on the difference between a check
violation and a not-null violation — both mean "your data is wrong" — while it
very much can act on the difference between "that email is taken" and "retry".

HOW IT FITS CLEAN ARCHITECTURE
------------------------------
These extend `AppError`, so the global handlers registered in
`app/exceptions/handlers.py` already serialize them into the documented
envelope without a single new handler. The repository layer raises a domain
concept; the API layer decides it means 409. Neither knows about the other.

That is the same inversion `app/exceptions/base.py` describes: the layer that
detects a failure does not choose its HTTP status.

BEST PRACTICES USED
-------------------
  * Errors are translated at the boundary where the context is still known.
  * The constraint name is LOGGED and never RETURNED (§10.2).
  * Retryability is a property of the exception, not a guess by the caller.
  * `__cause__` is preserved so tracebacks stay complete internally.
"""

from __future__ import annotations

import re
from typing import Any

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError, DatabaseUnavailableError

# ── Base ──────────────────────────────────────────────────────────────


class DatabaseError(AppError):
    """Base for every failure originating in the database layer.

    Defaults to a 500 with the generic message. A subclass that a client can
    act on overrides both; anything that reaches a client as *this* class is,
    by definition, something we did not anticipate — so it says nothing.
    """

    status_code = 500
    code = ErrorCode.INTERNAL_ERROR
    category = ErrorCategory.DATABASE
    message = "A database error occurred."

    #: Whether retrying the identical operation could plausibly succeed.
    #: Consulted by callers and by the Celery retry policy
    #: (docs/10_DEPLOYMENT/CELERY.md §7). A caller must never have to
    #: pattern-match on an exception type to answer this.
    retryable: bool = False


class RepositoryError(DatabaseError):
    """A repository was used incorrectly.

    Distinct from `DatabaseError` because it signals a PROGRAMMING error rather
    than a data or infrastructure one: an unsortable field, a malformed cursor
    built internally, a filter naming a column that does not exist.

    It is a 500 deliberately. If a repository is misused, no client input can
    fix it, so telling the client to change their request would be misleading.
    """

    status_code = 500
    code = ErrorCode.INTERNAL_ERROR
    category = ErrorCategory.DATABASE
    message = "An internal data access error occurred."


# ── Integrity: the caller can act on these ────────────────────────────


class ResourceConflictError(DatabaseError):
    """A UNIQUE constraint was violated — the value already exists.

    409 rather than 422: the request was well-formed and would have been valid
    a moment earlier. The conflict is with the current STATE of the resource,
    which is precisely what 409 means.

    ENUMERATION CAVEAT. On an unauthenticated endpoint this response reveals
    that an email is registered, which is a user-enumeration oracle
    (docs/08_SECURITY/AUTHENTICATION.md). Registration and similar public
    endpoints must therefore CATCH this and return a neutral response — the
    repository's job is to report the conflict truthfully; deciding what the
    public may learn from it belongs to the layer that knows whether the caller
    is authenticated.
    """

    status_code = 409
    code = ErrorCode.RESOURCE_CONFLICT
    category = ErrorCategory.BUSINESS
    message = "A resource with these values already exists."


class ReferencedResourceMissingError(DatabaseError):
    """A FOREIGN KEY constraint was violated — the referenced row is absent.

    422 rather than 404. The resource the caller addressed exists; a value
    INSIDE their payload points at something that does not. A 404 would suggest
    the endpoint itself was wrong.
    """

    status_code = 422
    code = ErrorCode.REFERENCED_RESOURCE_MISSING
    category = ErrorCategory.VALIDATION
    message = "A referenced resource does not exist."


class ConstraintViolationError(DatabaseError):
    """A CHECK or NOT NULL constraint was violated.

    Reaching this means validation upstream did not catch something the schema
    forbids — a CVSS score above 10, a null in a required column. That is a
    defect in the validation layer, but it is a defect the DATABASE caught,
    which is exactly the arrangement DATABASE_SCHEMA.md §13 requires: "Business
    rules should never rely solely on application logic."

    422 because the caller's data is genuinely invalid, even though the
    validation gap is ours.
    """

    status_code = 422
    code = ErrorCode.CONSTRAINT_VIOLATION
    category = ErrorCategory.VALIDATION
    message = "The submitted data violates a data integrity rule."


# ── Transient: retrying may succeed ───────────────────────────────────


class ConcurrentUpdateError(DatabaseError):
    """A deadlock or serialization failure — Step 4 Part 9, "Deadlock Handling".

    NOBODY DID ANYTHING WRONG. PostgreSQL detects a deadlock and kills one of
    the participants; the victim is arbitrary. The killed transaction is fully
    rolled back, which is what makes a retry safe rather than merely hopeful —
    there is no partial state to reconcile.

    409 with `retryable = True`. It is emphatically not a 500: a 500 tells the
    client the request can never succeed, when in fact the same request will
    very likely succeed immediately.

    THE RETRY MUST REPLAY THE WHOLE TRANSACTION, not just the failed statement.
    A deadlock rolls back everything, so re-issuing one statement inside a dead
    transaction raises `InFailedSqlTransaction`. `app/db/utils.py`'s
    `transaction()` is the correct retry unit.
    """

    status_code = 409
    code = ErrorCode.CONCURRENT_UPDATE_CONFLICT
    category = ErrorCategory.DATABASE
    message = "The operation conflicted with a concurrent update. Please retry."
    retryable = True


class DatabaseConnectionError(DatabaseUnavailableError):
    """The database could not be reached.

    Inherits from `DatabaseUnavailableError` (503) rather than `DatabaseError`
    so the existing readiness and error-handling behaviour applies unchanged.

    Its message NEVER includes the driver's, because a psycopg
    `OperationalError` routinely embeds the DSN with credentials.
    """

    retryable = True


# ── Migration ─────────────────────────────────────────────────────────


class MigrationError(DatabaseError):
    """The schema is not in the state the application requires.

    Raised by `app/db/init_db.py` when the database is reachable but its schema
    revision does not match the code's expectation.

    THIS IS NOT RETRYABLE AND MUST NOT BE SWALLOWED. Running application code
    against a schema it was not written for produces silent data corruption:
    an INSERT omitting a column added in a migration that never ran, a query
    reading a column whose meaning changed. DATABASE_SCHEMA.md §25 requires
    every migration to be tested before deployment; this is the runtime
    enforcement of that rule.

    docs/10_DEPLOYMENT/RELEASE_PROCESS.md sequences migration before rollout,
    so a mismatch means the deployment itself is broken.
    """

    status_code = 500
    code = ErrorCode.INTERNAL_ERROR
    category = ErrorCategory.DATABASE
    message = "The database schema is not at the expected revision."


class SchemaVerificationError(MigrationError):
    """Migrations claim to be current but the physical schema disagrees.

    Detects the case a revision check alone cannot: someone applied a change
    by hand, which DATABASE_SCHEMA.md §25 prohibits outright ("Direct manual
    schema changes in production are prohibited"), or a migration partially
    applied and left the version table updated.
    """

    message = "The database schema does not match the application models."


# ── Driver exception translation ──────────────────────────────────────

#: PostgreSQL SQLSTATE codes, grouped by what the caller should DO.
#: Full list: https://www.postgresql.org/docs/current/errcodes-appendix.html
_SQLSTATE_UNIQUE = "23505"
_SQLSTATE_FOREIGN_KEY = "23503"
_SQLSTATE_NOT_NULL = "23502"
_SQLSTATE_CHECK = "23514"
_SQLSTATE_EXCLUSION = "23P01"
_SQLSTATE_RESTRICT = "23001"

#: 40P01 deadlock_detected, 40001 serialization_failure.
_SQLSTATE_TRANSIENT = frozenset({"40P01", "40001"})

#: Class 08 — connection exceptions. 57P01 admin_shutdown, 57P03 cannot_connect_now.
_SQLSTATE_CONNECTION = frozenset({"08000", "08003", "08006", "08001", "08004", "57P01", "57P03"})

#: Pulls `constraint_name` out of a driver message when the structured
#: attribute is unavailable (older drivers, wrapped exceptions).
_CONSTRAINT_RE = re.compile(r'constraint "([^"]+)"')


def _sqlstate_of(exc: BaseException) -> str | None:
    """Extract SQLSTATE from a SQLAlchemy or psycopg exception.

    SQLAlchemy wraps the driver exception in `.orig`; psycopg exposes SQLSTATE
    as `.sqlstate`. Matching on SQLSTATE rather than on the message text is the
    only stable approach — messages are localized and change between server
    versions, while SQLSTATE is fixed by the SQL standard.
    """
    orig = getattr(exc, "orig", None) or exc
    code = getattr(orig, "sqlstate", None)
    if code:
        return str(code)
    diag = getattr(orig, "diag", None)
    return str(getattr(diag, "sqlstate", "")) or None


def _constraint_of(exc: BaseException) -> str | None:
    """Extract the violated constraint name, for LOGGING only."""
    orig = getattr(exc, "orig", None) or exc
    diag = getattr(orig, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if name:
        return str(name)
    match = _CONSTRAINT_RE.search(str(orig))
    return match.group(1) if match else None


def translate_database_error(exc: BaseException) -> DatabaseError:
    """Map a driver exception onto the application hierarchy.

    Called by every repository write path. Returns rather than raises so the
    caller writes `raise translate_database_error(exc) from exc`, which keeps
    `__cause__` intact and the internal traceback complete.

    An unrecognised SQLSTATE becomes a plain `DatabaseError` — a 500 with a
    fixed message. Guessing a friendlier status for an error we do not
    understand would be worse than admitting we do not understand it.
    """
    sqlstate = _sqlstate_of(exc)
    constraint = _constraint_of(exc)

    # `details` is attached for LOGGING and for tests. The handlers in
    # handlers.py decide whether details reach the client; for 5xx they do not.
    details: dict[str, Any] = {}
    if sqlstate:
        details["sqlstate"] = sqlstate
    if constraint:
        details["constraint"] = constraint

    if sqlstate == _SQLSTATE_UNIQUE:
        return ResourceConflictError(details=details)
    if sqlstate in (_SQLSTATE_FOREIGN_KEY, _SQLSTATE_RESTRICT):
        return ReferencedResourceMissingError(details=details)
    if sqlstate in (_SQLSTATE_NOT_NULL, _SQLSTATE_CHECK, _SQLSTATE_EXCLUSION):
        return ConstraintViolationError(details=details)
    if sqlstate in _SQLSTATE_TRANSIENT:
        return ConcurrentUpdateError(details=details)
    if sqlstate in _SQLSTATE_CONNECTION:
        # Deliberately drops `details`: a connection error's diagnostics can
        # include the DSN, and this one reaches the client as a 503.
        return DatabaseConnectionError()

    return DatabaseError(details=details or None)


__all__ = [
    "ConcurrentUpdateError",
    "ConstraintViolationError",
    "DatabaseConnectionError",
    "DatabaseError",
    "MigrationError",
    "ReferencedResourceMissingError",
    "RepositoryError",
    "ResourceConflictError",
    "SchemaVerificationError",
    "translate_database_error",
]
