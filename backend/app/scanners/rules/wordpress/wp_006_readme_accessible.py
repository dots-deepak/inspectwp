"""WP-006 — `readme.html` is still served.

WHAT IT CHECKS
    Whether `/readme.html` returns the WordPress readme.

WHY IT MATTERS
    The file names the WordPress version, in plain text, to anyone. That is the
    same disclosure WP-002 reports, and this rule exists separately because the
    REMEDIATION is different: WP-002 is fixed by removing the generator tag, this
    one by deleting a file. A single finding covering both would be resolved by
    doing half the work.

    It is Low because the file discloses a version and nothing else — no
    configuration, no credential, no content.

DETECTION
    A GET to a fixed path on a site already identified as WordPress, confirmed on
    the file's own content rather than on a 200.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.7
    (AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N).

FALSE POSITIVE PREVENTION
    * CONFIRMED ON CONTENT. A WordPress theme renders its 404 template with a 200,
      so every site would report this if the status were the test.
    * NOT PROBED IS A SKIP, never an absence.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.wordpress.base import (
    OWASP_MISCONFIGURATION,
    WordPressRule,
)


@register_rule
class ReadmeFileAccessible(WordPressRule):
    rule_id = "WP-006"
    slug = "readme_file_accessible"
    rule_name = "Readme File Accessible"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-WP-006"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    probe_path = "/readme.html"
    priority = 40

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        artifact = self.artifact(context)
        if artifact is None or artifact.skip_reason:
            return self.skip("readme.html was not probed")
        if not artifact.confirmed:
            return None

        return self.fail(
            self.file_evidence(artifact, expected="404 or removed"),
            detail_code="readme_accessible",
        )
