"""Finding builder — one `RuleResult` becomes one candidate row.

PURPOSE
    Assemble every column value a `FindingInstance` needs, from a rule's verdict
    and the catalog mapping, without touching the database.

RESPONSIBILITIES
    Field assembly, severity normalisation, and the fingerprint stamp. It performs
    no I/O, so the whole conversion is testable without a session.

ARCHITECTURE DECISIONS

    ONLY A FAILURE PRODUCES A FINDING.
    `RuleResult.is_finding` is already the authority; this refuses anything else.
    A pass is the absence of a problem, and storing one finding per passing rule
    per scan would multiply the largest table in the schema by the rule count —
    `scan_sessions.rules_passed` already carries that number.

    A SKIP IS NOT A PASS AND IS ALSO NOT A FINDING. It is the honest statement
    that a check did not run, and it belongs in `rules_skipped`.

    SEVERITY IS A SNAPSHOT, TAKEN HERE, AND NEVER RECOMPUTED.
    `finding_instances.md` §6: "Future rule updates must not change historical
    severity." §11: "Historical reports must always display the stored snapshot
    rather than recalculating risk using newer rules." So the value written here is
    final, which is exactly why the precedence below is worth stating carefully —
    it is not adjustable afterwards.

    WHERE A MANUAL SEVERITY OVERRIDE LIVES, AND WHY IT IS NOT ON THE FINDING.
    The Step 21 brief asks for manual overrides. `findings.md` §3.1 marks a
    finding's severity NOT mutable, and `finding_instances.md` §6 says future rule
    updates must not change a historical severity — so a per-finding override is
    not merely unimplemented, it is forbidden: it would rewrite a snapshot that
    reports already cite.

    The documented override surface is the CATALOG ROW. `security_checks.md` §6
    calls `security_checks.severity` "the default risk level assigned by the rule",
    and §19 lists "Severity Updated" as an audited administrator action. An
    administrator lowering `HDR-002` to Medium is the manual override, and it takes
    effect on the next scan — never retroactively, because retroactive is the thing
    §11 forbids.

    `normalise_severity` is what makes that edit actually work. See its docstring
    for the one case where a rule wins instead.

    THE SECOND OVERRIDE IS SUPPRESSION, and it belongs to the lifecycle rather than
    to severity. `findings.md` §9.6 keeps executing a suppressed rule and records
    the finding as `false_positive`; see `lifecycle.py`.

FUTURE INTEGRATION
    Per-website severity overrides are `findings.md` §13 Phase 2/3 work and need a
    table this schema does not have. When one exists it becomes a third precedence
    tier here and nothing else changes, because the snapshot is already taken in
    one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog

from app.models.enums import Confidence, FindingStatus, RiskLevel, Severity
from app.scanners.findings.deduplicator import fingerprint_for
from app.scanners.findings.evidence import EvidenceBundle, EvidenceType, build_evidence
from app.scanners.findings.exceptions import EvidenceRequiredError
from app.scanners.findings.mapper import RuleMapping
from app.scanners.rule_engine.registry import registry
from app.scanners.rule_engine.result import RuleResult

logger = structlog.get_logger(__name__)

#: Severity -> the risk band a site would be in if this were its WORST finding.
#:
#: `RiskLevel` is documented as a scan-level assessment (`scan_sessions.md` §8),
#: and `finding_instances.md` §11 nonetheless requires a risk level in each
#: finding's snapshot. Reading it as "the band this finding alone implies" is what
#: makes the two coherent — the scan's band is then the worst of its findings'.
#:
#: `RiskLevel.PASSED` IS DELIBERATELY UNREACHABLE HERE. §RiskLevel: "a check that
#: found nothing wrong is a RESULT, not an absence." A finding is by definition not
#: that, and mapping Info onto `PASSED` would let a report show a finding labelled
#: as a pass.
_RISK_BY_SEVERITY: dict[Severity, RiskLevel] = {
    Severity.CRITICAL: RiskLevel.CRITICAL_RISK,
    Severity.HIGH: RiskLevel.HIGH_RISK,
    Severity.MEDIUM: RiskLevel.NEEDS_IMPROVEMENT,
    Severity.LOW: RiskLevel.GOOD,
    Severity.INFO: RiskLevel.EXCELLENT,
}


@dataclass(frozen=True, slots=True)
class CandidateFinding:
    """A finding that has been built but not yet written.

    FROZEN. Between building and insertion it passes through the deduplicator and
    the engine, and a field mutated in either would produce a row that no rule
    produced. The one thing that varies per insert — `scan_session_id` — is
    supplied at build time because the scan is known before any rule runs.
    """

    fingerprint: str

    scan_session_id: UUID
    website_id: UUID
    security_check_id: UUID
    knowledge_base_row_id: UUID

    rule_id: str
    rule_version: str
    detected_at: datetime

    severity: Severity
    risk_level: RiskLevel
    cvss_score: float | None
    confidence: Confidence

    knowledge_base_id: str
    knowledge_base_version: str

    evidence: dict[str, Any]
    evidence_summary: str | None
    detected_value: str | None
    affected_url: str | None
    evidence_type: EvidenceType

    #: Kept for logging and for the engine's report, not stored: the shape of the
    #: failure (`header_absent`, `max_age_too_short`). It is inside the evidence
    #: payload, where `fingerprint_of_row` reads it back.
    detail_code: str | None = None

    def to_row(self) -> dict[str, Any]:
        """The `finding_instances` INSERT values.

        `status` is set explicitly rather than left to the column default. The
        default exists for a hand-written INSERT; being explicit here means the
        starting state of a finding is visible in the code that creates it, which
        is where a reader looks for it.

        NO `description`, `recommendation`, `remediation` OR `ai_explanation` KEY.
        `finding_instances.md` §1 keeps guidance in the article, and
        `FRONTEND_TESTING.md` §10.3 asserts the finding object LACKS those fields —
        so their absence here is enforced rather than conventional.
        """
        return {
            "scan_session_id": self.scan_session_id,
            "website_id": self.website_id,
            "security_check_id": self.security_check_id,
            "knowledge_base_id": self.knowledge_base_row_id,
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "detected_at": self.detected_at,
            "severity": self.severity,
            "risk_level": self.risk_level,
            "cvss_score": self.cvss_score,
            "confidence": self.confidence,
            "knowledge_base_version": self.knowledge_base_version,
            "evidence": self.evidence,
            "evidence_summary": self.evidence_summary,
            "affected_url": self.affected_url,
            "status": FindingStatus.DETECTED,
        }


def normalise_severity(
    result: RuleResult, mapping: RuleMapping
) -> tuple[Severity, float | None]:
    """The severity and CVSS a finding is stamped with. Returns them TOGETHER.

    THE PAIR IS RESOLVED FROM ONE SOURCE, NEVER MIXED. Taking severity from the
    catalog and the score from the rule is how a report ends up showing a Medium
    finding with a 7.5 score, leaving the reader to decide which to believe.
    `RuleResult.cvss_score`'s own docstring names that failure.

    PRECEDENCE

      1. THE RULE, when it made a per-observation judgement — that is, when the
         severity it reported differs from the severity it declares by default. A
         weak CSP is genuinely less severe than a missing one, and only the rule
         knows which case it just saw. An administrator's blanket default cannot.

      2. THE CATALOG ROW, otherwise. This is the documented manual override
         (`security_checks.md` §6, §19). A rule reporting its own default has made
         no judgement to protect, so the operator's value applies.

      3. THE RULE'S REPORTED VALUE, when the rule is not registered in this
         process. Reachable from a stored result or a test, and preferring the
         concrete report over a guess is the safe direction.

      4. `Severity.INFO`, when there is nothing else at all. A finding must have a
         severity — the column is NOT NULL — and Info is the claim that asserts
         least.

    A NULL CVSS IS NOT AN ABSENT ONE. `HDR-014`, `DNS-009` and `DNS-012`
    deliberately publish no score, because giving an operational note a measured
    number makes it look like a rated vulnerability. So a `None` from the chosen
    source is passed through, never filled in from the other.
    """
    declared = registry.get(result.rule_id)
    declared_severity = declared.severity if declared is not None else None

    if result.severity is None:
        return mapping.catalog_severity, mapping.catalog_cvss

    if declared_severity is not None and result.severity is declared_severity:
        # Case 2 — the rule reported its default, so the catalog row wins. Both
        # fields come from the catalog, together.
        return mapping.catalog_severity, mapping.catalog_cvss

    # Case 1 or 3 — the rule's own report, with its own score.
    return result.severity, result.cvss_score


def risk_level_for(severity: Severity) -> RiskLevel:
    """The finding's risk band. See `_RISK_BY_SEVERITY`."""
    return _RISK_BY_SEVERITY[severity]


