"""Findings Engine failures.

PURPOSE
    Give each way the engine can refuse to build a finding its own type, so the
    caller can decide per finding rather than losing a whole scan.

RESPONSIBILITIES
    Classification. These carry no HTTP concern — the API-facing lifecycle errors
    live in `app/exceptions/finding.py`, because a service raising an `AppError`
    is how the error envelope is produced and the scanner has no envelope.

ARCHITECTURE DECISIONS
    EVERY FAILURE HERE IS A PLATFORM DEFECT, NOT SOMETHING A SCANNED SITE CAN
    CAUSE. A rule that fired but has no catalog row, or a catalog row with no
    published article, is a seeding gap. `docs/04_API/findings.md` §7.7 says of
    the equivalent API codes: "The last two should never occur... The codes exist
    so the violation is loud rather than silent."

    That is why each one names the rule id: the log line has to be enough to fix
    the data without reproducing the scan.

    ONE UNMAPPED RULE MUST NOT COST A SCAN ITS OTHER FIFTY FINDINGS. The engine
    catches these per candidate, records the rule id in its report, and persists
    everything else. Raising through would mean a single missing seed row turned
    a complete scan into a failed one — losing real findings to protect a
    counter.

    THEY ARE NOT `AppError` SUBCLASSES, deliberately. An `AppError` becomes an
    HTTP response, and nothing in this package runs inside a request: the engine
    runs in a Celery worker where a status code has no meaning and a stack trace
    is the only reader.
"""

from __future__ import annotations


class FindingsEngineError(Exception):
    """Base class. Catching this catches every per-candidate refusal."""


class RuleNotInCatalogError(FindingsEngineError):
    """A rule produced a finding but has no `security_checks` row.

    `security_checks.md` §1 calls that table "the master catalog of scanner
    capabilities", and `finding_instances.security_check_id` is NOT NULL with an
    FK — so a finding for an uncatalogued rule cannot be stored at all.

    Reachable only if a rule is registered in code without a seed row. It is
    exactly what `test_catalog_parity` exists to prevent, and this exception is
    the runtime backstop for the case where the seed was never run.
    """

    def __init__(self, rule_id: str) -> None:
        self.rule_id = rule_id
        super().__init__(
            f"Rule {rule_id!r} produced a finding but has no security_checks row. "
            "Run the catalog seed."
        )


class KnowledgeBaseArticleMissingError(FindingsEngineError):
    """A rule's catalog row exists but no PUBLISHED article does.

    `SCANNER_MODULES.md` §23 requires every rule to map to exactly one Knowledge
    Base entry, and `finding_instances.md` §5 makes the reference mandatory:
    "Every finding references one Knowledge Base entry."

    A DRAFT ARTICLE DOES NOT COUNT, and that is the point of raising rather than
    falling back to it. `knowledge_base.md` §8 restricts reports and dashboards to
    published entries; pinning a finding to a draft would put unreviewed security
    advice into a customer's report under our name, permanently, because the pin
    is immutable.
    """

    def __init__(self, rule_id: str, knowledge_base_id: str | None = None) -> None:
        self.rule_id = rule_id
        self.knowledge_base_id = knowledge_base_id
        super().__init__(
            f"Rule {rule_id!r} has no published knowledge base article"
            f"{f' for {knowledge_base_id}' if knowledge_base_id else ''}. "
            "Seed and publish the article before this rule can produce findings."
        )


class EvidenceRequiredError(FindingsEngineError):
    """A failed result reached the builder with no evidence.

    `RULE_ENGINE.md` §15: "Every finding requires evidence." `RuleResult.failed()`
    already refuses to construct one, so this is the second gate — for a result
    assembled by hand, in a test, or by a future rule base class that bypasses the
    constructor.

    Two gates rather than one because the consequence is a finding a user cannot
    verify, which `PROJECT_VISION.md` §4 treats as a first-order failure.
    """

    def __init__(self, rule_id: str) -> None:
        self.rule_id = rule_id
        super().__init__(
            f"Rule {rule_id!r} returned a finding with no evidence; "
            "RULE_ENGINE.md §15 requires every finding to be verifiable."
        )


__all__ = [
    "EvidenceRequiredError",
    "FindingsEngineError",
    "KnowledgeBaseArticleMissingError",
    "RuleNotInCatalogError",
]
