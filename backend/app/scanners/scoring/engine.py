"""Score engine — findings become a score, a grade and a ranked action list.

PURPOSE
    Run the whole scoring pipeline for one scan: normalise, weight, score each
    category, combine, grade, and rank the recommendations.

RESPONSIBILITIES
    Sequencing and the lookups the arithmetic needs. Every number is computed by
    `calculator.py`; every threshold lives in `weights.py` and `grading.py`.

ARCHITECTURE DECISIONS

    DETERMINISTIC, AND STRUCTURALLY SO. The Step 22 brief requires it and forbids
    AI. Three properties make it checkable rather than asserted:

      * no clock — `now` is a parameter wherever a window is measured
      * no randomness, and no iteration over an unordered set that reaches output
      * no AI import, anywhere in the package

    `test_no_ai_in_the_scoring_package` asserts the third against the source, the
    same way the rule packs assert they hold no HTTP client. The same findings and
    the same version always produce the same score, which is what makes
    `reports.md` §10.4's "a regenerated report contains identical content" possible.

    THE SCORE IS COMPUTED FROM THE PERSISTED ROWS, NOT FROM `RuleResult` OBJECTS.
    An administrator's catalog edit can change what a finding was STORED with
    (`findings/builder.py`, `normalise_severity`), so a score taken from the rule
    results could disagree with the findings a customer is looking at. Reading the
    rows means the score and the list beneath it are the same data.

    STATUS FILTERING IS PART OF THE VERSIONED CONFIG.
    `findings.md` §9.5 excludes false positives from the score; the Step 22 brief
    calls resolved findings "no penalty" and ignored ones "optional configuration".
    Both are `ScoringConfig` flags, so which findings counted is recoverable from
    the version a scan cites — not from whatever the code happened to do that month.

    DEDUPLICATION IS ALREADY DONE, AND IS RE-ASSERTED ANYWAY.
    The brief requires that duplicates never double count. Step 20's Findings Engine
    guarantees one row per fingerprint per scan, so the rows handed here are already
    unique. `_dedupe` re-checks by fingerprint regardless, because the cost is one
    set and the failure mode — a category silently scored twice for one issue — is
    invisible in the output.

    RECOMMENDATIONS ARE COMPUTED ONCE, AT SCAN TIME, AND STORED.
    `RISK_PRIORITIZATION.md` §5.8 requires deterministic tie-breaking so a
    regenerated report matches. Recomputing at read time would satisfy determinism
    but not stability: a finding acknowledged since the scan would reorder the list.
    So the ranking is frozen with the scan, and the API filters the stored list by
    current status — which honours §7.4 without recomputing an order.

PERFORMANCE
    Two queries per scan, both index-backed: one over `security_checks` for the
    categories and one over `knowledge_base` for fix effort, each `IN`-filtered on
    the ids that actually appear. Plus one over prior findings for recurrence, which
    reuses the Findings Engine's own bounded query. Everything else is arithmetic
    over tens of rows.

    It runs in a worker after the network phase, so it competes with nothing a user
    is waiting on.

FUTURE EXTENSIBILITY
    A new algorithm is a new `ScoringConfig` in `SCORING_VERSIONS`; this file does
    not change. Exploitability becoming a `security_checks` column changes only
    `_exploitability_for`. A per-website weight profile becomes a third precedence
    tier in `config_for` and nothing here moves.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog

from app.models.enums import (
    Confidence,
    Exploitability,
    FindingStatus,
    RiskLevel,
    RuleCategory,
    Severity,
)
from app.scanners.scoring.calculator import (
    PriorityInput,
    PriorityScore,
    ScoreBreakdown,
    build_breakdown,
    rank,
)
from app.scanners.scoring.categories import assess
from app.scanners.scoring.grading import band_label, grade_for, risk_level_for
from app.scanners.scoring.weights import CURRENT_SCORE_VERSION, ScoringConfig, config_for

logger = structlog.get_logger(__name__)

#: `RISK_PRIORITIZATION.md` §7.3 — "`AI_SUMMARIES.md` §5.1 bounds
#: `recommended_priorities` at five."
#:
#: §7.3: "A list of fifteen prioritized actions is not a prioritization... five is
#: the number a user can hold in mind and work through in a session."
MAX_RECOMMENDATIONS = 5

#: Statuses excluded from scoring when the config says so.
_DISPUTED = FindingStatus.FALSE_POSITIVE
_FIXED = (FindingStatus.RESOLVED, FindingStatus.CLOSED)


@dataclass(slots=True)
class ScoreResult:
    """One scan's score, ready to persist and to serve."""

    #: `None` when no category was assessed — never 0. See `calculator.py`.
    overall: int | None
    grade: str | None
    risk_level: RiskLevel | None
    version: str
    breakdown: ScoreBreakdown
    recommendations: list[PriorityScore] = field(default_factory=list)
    severity_counts: dict[str, int] = field(default_factory=dict)
    excluded_by_status: int = 0
    duplicates_ignored: int = 0

    @property
    def scored(self) -> bool:
        return self.overall is not None

    def to_columns(self) -> dict[str, Any]:
        """The `scan_sessions` values. Passed straight to `record_result`."""
        return {
            "security_score": self.overall,
            "grade": self.grade,
            "risk_level": self.risk_level,
            "score_algorithm_version": self.version,
        }

    def to_summary(self) -> dict[str, Any]:
        """The `rule_execution_summary.score` record.

        THE BREAKDOWN IS STORED, NOT RECOMPUTED LATER, and that is what keeps it
        consistent with the stored overall score. Recomputing category scores under a
        newer algorithm would produce rows that do not combine to the number beside
        them — a payload that visibly contradicts itself.

        `finding_instances.md` §11: "Historical reports must always display the stored
        snapshot rather than recalculating risk using newer rules."
        """
        return {
            "version": self.version,
            "overall": self.overall,
            "grade": self.grade,
            "grade_label": None if self.grade is None else band_label(self.grade),
            "risk_level": None if self.risk_level is None else self.risk_level.value,
            "assessed_weight": self.breakdown.assessed_weight,
            "scored_findings": self.breakdown.scored_findings,
            "excluded_by_status": self.excluded_by_status,
            "duplicates_ignored": self.duplicates_ignored,
            "severity_counts": dict(self.severity_counts),
            "categories": [
                {
                    "category": row.category.value,
                    "score": row.score,
                    "weight": row.weight,
                    "effective_weight": row.effective_weight,
                    "findings": row.findings,
                    "penalty": row.penalty,
                    "assessed": row.assessed,
                    "worst_severity": (
                        None if row.worst_severity is None else row.worst_severity.value
                    ),
                }
                for row in self.breakdown.categories
            ],
            "recommendations": [
                {
                    "rule_id": item.rule_id,
                    "finding_id": None if item.finding_id is None else str(item.finding_id),
                    "title": item.title,
                    "knowledge_base_id": item.knowledge_base_id,
                    "severity": item.severity.value,
                    "priority_score": item.score,
                    "factors": {
                        "severity_weight": item.severity_weight,
                        "confidence": item.confidence_factor,
                        "exploitability": item.exploitability_factor,
                        "recurrence": item.recurrence_factor,
                        "effort_bonus": item.effort_bonus,
                    },
                }
                for item in self.recommendations
            ],
        }


