"""WP-007 — `license.txt` is still served.

WHAT IT CHECKS
    Whether `/license.txt` returns the GPL text WordPress ships.

WHY IT MATTERS
    On its own, almost nothing: the licence is public and identical on every
    install. What it indicates is that core files were deployed and never tidied,
    which is the same housekeeping that leaves `readme.html` and
    `wp-admin/install.php` in place — and those do matter.

    It is Low for that reason, and it is worth reporting because it is the
    cheapest possible signal of a default, unhardened install.

DETECTION
    A GET to a fixed path on a site already identified as WordPress, confirmed on
    content.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.1
    (AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N) — barely above informational, and
    deliberately so.

FALSE POSITIVE PREVENTION
    * CONFIRMED ON THE GPL TEXT AND THE WORD "WordPress" TOGETHER. Plenty of sites
      serve a licence file; this rule reports the one WordPress shipped.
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
class LicenseFileAccessible(WordPressRule):
    rule_id = "WP-007"
    slug = "license_file_accessible"
    rule_name = "License File Accessible"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-WP-007"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.1
    probe_path = "/license.txt"
    priority = 41

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        artifact = self.artifact(context)
        if artifact is None or artifact.skip_reason:
            return self.skip("license.txt was not probed")
        if not artifact.confirmed:
            return None

        return self.fail(
            self.file_evidence(artifact, expected="404 or removed"),
            detail_code="license_accessible",
        )
