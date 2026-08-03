"""`RuleResult` and `Evidence` — what a rule returns.

PURPOSE
    Carry one rule's verdict about one target, with the evidence supporting it.

RESPONSIBILITIES
    Representation. It decides nothing — a rule fills it in, and Step 18's
    Findings Engine converts it.

ARCHITECTURE DECISIONS
    THERE ARE FOUR OUTCOMES, NOT TWO. Pass and fail are obvious; the other two
    are what keep the numbers honest:

      * SKIPPED — the rule did not apply. An HSTS rule on an `http://` site is
        not passing, and calling it a pass would inflate the security score for
        a site that cannot have the header at all.
      * ERROR — the rule broke. Not a pass either, and §17 requires the scan to
        continue while recording it.

    Collapsing either into "pass" makes a scan look better than it is, which
    PROJECT_VISION.md §4 treats as a first-order failure.

    NO DESCRIPTION, NO REMEDIATION TEXT. §14 is explicit: "No descriptions are
    stored here. Descriptions come from the Knowledge Base." A rule that
    carried its own remediation would duplicate the article, and the duplicate
    would be the one that goes stale — so a finding cites `KB-HDR-001` and the
    article supplies the words.

FUTURE INTEGRATION
    Step 18's Findings Engine maps a FAILED result onto a `FindingInstance`,
    stamping `knowledge_base_version` so a report regenerated in September
    cites the guidance given in March.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.models.enums import Confidence, Severity


class RuleOutcome(StrEnum):
    """The four things a rule execution can conclude. See the module docstring."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


@dataclass(slots=True)
class Evidence:
    """One observed fact supporting a verdict — RULE_ENGINE.md §15.

    §15: "Evidence should be sufficient for users to verify the finding."

    THAT IS THE TEST FOR EVERY FIELD HERE. A user reading a finding should be
    able to reproduce the observation with `curl` — which means the evidence
    must name what was looked at, where, and what was found.

    `expected` is included because "X-Frame-Options: ALLOWALL" means nothing to
    a user without knowing what it should have been. A finding that states only
    the observed value asks the user to already know the answer.
    """

    #: What was examined — a header name, a cookie name, a URL path.
    subject: str
    #: What was found. None means genuinely absent, which is itself the finding.
    observed: str | None = None
    #: What would have been acceptable.
    expected: str | None = None
    #: Where it was observed.
    location: str | None = None
    #: The unmodified header line or fragment — §Evidence's "Raw Response Header".
    raw: str | None = None
    #: How it was observed: `response_header`, `html_meta`, `cookie_attribute`.
    method: str = "response_header"
    observed_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "observed": self.observed,
            "expected": self.expected,
            "location": self.location,
            "raw": self.raw,
            "method": self.method,
            "observed_at": self.observed_at.isoformat(),
        }


@dataclass(slots=True)
class RuleResult:
    """One rule's verdict — RULE_ENGINE.md §14.

    `severity` and `confidence` are on the RESULT, not only on the rule,
    because a rule may legitimately downgrade either for a specific
    observation: a weak CSP is less severe than a missing one, and a value the
    rule could only partially parse warrants lower confidence than one it read
    cleanly.

    The rule's declared severity is the DEFAULT; this is what actually happened.
    """

    rule_id: str
    outcome: RuleOutcome
    severity: Severity | None = None
    confidence: Confidence = Confidence.HIGH
    evidence: list[Evidence] = field(default_factory=list)

    #: CVSS v3.1 base score for THIS observation.
    #:
    #: Travels with severity, for the same reason: a rule that downgrades a
    #: weak configuration below a missing one must carry the matching score, or
    #: a report shows a Medium finding with a High score and the reader has to
    #: decide which to believe. `finding_instances.cvss_score` is where it lands.
    cvss_score: float | None = None

    #: The article this finding cites — `KB-HDR-001`.
    #:
    #: §14 keeps descriptions out of the finding, so this reference is how a
    #: report gets its words. A failed result without one produces a finding a
    #: user cannot act on.
    knowledge_base_id: str | None = None

    #: A short machine-readable label for WHICH failure occurred, when a rule
    #: can fail in several ways — `header_absent`, `max_age_too_short`. It is
    #: not a message; the article supplies those.
    detail_code: str | None = None

    duration_ms: int = 0
    error: str | None = None
    evaluated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def is_finding(self) -> bool:
        """Whether this produces a Finding Instance.

        ONLY A FAILURE DOES. A pass is the absence of a problem and storing one
        finding per passing rule per scan would multiply the largest table in
        the schema by the rule count for no benefit — the Scan Session's
        `rules_passed` already carries that number.
        """
        return self.outcome is RuleOutcome.FAILED

    @property
    def counts_as_executed(self) -> bool:
        """Whether the rule actually ran.

        Skipped and errored rules did not evaluate the target, and counting
        them as executed would overstate coverage — a scan reporting "47 of 47
        rules executed" when nine were skipped is telling the user something
        untrue.
        """
        return self.outcome in (RuleOutcome.PASSED, RuleOutcome.FAILED)

    def to_evidence_payload(self) -> dict[str, Any]:
        """The JSONB payload stored on a Finding Instance."""
        return {
            "rule_id": self.rule_id,
            "detail_code": self.detail_code,
            "confidence": self.confidence.value,
            "items": [item.to_dict() for item in self.evidence],
            "evaluated_at": self.evaluated_at.isoformat(),
        }

    # ── Constructors ──────────────────────────────────────────────────
    #
    # Named constructors rather than raw instantiation, so a rule states its
    # verdict in one line and cannot accidentally produce a FAILED result with
    # no evidence — which would be a finding a user cannot verify.

    @classmethod
    def passed(cls, rule_id: str, *, evidence: list[Evidence] | None = None) -> RuleResult:
        return cls(rule_id=rule_id, outcome=RuleOutcome.PASSED, evidence=evidence or [])

    @classmethod
    def failed(
        cls,
        rule_id: str,
        *,
        severity: Severity,
        evidence: list[Evidence],
        knowledge_base_id: str | None = None,
        confidence: Confidence = Confidence.HIGH,
        detail_code: str | None = None,
        cvss_score: float | None = None,
    ) -> RuleResult:
        """A failure. EVIDENCE IS REQUIRED, not optional.

        §15: "Every finding requires evidence." A failing rule that produced
        none has asserted a problem it cannot show, and a user cannot verify
        it — which is the definition of a finding they will not trust.
        """
        if not evidence:
            raise ValueError(
                f"Rule {rule_id} returned FAILED with no evidence; "
                "RULE_ENGINE.md §15 requires every finding to be verifiable."
            )
        return cls(
            rule_id=rule_id,
            outcome=RuleOutcome.FAILED,
            severity=severity,
            confidence=confidence,
            evidence=evidence,
            knowledge_base_id=knowledge_base_id,
            detail_code=detail_code,
            cvss_score=cvss_score,
        )

    @classmethod
    def skipped(cls, rule_id: str, reason: str) -> RuleResult:
        """Not applicable. See the module docstring for why this is not a pass."""
        return cls(rule_id=rule_id, outcome=RuleOutcome.SKIPPED, detail_code=reason)

    @classmethod
    def errored(cls, rule_id: str, error: str) -> RuleResult:
        return cls(rule_id=rule_id, outcome=RuleOutcome.ERROR, error=error)


__all__ = ["Evidence", "RuleOutcome", "RuleResult"]
