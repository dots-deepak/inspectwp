"""FIL-007 — Composer Files Accessible.

NEW RULE. Not in SCANNER_CATALOG.md §7; numbered above the documented FIL range so
FIL-001 to FIL-006 keep their documented meanings. Recorded in ROADMAP.md as a
catalog amendment.

PURPOSE
    Report `composer.json` or `composer.lock` readable over HTTP, which discloses
    the PHP dependency tree and its exact versions.

DETECTION LOGIC
    A collector-confirmed artifact exists for `/composer.json` or
    `/composer.lock`.

    Confirmation PARSES the body as JSON and requires a recognised key —
    `require` for the manifest, `packages` or `content-hash` for the lock. Parsing
    rather than substring-matching is what excludes a soft-404 page that happens
    to contain the word "packages".

    THE LOCK FILE IS THE MORE SERIOUS OF THE TWO, which is why they are reported
    with different detail codes. `composer.json` lists constraints —
    `"monolog/monolog": "^2.0"` — and tells an attacker what a site uses.
    `composer.lock` lists the EXACT resolved version of every direct and transitive
    dependency, which turns "what do they use" into "which published advisories
    apply to them" with no further requests.

    That is the whole risk here. Neither file contains a credential; both remove
    the reconnaissance an attacker would otherwise have to perform against the
    running application.

EVIDENCE
    Each confirmed path with its status, content type, a redacted excerpt, and the
    absolute URL. The excerpt shows the opening of the document so the customer can
    see it really is their manifest.

SEVERITY
    Medium. CVSS 5.3 (AV:N/AC:L/PR:N/UI:N/S:N/C:L/I:N/A:N).

    Above INF-011's Low because a full dependency tree with exact versions is
    materially more useful than one product version, and below FIL-003's High
    because nothing here is a credential or a dataset. Escalated to Medium-with-lock
    reasoning rather than to High, because the file still discloses only what
    software is installed.

KNOWLEDGE BASE
    KB-FIL-007.

FALSE POSITIVE PREVENTION
    * JSON PARSING plus a required key. A truncated read — the collector caps at
      eight kilobytes and a `composer.lock` is routinely larger — falls back to a
      strict structural test: the body must open with `{` and name a required key
      as a quoted key. That fallback is why a large lock file is still detected.
    * The soft-404 baseline is applied by the collector first.
    * An unprobed path SKIPS rather than passing.
    * A `composer.json` served with `Content-Type: text/html` is still judged on
      content, because the type a server declares for a static file is frequently
      wrong and the bytes are what an attacker reads.

PERFORMANCE
    No request of its own. Two lookups against the shared artifact set.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import (
    OWASP_MISCONFIGURATION,
    OWASP_VULNERABLE_COMPONENTS,
    FileExposureRule,
)
from app.scanners.rules.disclosure.known import COMPOSER_PATHS

_LOCK_PATH = "/composer.lock"
_EXPECTED = "404 or 403 — dependency manifests belong outside the document root"


@register_rule
class ComposerFilesAccessible(FileExposureRule):
    rule_id = "FIL-007"
    slug = "composer_files_accessible"
    rule_name = "Composer Files Accessible"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-FIL-007"
    owasp = (OWASP_MISCONFIGURATION, OWASP_VULNERABLE_COMPONENTS)
    cwe = ("CWE-200",)
    cvss = 5.3
    priority = 20
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.2 — one GET returns the dependency manifest. The CONTENT is less
    #: dangerous than a credential file, which is what SEVERITY records; how easily
    #: it is obtained is identical, which is what this records.
    exploitability = Exploitability.TRIVIAL

    paths = COMPOSER_PATHS

    async def detect(self, context: RuleContext) -> RuleResult | None:
        artifacts = self.artifacts_for(context, self.paths)
        if artifacts is None:  # pragma: no cover - applies_to already skipped
            return None

        readable = artifacts.readable(*self.paths)
        if not readable:
            return None

        evidence = [self.file_evidence(artifact, expected=_EXPECTED) for artifact in readable]

        lock = next((a for a in readable if a.path == _LOCK_PATH), None)
        if lock is not None:
            evidence.append(
                Evidence(
                    subject="Dependency version disclosure",
                    observed="exact resolved versions of every direct and transitive dependency",
                    expected="not disclosed — advisory matching should require access we do not grant",
                    location=lock.url,
                    method="file_probe",
                )
            )
            return self.fail(evidence, detail_code="composer_lock_readable")

        return self.fail(evidence, detail_code="composer_manifest_readable")
