"""Serializer — a stored finding, plus the history that is not stored.

PURPOSE
    Produce the payload `docs/04_API/findings.md` §3.1 documents, and derive the
    five history facts the Step 21 brief asks for from the immutable rows that
    already hold them.

RESPONSIBILITIES
    Read-side shaping. It writes nothing, and it resolves no guidance prose.

ARCHITECTURE DECISIONS

    HISTORY IS DERIVED FROM THE SERIES, NEVER COUNTED INTO A COLUMN.
    `findings.md` §3.1 defines `occurrence_count` as "consecutive scans in which
    this rule has fired" and `first_detected_at` as "first detection of this rule on
    this website". Both are properties of a SEQUENCE of immutable rows.

    A stored counter would be a second copy of a fact the rows already carry, and
    the two would eventually disagree: a re-scan that failed halfway, a row inserted
    by a backfill, a retried Celery task. When a counter and its rows disagree,
    which one is the history? Deriving removes the question.

    `occurrence_count` COUNTS THE CURRENT RUN, NOT THE WHOLE SERIES, because §3.1
    says "consecutive". A finding present in scans 1–4, resolved at 5, and back at 6
    is on occurrence 1 of a new run — not 5 — and reporting 5 would tell the
    customer an issue has been continuously present when they fixed it once.

    A RESOLVED ROW IN THE SERIES IS WHAT BREAKS THE RUN. Nothing else can: the rows
    do not record the scans that found nothing, so absence is only visible through
    the resolution the reconciler wrote. That is why `resolve_absent` matters beyond
    its own status change — it is the only durable record that a chain ended.

    THE PAYLOAD CONTAINS NO GUIDANCE PROSE.
    No description, no impact narrative, no remediation, no references. §3.3 and
    `DATA_MODEL.md` §9 forbid it, and `findings.md` §14 tests for its absence: "If
    either fails, the separation between detection and documentation has been broken
    in code regardless of what this document says."

    `title` IS THE ONE EXCEPTION, for §3.4's three reasons — it identifies rather
    than instructs, a findings list is unusable without it, and titles are stable
    across article versions. It is resolved from the PINNED article, not the current
    one, like everything else here.

    A DICT, NOT A PYDANTIC MODEL.
    The API layer validates this against `FindingResponse`, which means the
    serializer is testable without FastAPI and the schema stays the single
    declaration of the wire contract. Two Pydantic models — one to build, one to
    validate — would be the same fields written twice.

PERFORMANCE
    `FindingHistory.from_series` takes rows the caller already loaded and does no
    I/O. The list endpoint therefore loads history for a PAGE of findings, one
    indexed query per (website, rule) — see `FindingRepository.series_for`. Deriving
    history for a page of 50 is 50 short indexed reads, which is why §3.1's history
    fields are on the detail payload and the list payload carries only the cheap
    ones.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from app.models.enums import FindingStatus, Severity
from app.models.finding_instance import FindingInstance
from app.scanners.findings.lifecycle import CLOSED_STATUSES, is_open

#: Statuses that end a run of consecutive detections. See ARCHITECTURE DECISIONS.
#:
#: `FALSE_POSITIVE` is included: a disputed detection is not a continuing problem
#: from the customer's point of view, and counting it into a run would make an
#: `occurrence_count` of 9 out of a finding they told us was wrong eight times.
_RUN_BREAKING = CLOSED_STATUSES


@dataclass(frozen=True, slots=True)
class SeverityChange:
    """One point at which a rule's assessment of an issue changed.

    Derived, not recorded: two adjacent rows in a series with different severities
    are a severity change, and the snapshot on each row is what makes it visible.
    A rule whose severity was revised between the two scans shows up here, which is
    the intended reading — the finding did not change, our assessment of it did.
    """

    at: datetime
    previous: Severity
    current: Severity


@dataclass(frozen=True, slots=True)
class FindingHistory:
    """The Step 21 brief's five history facts, derived from one series."""

    #: §3.1's `first_detected_at`.
    first_seen: datetime
    last_seen: datetime
    #: Every occurrence ever recorded, across all runs.
    total_occurrences: int
    #: §3.1's `occurrence_count` — the CURRENT consecutive run.
    occurrence_count: int
    #: §3.1's `is_first_occurrence`.
    is_first_occurrence: bool
    #: Whether an earlier occurrence was resolved or closed — §9's "Reappeared".
    reappeared: bool
    severity_changes: tuple[SeverityChange, ...] = ()
    #: `(detected_at, status)` for every occurrence, oldest first.
    #:
    #: THE PER-ROW TRANSITION LOG IS NOT HERE, and cannot be: a row carries its
    #: CURRENT status, not the sequence it passed through. `finding_instances.md`
    #: §16 puts that sequence in the audit trail — which is where `lifecycle.py`
    #: writes it — and building a table for it is §18 Phase 2 work.
    status_timeline: tuple[tuple[datetime, FindingStatus], ...] = field(default=())

    @classmethod
    def from_series(
        cls, series: list[FindingInstance], *, current: FindingInstance
    ) -> FindingHistory:
        """Derive history for `current` from every occurrence of its fingerprint.

        `series` must be the rows sharing `current`'s fingerprint, in ANY order —
        they are sorted here, so a caller cannot produce wrong history by passing a
        descending query result to a method that assumed ascending.

        A series that does not contain `current` still works: it is added, so a
        caller holding an uncommitted candidate row gets correct history.
        """
        rows = sorted(
            {row.id: row for row in [*series, current]}.values(),
            key=lambda row: (row.detected_at, row.id),
        )

        severity_changes: list[SeverityChange] = []
        previous: FindingInstance | None = None
        for row in rows:
            if previous is not None and row.severity != previous.severity:
                severity_changes.append(
                    SeverityChange(
                        at=row.detected_at,
                        previous=Severity(previous.severity),
                        current=Severity(row.severity),
                    )
                )
            previous = row

        # The current run: rows from just after the last run-breaking row onward.
        run_start = 0
        for index, row in enumerate(rows):
            if row.id != current.id and FindingStatus(row.status) in _RUN_BREAKING:
                run_start = index + 1
        run = [row for row in rows[run_start:] if row.detected_at <= current.detected_at]

        return cls(
            first_seen=rows[0].detected_at,
            last_seen=rows[-1].detected_at,
            total_occurrences=len(rows),
            occurrence_count=max(1, len(run)),
            is_first_occurrence=rows[0].id == current.id,
            reappeared=any(
                row.id != current.id
                and FindingStatus(row.status) in (FindingStatus.RESOLVED, FindingStatus.CLOSED)
                for row in rows
                if row.detected_at < current.detected_at
            ),
            severity_changes=tuple(severity_changes),
            status_timeline=tuple((row.detected_at, FindingStatus(row.status)) for row in rows),
        )

    @classmethod
    def single(cls, current: FindingInstance) -> FindingHistory:
        """History for a finding whose series was not loaded.

        Used by the list endpoint, where loading a series per row would be an N+1.
        It reports the finding as its own first and only occurrence, which is TRUE
        FOR THE FIELDS IT FILLS: this row was detected then, and it is one
        occurrence of itself.

        `is_first_occurrence` would be a claim it cannot support, so callers using
        this must omit the history fields rather than serialise a default — see
        `serialize_finding(include_history=False)`.
        """
        return cls(
            first_seen=current.detected_at,
            last_seen=current.detected_at,
            total_occurrences=1,
            occurrence_count=1,
            is_first_occurrence=True,
            reappeared=False,
            status_timeline=((current.detected_at, FindingStatus(current.status)),),
        )