class FindingBuilder:
    """Builds candidates. Holds no session and no per-scan state beyond its ids."""

    def __init__(self, *, scan_session_id: UUID, website_id: UUID, target_url: str) -> None:
        self.scan_session_id = scan_session_id
        self.website_id = website_id
        self.target_url = target_url

    def build(self, result: RuleResult, mapping: RuleMapping) -> CandidateFinding:
        """One candidate from one FAILED result.

        Raises `EvidenceRequiredError` for a failure with no evidence, and
        `ValueError` for a result that is not a failure — the second is a caller
        bug rather than a data condition, so it is not a `FindingsEngineError` the
        engine will politely absorb.
        """
        if not result.is_finding:
            raise ValueError(
                f"Rule {result.rule_id!r} returned {result.outcome.value}; "
                "only a FAILED result produces a finding."
            )
        if not result.evidence:
            raise EvidenceRequiredError(result.rule_id)

        bundle: EvidenceBundle = build_evidence(result, target_url=self.target_url)
        severity, cvss = normalise_severity(result, mapping)

        fingerprint = fingerprint_for(
            website_id=self.website_id,
            rule_id=result.rule_id,
            detail_code=result.detail_code,
            location=bundle.affected_url,
            identity_items=bundle.identity_items,
        )

        # Recorded in the payload for export and support; never read back as an
        # authority — see `deduplicator.py`, WHY IT IS NOT A COLUMN.
        payload = dict(bundle.payload)
        payload["fingerprint"] = fingerprint

        return CandidateFinding(
            fingerprint=fingerprint,
            scan_session_id=self.scan_session_id,
            website_id=self.website_id,
            security_check_id=mapping.security_check_id,
            knowledge_base_row_id=mapping.knowledge_base_row_id,
            rule_id=result.rule_id,
            rule_version=mapping.rule_version,
            detected_at=result.evaluated_at,
            severity=severity,
            risk_level=risk_level_for(severity),
            cvss_score=cvss,
            # The rule's own, always. Confidence describes the DETECTION METHOD —
            # `DNS-004` reports Medium because selector probing cannot establish
            # absence — and that is not a policy an operator overrides.
            confidence=result.confidence,
            knowledge_base_id=mapping.knowledge_base_id,
            knowledge_base_version=mapping.knowledge_base_version,
            evidence=payload,
            evidence_summary=bundle.summary,
            detected_value=bundle.detected_value,
            affected_url=bundle.affected_url,
            evidence_type=bundle.evidence_type,
            detail_code=result.detail_code,
        )


__all__ = [
    "CandidateFinding",
    "FindingBuilder",
    "normalise_severity",
    "risk_level_for",
]
