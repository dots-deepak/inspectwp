"""Scan comparison response schema — docs/04_API/scans.md §11.3.

PURPOSE
    Define the wire contract for the comparison endpoints.

ARCHITECTURE DECISIONS

    §11.3's FIELD NAMES AND ORDER ARE THE CONTRACT. `current_scan`, `baseline_scan`,
    `score`, `severity_delta`, `resolved`, `introduced`, `persisting`, `reappeared`,
    `summary`, `computed_at` — all present, all named as documented. The Step 24 brief's
    additions (`verified`, `category_changes`, `changed`, `timeline`) sit after them, and
    §11.5's `rule_set_changed` and `rules_no_longer_available` with them.

    EVERY GROUP IS A LIST THAT IS PRESENT EVEN WHEN EMPTY. §11.3's own example shows
    `"reappeared": []`. A client rendering four sections must not have to distinguish
    "nothing reappeared" from "the key is missing" — and in a security product the second
    reading of an empty section is "we did not check".

    ENTRY ROWS ARE TYPED AS DICTS. Their shape is fixed by
    `verification/serializer.py`, and a second Pydantic declaration of the same fields is a
    second thing to keep in step. The same choice `ScanResponse.failure` and the score
    schemas make.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ComparisonResponse(BaseModel):
    """§11.3's comparison payload."""

    model_config = ConfigDict(extra="forbid")

    current_scan: dict[str, Any]
    baseline_scan: dict[str, Any]

    score: dict[str, Any]
    severity_delta: dict[str, dict[str, int]]

    #: §11.4's four categories.
    resolved: list[dict[str, Any]] = Field(default_factory=list)
    introduced: list[dict[str, Any]] = Field(default_factory=list)
    persisting: list[dict[str, Any]] = Field(default_factory=list)
    reappeared: list[dict[str, Any]] = Field(default_factory=list)

    summary: dict[str, int]

    # ── §11.5's constraint flags ──────────────────────────────────────
    #
    # `rules_no_longer_available` is the one that prevents a lie: a baseline finding whose
    # rule did not run in the current scan appears here and NOT in `resolved`.
    rule_set_changed: bool = False
    rules_no_longer_available: list[dict[str, Any]] = Field(default_factory=list)
    #: True when the current scan is a verification scan, which runs only some rules.
    partial_scan: bool = False

    # ── The Step 24 brief's additions ─────────────────────────────────
    #
    #: Something was resolved and nothing was introduced or reappeared. The question the
    #: brief's VERIFY FIX example asks.
    verified: bool = False
    category_changes: list[dict[str, Any]] = Field(default_factory=list)
    #: Persisting findings whose severity, evidence or pinned article changed. A VIEW of
    #: `persisting`, not a fifth category — the finding is still present.
    changed: list[dict[str, Any]] = Field(default_factory=list)
    timeline: dict[str, Any] | None = None

    computed_at: datetime | None = None


__all__ = ["ComparisonResponse"]