@dataclass(frozen=True, slots=True)
class FindingContext:
    """The joined values a finding payload needs but a finding row does not hold.

    All four come from tables the finding already references by foreign key.
    Resolving them at read time rather than denormalising them onto the row is what
    §3.3 requires — with `title`'s exception argued in §3.4.
    """

    project_id: UUID
    title: str
    category: str
    owasp_category: str | None = None
    cwe_id: str | None = None
    #: The newest published version of the article, for §7.4's `is_current_version`.
    current_knowledge_base_version: str | None = None


def serialize_finding(
    finding: FindingInstance,
    context: FindingContext,
    *,
    history: FindingHistory | None = None,
    include_evidence: bool = False,
) -> dict[str, Any]:
    """§3.1's resource representation.

    `history` is optional because deriving it costs a query per finding — see
    PERFORMANCE. When it is absent the history fields are OMITTED rather than
    defaulted: a list row claiming `is_first_occurrence: true` because nobody
    checked is worse than a list row that does not claim it.

    `include_evidence` inlines §6's object; §3.5 makes it an explicit expansion
    because evidence is substantially larger than the finding.
    """
    evidence = finding.evidence if isinstance(finding.evidence, dict) else None

    payload: dict[str, Any] = {
        "finding_id": finding.id,
        "scan_session_id": finding.scan_session_id,
        "website_id": finding.website_id,
        "project_id": context.project_id,
        "rule_id": finding.rule_id,
        "rule_version": finding.rule_version,
        "knowledge_base_id": _kb_identifier(finding, evidence),
        "knowledge_base_version": finding.knowledge_base_version,
        "title": context.title,
        "category": context.category,
        "severity": finding.severity,
        "confidence": finding.confidence,
        "cvss_score": None if finding.cvss_score is None else float(finding.cvss_score),
        "risk_level": finding.risk_level,
        "owasp_category": context.owasp_category,
        "cwe_id": context.cwe_id,
        "status": finding.status,
        "is_open": is_open(FindingStatus(finding.status)),
        "detected_value": _detected_value(evidence),
        "evidence_summary": finding.evidence_summary,
        "affected_url": finding.affected_url,
        "has_evidence": evidence is not None,
        "detected_at": finding.detected_at,
        "resolved_at": finding.resolved_at,
        "verified_at": finding.verified_at,
        "status_note": finding.verification_notes,
        "created_at": finding.created_at,
        "updated_at": finding.updated_at,
    }

    if history is not None:
        payload |= {
            "is_first_occurrence": history.is_first_occurrence,
            "occurrence_count": history.occurrence_count,
            "total_occurrences": history.total_occurrences,
            "first_detected_at": history.first_seen,
            "last_detected_at": history.last_seen,
            "reappeared": history.reappeared,
            "severity_changes": [
                {
                    "at": change.at,
                    "previous_severity": change.previous,
                    "severity": change.current,
                }
                for change in history.severity_changes
            ],
        }

    if include_evidence:
        payload["evidence"] = evidence

    return payload


