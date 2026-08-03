"""INF-005 — Sensitive File Exposure (configuration files).

PURPOSE
    Report an application configuration file readable over HTTP.

DETECTION LOGIC
    A collector-confirmed artifact exists for `/config.php.bak` or `/web.config`.

    "CONFIRMED" IS THE WHOLE RULE. A 200 response means nothing on its own,
    because a great many sites answer any unknown path with a styled page and
    status 200. The collector applied three gates before setting `confirmed`:

      1. a success status
      2. the response is not the site's own error page, compared against the
         soft-404 baseline
      3. the CONTENT matches the file's signature — PHP source markers for a
         `.bak`, an INI or YAML structure for `web.config`

    Without gate 2 this rule would report a Critical-adjacent finding on every
    soft-404 site. Without gate 3 it would report one on every site that serves a
    plaintext 404.

    WHY A `.bak` SUFFIX IS THE DANGEROUS PART. A server hands `.php` to the PHP
    interpreter and the source is never seen. `config.php.bak` is not `.php`, so
    the server treats it as a static file and serves the source — including the
    database credentials the file exists to hold.

EVIDENCE
    The path, the status and content type, a REDACTED excerpt, and the absolute
    URL a customer can reproduce with one `curl`.

SEVERITY
    High, per SCANNER_CATALOG.md §7. CVSS 7.5
    (AV:N/AC:L/PR:N/UI:N/S:N/C:H/I:N/A:N) — an unauthenticated remote read of
    application configuration.

    NOT Critical, unlike FIL-006's `.env`. A `web.config` frequently holds
    connection strings and frequently holds nothing but routing rules, so the
    finding is High and the evidence lets the customer see which they have.
    FIL-006 is Critical because a `.env` file has no benign form.

KNOWLEDGE BASE
    KB-INF-005.

FALSE POSITIVE PREVENTION
    * `is_readable` requires a confirmed content signature, not a status — see
      DETECTION LOGIC.
    * When neither path was probed — an unreachable target, an exhausted request
      budget — the rule SKIPS rather than passing. `FileExposureRule.applies_to`
      enforces that, and it is the control that stops an unspent budget reading as
      a clean result.
    * The excerpt is redacted before it reaches evidence, so a connection string
      in a `web.config` does not end up in the customer's PDF.

PERFORMANCE
    No request of its own. Two dictionary lookups against artifacts the collector
    fetched once and every file rule shares.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule
from app.scanners.rules.disclosure.known import CONFIG_PATHS

_EXPECTED = "404 or 403 — configuration must never be served"


@register_rule
class SensitiveFileExposure(DisclosureRule):
    rule_id = "INF-005"
    slug = "sensitive_file_exposure"
    rule_name = "Sensitive File Exposure"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-INF-005"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200", "CWE-538")
    cvss = 7.5
    priority = 100

    #: Declared so `applies_to` can skip when neither was probed.
    paths = CONFIG_PATHS

    def applies_to(self, context: RuleContext) -> bool:
        return self.artifacts_for(context, self.paths) is not None

    async def detect(self, context: RuleContext) -> RuleResult | None:
        artifacts = self.artifacts_for(context, self.paths)
        if artifacts is None:  # pragma: no cover - applies_to already skipped
            return None

        readable = artifacts.readable(*self.paths)
        if not readable:
            return None

        return self.fail(
            [self.file_evidence(artifact, expected=_EXPECTED) for artifact in readable],
            detail_code="configuration_file_readable",
        )