class ScoreEngine:
    """Scores one scan. Holds the caller's session for its two lookups."""

    def __init__(self, session: Any, *, config: ScoringConfig | None = None) -> None:
        self.session = session
        self.config = config or config_for()

    async def score_scan(
        self,
        *,
        scan_session_id: UUID,
        website_id: UUID,
        findings: list[Any],
        executed_rule_ids: set[str] | None = None,
        skipped_rule_ids: set[str] | None = None,
        now: datetime | None = None,
    ) -> ScoreResult:
        """Score one scan from its persisted findings.

        `executed_rule_ids` decides which categories were ASSESSED, and it is the
        input that keeps the score honest: without it a category with no rules would
        score 100 for having no findings, and four unbuilt packs would hand every
        site 65% of a perfect score for nothing. See `categories.py`.
        """
        executed = executed_rule_ids or set()
        skipped = skipped_rule_ids or set()

        scored, excluded = self._filter_by_status(findings)
        unique, duplicates = _dedupe(scored)

        rule_ids = {str(getattr(item, "rule_id", "")) for item in unique} | executed | skipped
        rule_ids.discard("")
        categories = await self._categories_for(rule_ids)

        assessments = assess(
            unique,
            category_of_finding={
                item: categories[str(item.rule_id)]
                for item in unique
                if str(getattr(item, "rule_id", "")) in categories
            },
            executed_by_category=_count_by_category(executed, categories),
            skipped_by_category=_count_by_category(skipped, categories),
        )

        unmapped = [
            str(item.rule_id)
            for item in unique
            if str(getattr(item, "rule_id", "")) not in categories
        ]
        if unmapped:
            # A finding whose rule has no catalog row cannot be attributed to a
            # category, so it cannot be scored. Logged loudly rather than absorbed:
            # silently dropping it UNDERSTATES the customer's risk, which is the one
            # direction of error this product must not make.
            logger.error(
                "scoring.finding_not_attributable",
                scan_id=str(scan_session_id),
                rule_ids=sorted(set(unmapped)),
            )

        breakdown = build_breakdown(assessments, self.config, excluded_findings=len(excluded))

        overall = breakdown.overall
        grade = None if overall is None else grade_for(overall)
        risk = (
            None
            if overall is None
            else risk_level_for(overall, findings_count=breakdown.scored_findings)
        )

        recommendations = await self._recommend(
            unique, website_id=website_id, scan_session_id=scan_session_id
        )

        result = ScoreResult(
            overall=overall,
            grade=grade,
            risk_level=risk,
            version=self.config.version,
            breakdown=breakdown,
            recommendations=recommendations,
            severity_counts=_severity_counts(unique),
            excluded_by_status=len(excluded),
            duplicates_ignored=duplicates,
        )

        logger.info(
            # The Step 23 brief's `ScoreCalculated` event.
            "scoring.calculated",
            scan_id=str(scan_session_id),
            website_id=str(website_id),
            score=overall,
            grade=grade,
            risk_level=None if risk is None else risk.value,
            version=self.config.version,
            assessed_categories=len(breakdown.assessed_categories()),
            scored_findings=breakdown.scored_findings,
            excluded=len(excluded),
        )
        return result

    # ── Status filtering ──────────────────────────────────────────────

    def _filter_by_status(self, findings: list[Any]) -> tuple[list[Any], list[Any]]:
        """Split findings into those that count and those the config excludes."""
        scored: list[Any] = []
        excluded: list[Any] = []
        for item in findings:
            status = _status(item)
            # Two separate config flags, checked in one expression. Kept as one
            # condition so a finding is appended in exactly one place — the version
            # with a branch per flag drifted the moment a third status was considered.
            disputed = status is _DISPUTED and not self.config.count_false_positives
            fixed = status in _FIXED and not self.config.count_resolved
            (excluded if disputed or fixed else scored).append(item)
        return scored, excluded

    # ── Lookups ───────────────────────────────────────────────────────

    async def _categories_for(self, rule_ids: set[str]) -> dict[str, RuleCategory]:
        """`rule_id -> category`, from `security_checks`. ONE query.

        The catalog is the authority, not the rule id prefix: `FIL-` and `INF-` rules
        share a package and belong to two categories, so a prefix heuristic would put
        every disclosure finding in the wrong bucket and silently reweight the score.
        """
        if not rule_ids:
            return {}
        from app.repositories.security_check import SecurityCheckRepository

        rows = await SecurityCheckRepository(self.session).get_all(
            filters={"rule_id": sorted(rule_ids)}, sort="rule_id"
        )
        return {row.rule_id: RuleCategory(row.category) for row in rows}

    async def _effort_for(self, findings: list[Any]) -> dict[UUID, tuple[str | None, int | None]]:
        """`knowledge_base row id -> (difficulty, minutes)`, at the PINNED version.

        Keyed on the finding's own `knowledge_base_id` foreign key, so the effort
        figures come from the article version the finding cites rather than the
        current one. `RISK_PRIORITIZATION.md` §4: "Difficulty and fix time come from
        the Knowledge Base article at its pinned version."
        """
        ids = {
            getattr(item, "knowledge_base_id", None)
            for item in findings
            if getattr(item, "knowledge_base_id", None) is not None
        }
        if not ids:
            return {}
        from app.repositories.knowledge_base import KnowledgeBaseRepository

        rows = await KnowledgeBaseRepository(self.session).get_all(
            filters={"id": sorted(ids, key=str)}, sort="id"
        )
        return {row.id: (row.fix_difficulty, row.estimated_fix_minutes) for row in rows}

    async def _recurrence_for(
        self, findings: list[Any], *, website_id: UUID, scan_session_id: UUID
    ) -> dict[Any, tuple[int, bool]]:
        """`finding -> (occurrence_count, reappeared)` for §5.5's factor.

        ONE query for every rule that produced a finding, grouped by fingerprint in
        Python — the same shape and the same bounded window the Findings Engine uses
        for reappearance, so a scan makes one such query rather than two.

        A finding with no prior occurrence is first-seen, which is factor 1.00, so an
        empty result is correct rather than missing.
        """
        rule_ids = sorted({str(getattr(item, "rule_id", "")) for item in findings} - {""})
        if not rule_ids:
            return {}

        from app.repositories.finding import FindingRepository
        from app.scanners.findings.deduplicator import fingerprint_of_row
        from app.scanners.findings.engine import REAPPEARANCE_WINDOW

        prior = await FindingRepository(self.session).prior_for_rules(
            website_id,
            rule_ids=rule_ids,
            exclude_scan_session_id=scan_session_id,
            limit=REAPPEARANCE_WINDOW * len(rule_ids),
        )
        grouped: dict[str, list[Any]] = defaultdict(list)
        for row in prior:
            grouped[fingerprint_of_row(row)].append(row)

        recurrence: dict[Any, tuple[int, bool]] = {}
        for item in findings:
            try:
                series = grouped.get(fingerprint_of_row(item), [])
            except AttributeError:  # pragma: no cover - a stub without the fields
                series = []
            # `prior_for_rules` returns newest first, so the head is the occurrence
            # immediately before this one.
            reappeared = bool(series) and _status(series[0]) in _FIXED
            recurrence[id(item)] = (len(series) + 1, reappeared)
        return recurrence

    # ── Recommendations ───────────────────────────────────────────────

    async def _recommend(
        self, findings: list[Any], *, website_id: UUID, scan_session_id: UUID
    ) -> list[PriorityScore]:
        """`RISK_PRIORITIZATION.md` §7.1's pipeline.

            exclude info and false positives
                -> compute priority per finding
                -> sort descending, §5.8 ties
                -> GROUP BY RULE
                -> take the top five

        GROUPING PRECEDES TRUNCATION, and §7.2 gives the reason: "A scan producing
        three findings from `HDR-002` across three paths yields one recommendation,
        not three. Without grouping, a single recurring rule could fill all five
        recommendation slots and hide four other issues."
        """
        candidates = [
            item
            for item in findings
            if _severity(item) is not Severity.INFO and _status(item) is not _DISPUTED
        ]
        if not candidates:
            return []

        effort = await self._effort_for(candidates)
        recurrence = await self._recurrence_for(
            candidates, website_id=website_id, scan_session_id=scan_session_id
        )

        inputs: list[PriorityInput] = []
        for item in candidates:
            severity = _severity(item)
            if severity is None:  # pragma: no cover - refused at build time
                continue
            occurrences, reappeared = recurrence.get(id(item), (1, False))
            difficulty, minutes = effort.get(getattr(item, "knowledge_base_id", None), (None, None))
            inputs.append(
                PriorityInput(
                    rule_id=str(item.rule_id),
                    severity=severity,
                    confidence=_confidence(item),
                    exploitability=_exploitability_for(str(item.rule_id)),
                    occurrence_count=occurrences,
                    reappeared=reappeared,
                    fix_difficulty=difficulty,
                    fix_minutes=minutes,
                    cvss_score=_cvss(item),
                    first_detected_at=getattr(item, "detected_at", None),
                    finding_id=getattr(item, "id", None),
                    title=_title(item),
                    knowledge_base_id=f"KB-{item.rule_id}",
                )
            )

        ranked = rank(inputs, self.config)

        seen: set[str] = set()
        grouped: list[PriorityScore] = []
        for item in ranked:
            if item.rule_id in seen:
                continue
            seen.add(item.rule_id)
            grouped.append(item)
            if len(grouped) == MAX_RECOMMENDATIONS:
                break
        return grouped