def _kb_identifier(finding: FindingInstance, evidence: dict[str, Any] | None) -> str | None:
    """The human-facing `KB-HDR-001`, which the row stores only as a UUID.

    §3.1 puts the STRING on the wire. The row has the FK and the version string, so
    the identifier is reconstructed from the rule id — `SCANNER_CATALOG.md` §12 maps
    `HDR-001 -> KB-HDR-001` and that mapping is total by construction.

    Preferring the article's own `kb_id` when a caller has joined it would be
    marginally better; deriving it means the list endpoint does not need the join at
    all, and the mapping cannot produce a wrong answer for a rule that has an
    article — which every finding does, because the FK is NOT NULL.
    """
    if evidence is not None:
        recorded = evidence.get("knowledge_base_id")
        if isinstance(recorded, str) and recorded:
            return recorded
    return f"KB-{finding.rule_id}"


def _detected_value(evidence: dict[str, Any] | None) -> str | None:
    """§3.1's `detected_value`, read back out of the stored payload.

    Not a column: `finding_instances.md` §4 does not list one, and the value is the
    first evidence item's observation, which the payload already holds. Reading it
    back is what keeps the wire contract complete without a schema change.
    """
    if not evidence:
        return None
    items = evidence.get("items")
    if not isinstance(items, list) or not items:
        return None
    first = items[0]
    if not isinstance(first, dict):  # pragma: no cover - payload is built by us
        return None
    observed = first.get("observed")
    return observed if isinstance(observed, str) else None


__all__ = [
    "FindingContext",
    "FindingHistory",
    "SeverityChange",
    "serialize_finding",
]
