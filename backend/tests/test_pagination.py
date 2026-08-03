"""Cursor pagination unit tests — Step 4 Part 10.

WHY THESE ARE PURE UNIT TESTS
    Cursor encoding, sort parsing, and limit validation involve no IO, so they
    run without a database. That matters: they are the tests most likely to be
    run repeatedly during development, and the contract they protect
    (docs/04_API/PAGINATION.md) is one clients depend on directly.

WHAT THEY PROTECT
    The five guarantees in §6.3, and the two rejection behaviours in §4.4 and
    §5 that exist specifically to prevent silent data loss.
"""

from __future__ import annotations

import pytest

from app.repositories.pagination import (
    CURSOR_VERSION,
    DEFAULT_LIMIT,
    MAX_LIMIT,
    Cursor,
    InvalidCursorError,
    LimitExceededError,
    SortDirection,
    SortSpec,
    UnsupportedSortFieldError,
    filter_hash,
    validate_limit,
    verify_cursor,
)

ALLOWED = frozenset({"created_at", "severity", "detected_at", "id"})


class TestSortSpec:
    def test_appends_id_tiebreaker(self) -> None:
        """§8.2 — the tiebreaker is mandatory, not optional.

        Without a unique final key the ordering is not total, and rows can be
        duplicated or skipped at page boundaries: the same defect that
        disqualifies offset pagination.
        """
        spec = SortSpec.parse("-created_at", allowed=ALLOWED)
        assert spec.keys[-1].field == "id"
        assert spec.keys[-1].direction is SortDirection.DESC

    def test_parses_direction_prefix(self) -> None:
        spec = SortSpec.parse("severity,-detected_at", allowed=ALLOWED)
        assert spec.keys[0].direction is SortDirection.ASC
        assert spec.keys[1].direction is SortDirection.DESC

    def test_rejects_unlisted_field(self) -> None:
        """§8.3 — only indexed fields are sortable.

        An arbitrary ORDER BY is a full table sort, which on a large findings
        history is both a latency failure and a trivial denial-of-service.
        """
        with pytest.raises(UnsupportedSortFieldError):
            SortSpec.parse("password_hash", allowed=ALLOWED)

    def test_does_not_duplicate_explicit_id(self) -> None:
        spec = SortSpec.parse("id", allowed=ALLOWED)
        assert [k.field for k in spec.keys] == ["id"]

    def test_canonical_is_stable(self) -> None:
        a = SortSpec.parse("severity,-detected_at", allowed=ALLOWED)
        b = SortSpec.parse("severity,-detected_at", allowed=ALLOWED)
        assert a.canonical() == b.canonical()


class TestCursor:
    def test_round_trips(self) -> None:
        cursor = Cursor(
            sort="-created_at,-id", keys=("2026-08-01T00:00:00Z", "abc"), filter_hash="deadbeef"
        )
        assert Cursor.decode(cursor.encode()) == cursor

    def test_encoding_is_unpadded_urlsafe(self) -> None:
        """§7.3 — cursors travel in query strings, so `+`, `/`, and `=` are out."""
        encoded = Cursor(sort="-created_at", keys=("x",), filter_hash="0" * 8).encode()
        assert "=" not in encoded
        assert "+" not in encoded
        assert "/" not in encoded

    def test_rejects_garbage(self) -> None:
        with pytest.raises(InvalidCursorError):
            Cursor.decode("not-a-valid-cursor!!")

    def test_rejects_unknown_version(self) -> None:
        """§7.5 — an unsupported version is rejected, never interpreted."""
        import base64
        import json

        payload = {
            "v": CURSOR_VERSION + 99,
            "s": "-created_at",
            "k": [],
            "f": "0" * 8,
            "d": "forward",
        }
        raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        with pytest.raises(InvalidCursorError) as exc:
            Cursor.decode(raw)
        assert exc.value.details["reason"] == "unsupported_version"

    def test_rejects_cursor_from_different_sort(self) -> None:
        """§4.4 — a cursor is bound to the query that produced it."""
        spec = SortSpec.parse("-created_at", allowed=ALLOWED)
        cursor = Cursor(sort="severity,-id", keys=("high", "x"), filter_hash=filter_hash(None))
        with pytest.raises(InvalidCursorError) as exc:
            verify_cursor(cursor, spec, filter_hash(None))
        assert exc.value.details["reason"] == "sort_changed"

    def test_rejects_cursor_from_different_filters(self) -> None:
        """§7.2 — the filter hash is what makes this mismatch detectable.

        Without it the page would be positionally valid and semantically
        meaningless, which is worse than an error.
        """
        spec = SortSpec.parse("-created_at", allowed=ALLOWED)
        cursor = Cursor(
            sort=spec.canonical(),
            keys=("x", "y"),
            filter_hash=filter_hash({"severity": "critical"}),
        )
        with pytest.raises(InvalidCursorError) as exc:
            verify_cursor(cursor, spec, filter_hash(None))
        assert exc.value.details["reason"] == "filters_changed"


class TestFilterHash:
    def test_is_order_independent(self) -> None:
        """Dict ordering must not change the hash, or a cursor would break for
        no reason a caller could observe."""
        assert filter_hash({"a": 1, "b": 2}) == filter_hash({"b": 2, "a": 1})

    def test_differs_for_different_filters(self) -> None:
        assert filter_hash({"severity": "critical"}) != filter_hash({"severity": "high"})

    def test_none_and_empty_agree(self) -> None:
        assert filter_hash(None) == filter_hash({})


class TestLimitValidation:
    def test_default_applied(self) -> None:
        assert validate_limit(None) == DEFAULT_LIMIT

    def test_rejects_above_maximum(self) -> None:
        """§5 — REJECTED, NOT CLAMPED.

        A client asking for 500 that silently receives 100 concludes the
        collection has 100 items and stops: a data-loss bug that is very hard
        to find.
        """
        with pytest.raises(LimitExceededError) as exc:
            validate_limit(500)
        assert exc.value.details["requested_limit"] == 500
        assert exc.value.details["maximum_limit"] == MAX_LIMIT

    def test_rejects_zero_and_negative(self) -> None:
        for bad in (0, -1):
            with pytest.raises(LimitExceededError):
                validate_limit(bad)

    def test_resource_specific_maximum(self) -> None:
        """§5.1 — heavyweight resources lower the ceiling."""
        assert validate_limit(25, maximum=25) == 25
        with pytest.raises(LimitExceededError):
            validate_limit(26, maximum=25)
