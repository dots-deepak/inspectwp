"""FIL-006 — Environment File Exposure.

PURPOSE
    Report a `.env` file readable over HTTP. This is the highest-impact finding
    InspectWP can produce passively.

DETECTION LOGIC
    A collector-confirmed artifact exists for `/.env` or `/.env.local`.

    Confirmation requires a `KEY=value` assignment in the body, not merely a 200 —
    see INF-005's DETECTION LOGIC for the three gates and why each is needed.

    WHY THIS IS THE WORST ONE. There is no exploitation step to describe. The file
    is fetched with a single unauthenticated `GET` and its entire contents are
    disclosed: database host, username and password, mail credentials, third-party
    API keys, and the application signing secret. It usually grants direct
    database access without touching the application at all.

    A `.env` FILE HAS NO BENIGN FORM. That is what separates this from INF-005: a
    `web.config` may hold nothing but routing rules, so INF-005 is High. A `.env`
    exists to hold secrets, so a readable one is Critical unconditionally.

EVIDENCE
    The path, the status and content type, the byte count, a REDACTED excerpt, and
    the absolute URL.

    THE EXCERPT IS THE MOST DANGEROUS TEXT THIS CODEBASE HANDLES. It is a set of
    live credentials, and it flows into a finding, an HTML report, a PDF, and the
    AI layer's context. `FetchedArtifact.redacted_snippet()` strips assignments
    whose key looks sensitive and refuses PEM blocks outright, and this rule never
    reaches for `body_snippet`.

    The customer does not need their password quoted back to be convinced; they
    need the URL and the status.

SEVERITY
    Critical, per SCANNER_CATALOG.md §7. CVSS 9.8
    (AV:N/AC:L/PR:N/UI:N/S:N/C:H/I:H/A:H) — unauthenticated network read yielding
    credentials that grant write access to the data store.

KNOWLEDGE BASE
    KB-FIL-006, which is already seeded and published.

FALSE POSITIVE PREVENTION
    * A confirmed content signature is required. `_is_dotenv` demands an
      uppercase `KEY=` on its own line and rejects HTML first, so a soft-404 page
      cannot satisfy it.
    * `.env.example` and `.env.sample` are NOT probed. They are meant to be public
      and contain placeholders, so a finding on one would be a false positive by
      construction — the collector's path list excludes them deliberately.
    * An unprobed path SKIPS. If the budget was exhausted or the target was
      unreachable, this rule must not report a pass — an unspent budget reading as
      "no `.env` found" is the most consequential version of that bug.

PERFORMANCE
    No request of its own. Two lookups against the shared artifact set.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, FileExposureRule
from app.scanners.rules.disclosure.known import ENV_PATHS

_EXPECTED = "404 or 403 — and every credential in the file rotated"


@register_rule
class EnvironmentFileExposure(FileExposureRule):
    rule_id = "FIL-006"
    slug = "environment_file_exposure"
    rule_name = "Environment File Exposure"
    version = "1.0.0"
    severity = Severity.CRITICAL
    knowledge_base_id = "KB-FIL-006"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-538", "CWE-200")
    cvss = 9.8
    #: First in the pack. A customer reading a report needs this at the top, and
    #: §12's ordering is by category, so `priority` is what places it within one.
    priority = 5
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.3 names this rule explicitly: "One GET request returns credentials."
    exploitability = Exploitability.TRIVIAL

    paths = ENV_PATHS

    async def detect(self, context: RuleContext) -> RuleResult | None:
        artifacts = self.artifacts_for(context, self.paths)
        if artifacts is None:  # pragma: no cover - applies_to already skipped
            return None

        readable = artifacts.readable(*self.paths)
        if not readable:
            return None

        evidence = [self.file_evidence(artifact, expected=_EXPECTED) for artifact in readable]
        evidence.append(
            Evidence(
                subject="Credential exposure window",
                # Stated because it changes what the customer must DO. Blocking
                # the path does not un-disclose a file that may already have been
                # retrieved and indexed; rotation is the actual remediation, and a
                # finding that omits that leads to a false sense of resolution.
                observed="unknown — the file may already have been retrieved",
                expected="every secret in the file treated as compromised and rotated",
                location=readable[0].url,
                method="file_probe",
            )
        )

        return self.fail(evidence, detail_code="env_file_readable")