# ─────────────────────────────────────────────────────────────────────
# Field access — duck-typed so scoring tests need no database
# ─────────────────────────────────────────────────────────────────────


def _dedupe(findings: list[Any]) -> tuple[list[Any], int]:
    """One finding per fingerprint. See ARCHITECTURE DECISIONS.

    A finding whose fingerprint cannot be recomputed — a stub, a row with no
    evidence and no url — is KEPT rather than dropped. Dropping it would silently
    lower the customer's penalty, and the whole point of this check is to avoid
    counting the same issue twice, not to discard anything unfamiliar.
    """
    from app.scanners.findings.deduplicator import fingerprint_of_row

    seen: set[str] = set()
    unique: list[Any] = []
    duplicates = 0
    for item in findings:
        try:
            fingerprint = fingerprint_of_row(item)
        except AttributeError:
            unique.append(item)
            continue
        if fingerprint in seen:
            duplicates += 1
            continue
        seen.add(fingerprint)
        unique.append(item)
    return unique, duplicates


def _count_by_category(
    rule_ids: set[str], categories: dict[str, RuleCategory]
) -> dict[RuleCategory, int]:
    counts: dict[RuleCategory, int] = defaultdict(int)
    for rule_id in rule_ids:
        category = categories.get(rule_id)
        if category is not None:
            counts[category] += 1
    return dict(counts)


