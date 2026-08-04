"""Findings Engine — `RuleResult` becomes `FindingInstance`.

WHAT IS HERE
    The layer between the rule engine, which decides, and the database, which
    remembers. `RULE_ENGINE.md` §4 says the rule engine is NOT responsible for
    database operations and §1 says "its responsibility ends after producing
    verified findings". This package is what picks them up.

THE PIPELINE, IN THE ORDER THE STEP 21 BRIEF SPECIFIES

        RuleResult
            |
        builder.py        one candidate per failed result
            |
        deduplicator.py   one row per fingerprint
            |
        evidence.py       the JSONB payload, redacted and typed
            |
        mapper.py         security_check_id + pinned knowledge_base version
            |
        builder.py        severity, risk level and CVSS normalised
            |
        engine.py         one INSERT for the whole scan
            |
        lifecycle.py      earlier findings resolved or reopened

    `serializer.py` is the read half: it turns a persisted row plus its history
    into the payload `docs/04_API/findings.md` §3.1 documents.

THE THREE DECISIONS EVERYTHING ELSE FOLLOWS FROM

    1. A FINDING BELONGS TO ONE SCAN, AND A RE-SCAN CREATES A NEW ROW.
       `relationships.md` §8 makes it 1:N from the scan session and
       `finding_instances.md` §1 calls a finding "an immutable record of what
       the scanner observed at a particular point in time". So "update the
       existing finding" cannot mean writing to a previous scan's row.

       It means two different things at two different scopes, and separating
       them is the whole design:

         WITHIN one scan   two results with one fingerprint produce ONE row
         ACROSS scans      a new row, and the earlier row's LIFECYCLE moves

       `finding_instances.md` §9 authorises exactly the second: "Verification
       creates a new scan session and updates the lifecycle of related findings
       where appropriate."

    2. HISTORY IS DERIVED, NOT STORED.
       `findings.md` §3.1 defines `occurrence_count` as "consecutive scans in
       which this rule has fired" and `first_detected_at` as "first detection of
       this rule on this website" — both properties of a SERIES of immutable
       rows, not of any one row. `idx_finding_instances_website_rule` exists for
       precisely that query. So there is no counter to increment and nothing that
       can drift out of step with the rows it counts.

    3. ONLY THE SCANNER MAY RESOLVE A FINDING.
       `findings.md` §8.5 calls this "the most consequential rule in this
       document": a product that lets users self-declare fixes reports claims
       rather than observations. `lifecycle.py` splits the transition table in
       two — what a user may do, and what an observation may do — and there is
       no path from the first to `resolved`.

WHAT THIS PACKAGE MUST NEVER DO
    * Modify evidence after capture (`finding_instances.md` §5, §20).
    * Delete a finding. There is no delete path here or in the repository.
    * Recompute a historical severity, score, or article version. §11: "Historical
      reports must always display the stored snapshot."
    * Generate remediation prose. §1: "A finding does not contain the security
      explanation itself." Guidance is resolved through the pinned article.
    * Let AI write anything. §12 makes AI output supplemental, and the absence of
      any write path reachable from the AI layer is what makes that structural.

FUTURE INTEGRATION
    Step 21's score engine reads the persisted rows rather than the `RuleResult`
    list, so a score and the findings behind it can never disagree. Reports and
    the dashboard read through `serializer.py`.
"""

from app.scanners.findings.builder import CandidateFinding, FindingBuilder
from app.scanners.findings.deduplicator import Deduplicator, fingerprint_for
from app.scanners.findings.engine import FindingsEngine, FindingsReport
from app.scanners.findings.evidence import EvidenceType, build_evidence
from app.scanners.findings.lifecycle import FindingLifecycle
from app.scanners.findings.mapper import KnowledgeBaseMapper, RuleMapping
from app.scanners.findings.serializer import FindingHistory, serialize_finding

__all__ = [
    "CandidateFinding",
    "Deduplicator",
    "EvidenceType",
    "FindingBuilder",
    "FindingHistory",
    "FindingLifecycle",
    "FindingsEngine",
    "FindingsReport",
    "KnowledgeBaseMapper",
    "RuleMapping",
    "build_evidence",
    "fingerprint_for",
    "serialize_finding",
]
