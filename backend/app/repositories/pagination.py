"""Keyset (cursor) pagination — ADR-016, docs/04_API/PAGINATION.md.

WHY THIS MODULE EXISTS
----------------------
PAGINATION.md §2 is unambiguous: "InspectWP uses cursor pagination — sometimes
called keyset pagination — everywhere. Offset pagination is not supported."

That is not a performance preference. Scan sessions and finding instances are
APPEND-ONLY and immutable (ADR-010), so rows arrive while a client is paging.
`OFFSET 40` means "skip 40 rows" — and if 3 rows were inserted above the window
since the previous page, three rows the client already saw are returned again,
while three they have not seen are skipped entirely. The client's own data is
silently wrong, and nothing surfaces an error.

A cursor encodes WHERE THE PREVIOUS PAGE ENDED rather than HOW MANY ROWS TO
SKIP, so insertions ahead of the cursor cannot shift the window.

WHAT RESPONSIBILITY IT HAS
--------------------------
Encoding and decoding the opaque cursor, and turning a sort specification into
a keyset predicate. It builds SQL expressions; it does not execute them.

HOW IT FITS CLEAN ARCHITECTURE
------------------------------
It is infrastructure that the repository layer consumes. The API layer sees
only opaque strings, which is what lets the internal sort key composition
change without breaking a single client (§7.3).

BEST PRACTICES USED
-------------------
  * Total ordering ALWAYS — `id` is appended as a tiebreaker (§8.2).
  * `has_more` is exact: fetch `limit + 1`, discard the sentinel (§6.3).
  * The filter hash detects a cursor reused across a different query (§7.2).
  * Sortable fields are allow-listed, so a cursor cannot force a table scan.
  * Row-value comparison `(a, b) < (x, y)`, which PostgreSQL can satisfy with
    a single index range scan — a hand-written OR-chain cannot.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Generic, TypeVar
from uuid import UUID

from sqlalchemy import Select, and_, or_
from sqlalchemy.orm import InstrumentedAttribute

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError

T = TypeVar("T")

#: §7.1 `v`. Bumped when the payload shape changes; an unknown version is
#: rejected rather than guessed at (§7.5).
CURSOR_VERSION = 1

#: §5. Rejected rather than silently clamped — see `LimitExceededError`.
DEFAULT_LIMIT = 25
MIN_LIMIT = 1
MAX_LIMIT = 100


class SortDirection(StrEnum):
    ASC = "asc"
    DESC = "desc"


# ── Errors ────────────────────────────────────────────────────────────


class InvalidCursorError(AppError):
    """The cursor is malformed, stale, or bound to a different query — §4.4.

    Rejecting is the safe behaviour. PAGINATION.md §4.4: silently applying a
    stale cursor to a new query "would return a page from the middle of a
    result set the client has never seen, which is worse than an error".
    """

    status_code = 422
    code = ErrorCode.INVALID_CURSOR
    category = ErrorCategory.VALIDATION
    message = (
        "The cursor does not match the current query parameters. "
        "Restart the traversal from the first page."
    )


class LimitExceededError(AppError):
    """`limit` exceeded the maximum — §5.

    REJECTED, NOT CLAMPED, and §5 explains why: a client asking for 500 that
    silently receives 100 "concludes the collection has 100 items, and stops —
    a data-loss bug that is very hard to find".
    """

    status_code = 422
    code = ErrorCode.LIMIT_EXCEEDED
    category = ErrorCategory.VALIDATION
    message = "The requested page size exceeds the maximum."


class UnsupportedSortFieldError(AppError):
    """A sort field is not in the resource's allow-list — §8.3.

    "Only indexed fields are sortable ... This restriction is what keeps
    paginated queries index-backed and therefore within budget." An arbitrary
    ORDER BY on an unindexed column is a full sort of the table, which is also
    a trivial denial-of-service vector on a large findings history.
    """

    status_code = 422
    code = ErrorCode.UNSUPPORTED_SORT_FIELD
    category = ErrorCategory.VALIDATION
    message = "The requested sort field is not supported for this resource."


# ── Sort specification ────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class SortKey:
    """One component of an ORDER BY."""

    field: str
    direction: SortDirection = SortDirection.ASC

    def __str__(self) -> str:
        return f"-{self.field}" if self.direction is SortDirection.DESC else self.field


@dataclass(frozen=True, slots=True)
class SortSpec:
    """A complete, TOTAL ordering.

    `id` is appended automatically and is not optional. §8.2: "Two scans can
    share a `started_at` value to millisecond precision; two findings from the
    same scan share `detected_at` exactly. Without a unique tiebreaker the
    ordering is not total, and rows can be duplicated or skipped at page
    boundaries — the same defect that disqualifies offset pagination."
    """

    keys: tuple[SortKey, ...]

    @classmethod
    def parse(cls, expression: str, *, allowed: frozenset[str]) -> SortSpec:
        """Parse `severity,-detected_at` into a total ordering.

        A leading `-` means descending, matching the public syntax in
        docs/04_API/FILTERING_AND_SORTING.md.
        """
        keys: list[SortKey] = []
        for raw in (part.strip() for part in expression.split(",")):
            if not raw:
                continue
            descending = raw.startswith("-")
            name = raw.lstrip("-+")
            if name not in allowed:
                raise UnsupportedSortFieldError(
                    details={"field": name, "supported": sorted(allowed)}
                )
            keys.append(SortKey(name, SortDirection.DESC if descending else SortDirection.ASC))

        # §8.2 — mandatory descending tiebreaker, appended whether or not the
        # client asked for it.
        if not any(k.field == "id" for k in keys):
            keys.append(SortKey("id", SortDirection.DESC))
        return cls(tuple(keys))

    def canonical(self) -> str:
        """Stable string form, stored in the cursor as `s` (§7.1)."""
        return ",".join(str(k) for k in self.keys)


# ── Cursor ────────────────────────────────────────────────────────────


def _json_default(value: Any) -> str:
    """Serialize the types that appear in sort keys.

    Datetimes become RFC 3339 UTC and UUIDs become their canonical string, so
    a cursor round-trips through JSON without losing precision or ordering.
    """
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, StrEnum):
        return value.value
    raise TypeError(f"Unsupported cursor key type: {type(value).__name__}")


@dataclass(frozen=True, slots=True)
class Cursor:
    """The decoded cursor payload — §7.1."""

    sort: str
    keys: tuple[Any, ...]
    filter_hash: str
    backward: bool = False
    version: int = CURSOR_VERSION

    def encode(self) -> str:
        """base64url, unpadded — opaque to clients (§7.3).

        Opacity is a VERSIONING tool, not obfuscation: it means the internal
        sort key composition can change without breaking clients, and that
        clients cannot hand-craft cursors that produce unindexed queries.

        It is emphatically NOT a security boundary. A cursor is trivially
        decodable and must never carry anything the client may not see —
        which is why it holds sort key values the client already received.
        """
        payload = {
            "v": self.version,
            "s": self.sort,
            "k": list(self.keys),
            "f": self.filter_hash,
            "d": "backward" if self.backward else "forward",
        }
        raw = json.dumps(payload, separators=(",", ":"), default=_json_default).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, value: str) -> Cursor:
        """Decode, rejecting anything unexpected.

        Every failure mode collapses to `InvalidCursorError`. The client can do
        exactly one thing about a bad cursor — restart the traversal — so
        distinguishing "not base64" from "missing key" would add detail the
        client cannot act on, while telling a prober about the internal format.
        """
        try:
            padding = "=" * (-len(value) % 4)
            raw = base64.urlsafe_b64decode(value + padding)
            payload = json.loads(raw)
        except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
            raise InvalidCursorError(details={"reason": "malformed"}) from exc

        if not isinstance(payload, dict):
            raise InvalidCursorError(details={"reason": "malformed"})

        version = payload.get("v")
        if version != CURSOR_VERSION:
            # §7.5 names this reason explicitly.
            raise InvalidCursorError(details={"reason": "unsupported_version"})

        try:
            return cls(
                sort=str(payload["s"]),
                keys=tuple(payload["k"]),
                filter_hash=str(payload["f"]),
                backward=payload.get("d") == "backward",
                version=version,
            )
        except (KeyError, TypeError) as exc:
            raise InvalidCursorError(details={"reason": "malformed"}) from exc


def filter_hash(filters: dict[str, Any] | None) -> str:
    """Stable 8-character hash of the normalized filter set — §7.1 `f`.

    §7.2: without it, "a client could pass a cursor from an unfiltered findings
    query into a `severity=critical` query. The resulting page would be
    positionally valid and semantically meaningless."

    Sorted keys and `default=str` make the hash independent of dict ordering
    and of value types, so the same logical filter always hashes identically.

    SHA-256 truncated to 8 hex characters. Collisions are not a security
    concern — the worst case is accepting a cursor from a different filter set,
    which is the pre-existing behaviour this check improves on, not a new risk.
    """
    normalized = json.dumps(filters or {}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(normalized.encode()).hexdigest()[:8]


# ── Page result ───────────────────────────────────────────────────────


@dataclass(slots=True)
class Page(Generic[T]):
    """One page of results plus its traversal state.

    Mirrors the `pagination` object in §6.2 exactly, so the API layer maps it
    field-for-field with no interpretation.
    """

    items: list[T]
    limit: int
    has_more: bool
    next_cursor: str | None = None
    prev_cursor: str | None = None
    total_count: int | None = None
    #: Diagnostic only, never serialized.
    sort: str = field(default="", repr=False)


# ── Query construction ────────────────────────────────────────────────


def validate_limit(limit: int | None, *, maximum: int = MAX_LIMIT) -> int:
    """Validate `limit`, rejecting out-of-range values — §5.

    `maximum` is a parameter because §5.1 lowers the ceiling for heavyweight
    resources: 25 for findings with `expand=knowledge_base`, 10 for scans
    including `scan_artifact`.
    """
    if limit is None:
        return DEFAULT_LIMIT
    if limit < MIN_LIMIT:
        raise LimitExceededError(
            "The minimum page size is 1.",
            details={"requested_limit": limit, "minimum_limit": MIN_LIMIT},
        )
    if limit > maximum:
        raise LimitExceededError(
            f"The maximum page size is {maximum}.",
            details={"requested_limit": limit, "maximum_limit": maximum},
        )
    return limit


def apply_ordering(
    statement: Select[Any],
    columns: dict[str, InstrumentedAttribute[Any]],
    spec: SortSpec,
    *,
    invert: bool = False,
) -> Select[Any]:
    """Apply ORDER BY.

    `invert` flips every direction for backward traversal. §7.4: "Backward
    traversal inverts both the comparison and the `ORDER BY`, then reverses the
    resulting rows before serialization so `data` is always in the client's
    requested order."
    """
    clauses = []
    for key in spec.keys:
        column = columns[key.field]
        descending = key.direction is SortDirection.DESC
        if invert:
            descending = not descending
        clauses.append(column.desc() if descending else column.asc())
    return statement.order_by(*clauses)


def _coerce_key(value: Any, column: InstrumentedAttribute[Any]) -> Any:
    """Restore a cursor value to the Python type its column expects.

    WHY THIS IS NECESSARY. A cursor is JSON, and JSON has no datetime, UUID, or
    decimal. `_json_default` serializes those to strings on the way out, so on
    the way back in every key is a `str`. Comparing a string against a typed
    column produces a database error rather than a wrong answer:

        psycopg.errors.UndefinedFunction: operator does not exist:
        timestamp with time zone < character varying

    That failure is loud, which is fortunate — the alternative, PostgreSQL
    silently coercing and comparing lexicographically, would have produced
    plausible pages in the wrong order.

    Coercion is driven by the COLUMN's `python_type`, not by inspecting the
    value, so it stays correct when a column's type changes. A type that
    declines to report `python_type` falls through unchanged, which is the
    right default: passing the raw value lets the driver adapt it, whereas
    guessing here could corrupt it.
    """
    if value is None:
        return None

    try:
        python_type = column.type.python_type
    except NotImplementedError:
        return value

    if isinstance(value, python_type):
        return value

    if python_type is datetime and isinstance(value, str):
        return datetime.fromisoformat(value)
    if python_type is UUID and isinstance(value, str):
        return UUID(value)
    if issubclass(python_type, StrEnum) and isinstance(value, str):
        # Native ENUM columns compare against the enum's VALUE.
        return python_type(value)

    from decimal import Decimal

    if python_type is Decimal and isinstance(value, (str, int, float)):
        return Decimal(str(value))

    try:
        return python_type(value)
    except (TypeError, ValueError) as exc:
        # A cursor whose keys cannot be coerced is a cursor from a different
        # schema version. Rejecting it restarts the traversal, which is the
        # documented remedy (§4.4) and is safe.
        raise InvalidCursorError(details={"reason": "malformed"}) from exc


def apply_keyset(
    statement: Select[Any],
    columns: dict[str, InstrumentedAttribute[Any]],
    spec: SortSpec,
    cursor: Cursor,
) -> Select[Any]:
    """Apply the keyset predicate — §7.4.

    For `sort=-started_at` this produces:

        WHERE (started_at, id) < ($1, $2)

    A ROW-VALUE comparison, not an expanded OR-chain. The difference matters:
    PostgreSQL satisfies a row-value comparison with one index range scan,
    while `(a < x) OR (a = x AND b < y)` is frequently planned as a sequential
    scan on a large table — the exact cost keyset pagination exists to avoid.

    Row-value comparison requires every component to sort in the SAME
    direction. A mixed sort like `severity,-detected_at` cannot use it, so
    those fall back to the explicit lexicographic form below, which is
    correct everywhere and merely less efficient.
    """
    if len(cursor.keys) != len(spec.keys):
        raise InvalidCursorError(details={"reason": "sort_mismatch"})

    ordered = [columns[k.field] for k in spec.keys]
    # Coerce BEFORE building any predicate — see `_coerce_key`.
    values = [
        _coerce_key(value, column) for value, column in zip(cursor.keys, ordered, strict=True)
    ]

    directions = {k.direction for k in spec.keys}
    uniform = len(directions) == 1

    def comparator(key: SortKey) -> str:
        """Which way the boundary comparison points.

        Descending sort walks downward, so the next page is rows LESS than the
        boundary. Backward traversal reverses that.
        """
        descending = key.direction is SortDirection.DESC
        if cursor.backward:
            descending = not descending
        return "<" if descending else ">"

    if uniform:
        op = comparator(spec.keys[0])
        from sqlalchemy import tuple_ as sa_tuple

        row = sa_tuple(*ordered)
        return statement.where(row < tuple(values) if op == "<" else row > tuple(values))

    # Mixed directions — lexicographic expansion:
    #   (a > x) OR (a = x AND b < y) OR (a = x AND b = y AND c < z)
    branches = []
    for i, key in enumerate(spec.keys):
        equalities = [ordered[j] == values[j] for j in range(i)]
        op = comparator(key)
        boundary = ordered[i] < values[i] if op == "<" else ordered[i] > values[i]
        branches.append(and_(*equalities, boundary) if equalities else boundary)
    return statement.where(or_(*branches))


def build_cursor(
    row: Any,
    spec: SortSpec,
    filters_hash: str,
    *,
    backward: bool = False,
) -> str:
    """Encode a boundary row's sort key values into a cursor."""
    keys = tuple(getattr(row, key.field) for key in spec.keys)
    return Cursor(
        sort=spec.canonical(),
        keys=keys,
        filter_hash=filters_hash,
        backward=backward,
    ).encode()


def verify_cursor(cursor: Cursor, spec: SortSpec, filters_hash: str) -> None:
    """Reject a cursor reused under a different query — §4.4.

    `limit` is deliberately exempt: §5 permits a client to change page size
    mid-traversal, because page size does not affect POSITION.
    """
    if cursor.sort != spec.canonical():
        raise InvalidCursorError(details={"reason": "sort_changed"})
    if cursor.filter_hash != filters_hash:
        raise InvalidCursorError(details={"reason": "filters_changed"})


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "MIN_LIMIT",
    "Cursor",
    "InvalidCursorError",
    "LimitExceededError",
    "Page",
    "SortDirection",
    "SortKey",
    "SortSpec",
    "UnsupportedSortFieldError",
    "apply_keyset",
    "apply_ordering",
    "build_cursor",
    "filter_hash",
    "validate_limit",
    "verify_cursor",
]