def _severity_counts(findings: list[Any]) -> dict[str, int]:
    counts = {member.value: 0 for member in Severity}
    for item in findings:
        severity = _severity(item)
        if severity is not None:
            counts[severity.value] += 1
    return counts


def _exploitability_for(rule_id: str) -> Exploitability:
    """The rule's exploitability class, from the registry.

    `CONDITIONAL` when the rule is not registered in this process — factor 1.00, so
    an unknown rule contributes no adjustment rather than a guessed one. See the
    `Exploitability` docstring for why this is not a column.
    """
    from app.scanners.rule_engine.registry import registry

    rule = registry.get(rule_id)
    return getattr(rule, "exploitability", Exploitability.CONDITIONAL)


def _severity(item: Any) -> Severity | None:
    raw = getattr(item, "severity", None)
    if isinstance(raw, Severity):
        return raw
    if isinstance(raw, str):
        try:
            return Severity(raw)
        except ValueError:  # pragma: no cover
            return None
    return None


def _confidence(item: Any) -> Confidence:
    raw = getattr(item, "confidence", None)
    if isinstance(raw, Confidence):
        return raw
    if isinstance(raw, str):
        try:
            return Confidence(raw)
        except ValueError:  # pragma: no cover
            return Confidence.HIGH
    return Confidence.HIGH


def _status(item: Any) -> FindingStatus | None:
    raw = getattr(item, "status", None)
    if isinstance(raw, FindingStatus):
        return raw
    if isinstance(raw, str):
        try:
            return FindingStatus(raw)
        except ValueError:  # pragma: no cover
            return None
    return None


def _cvss(item: Any) -> float | None:
    raw = getattr(item, "cvss_score", None)
    return None if raw is None else float(raw)


def _title(item: Any) -> str | None:
    """A label for the recommendation.

    The finding row carries no title — `findings.md` §3.4 resolves it from the
    pinned article at read time — so the rule id stands in here and the serializer
    substitutes the real title. Storing a title inside the score summary would put
    article prose on the scan, which `ADR-008` keeps out of detection records.
    """
    return getattr(item, "evidence_summary", None) or None


__all__ = [
    "CURRENT_SCORE_VERSION",
    "MAX_RECOMMENDATIONS",
    "ScoreEngine",
    "ScoreResult",
]
