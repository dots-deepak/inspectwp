"""Case-insensitive HTTP headers.

PURPOSE
    Give every scanner module one way to read a header, so a rule cannot miss
    a header because a server spelled it differently.

RESPONSIBILITIES
    Storage and lookup. It interprets nothing — parsing a `Set-Cookie` or a
    `Cache-Control` belongs to the module that cares about it.

WHY IT EXISTS
    RFC 9110 makes field names case-insensitive, and real servers use every
    spelling: `Content-Type`, `content-type`, `CONTENT-TYPE`. A rule checking
    `headers["Strict-Transport-Security"]` against a server that sent
    `strict-transport-security` would report a MISSING SECURITY HEADER on a
    site that has one — a false positive in the direction that costs user
    trust, which PROJECT_VISION.md §4 treats as a first-order failure.

    Duplicate names matter too. A response may carry several `Set-Cookie`
    lines, and a plain dict keeps only the last — silently discarding cookies a
    rule is meant to examine.

FUTURE MODULES THAT WILL USE IT
    Step 11 reads `Server` and `X-Powered-By`. Step 12's header scanner reads
    the whole security-header set. Step 13 reads `Strict-Transport-Security`.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping


class Headers(Mapping[str, str]):
    """An immutable, case-insensitive, multi-value header mapping.

    Behaves as `Mapping[str, str]` for the common case — `headers["server"]`
    returns one value — while `get_all` exposes every value for a repeated
    name.

    IMMUTABLE because headers are EVIDENCE. A finding cites what the server
    sent, and a rule that could mutate the response would make that citation
    unreliable — the recorded evidence would be whatever the last rule left
    behind rather than what arrived.
    """

    __slots__ = ("_order", "_values")

    def __init__(self, raw: Mapping[str, str] | list[tuple[str, str]] | None = None) -> None:
        # Lowercased name -> every value, in arrival order.
        self._values: dict[str, list[str]] = {}
        # Lowercased name -> the ORIGINAL casing, preserved for evidence.
        #
        # A finding that quotes `x-powered-by` when the server sent
        # `X-Powered-By` is quoting something the server did not send. The
        # difference is small and it is the kind of small inaccuracy that makes
        # a security report arguable.
        self._order: dict[str, str] = {}

        if raw is None:
            return

        items = raw if isinstance(raw, list) else list(raw.items())
        for name, value in items:
            self._add(name, value)

    def _add(self, name: str, value: str) -> None:
        key = name.strip().lower()
        self._values.setdefault(key, []).append(value.strip())
        self._order.setdefault(key, name.strip())

    # ── Mapping protocol ──────────────────────────────────────────────

    def __getitem__(self, name: str) -> str:
        """The FIRST value for a name.

        First rather than last, because when a server sends a header twice the
        first is what most clients and intermediaries act on — so it is the
        value that describes the behaviour a user actually experiences.
        """
        return self._values[name.strip().lower()][0]

    def __iter__(self) -> Iterator[str]:
        """Iterate ORIGINAL-CASED names, so a dump reads as the server sent it."""
        return iter(self._order.values())

    def __len__(self) -> int:
        return len(self._values)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.strip().lower() in self._values

    # ── Multi-value access ────────────────────────────────────────────

    def get_all(self, name: str) -> list[str]:
        """Every value for a name, in arrival order.

        REQUIRED FOR `Set-Cookie`, which is legitimately repeated and which a
        single-value read would truncate to one cookie. Also matters for
        `Link`, `Via`, and `Vary`.
        """
        return list(self._values.get(name.strip().lower(), []))

    def get(self, name: str, default: str | None = None) -> str | None:  # type: ignore[override]
        values = self._values.get(name.strip().lower())
        return values[0] if values else default

    def has(self, name: str) -> bool:
        """Whether a header is present at all.

        Distinct from a truthy value: `X-Frame-Options: ` with an empty value
        is PRESENT AND USELESS, and a rule needs to tell that apart from
        absent — the remediation differs.
        """
        return name.strip().lower() in self._values

    def to_dict(self) -> dict[str, str]:
        """A plain dict for evidence storage, original casing, first values.

        Lossy for repeated headers by design — evidence stored as JSONB needs a
        stable shape, and `raw_pairs()` is available when every value matters.
        """
        return {original: self._values[key][0] for key, original in self._order.items()}

    def raw_pairs(self) -> list[tuple[str, str]]:
        """Every name-value pair, original casing, arrival order."""
        return [
            (self._order[key], value) for key, values in self._values.items() for value in values
        ]

    def __repr__(self) -> str:
        return f"<Headers {len(self._values)} names>"


__all__ = ["Headers"]
