"""WP-010 — the installer is still reachable.

WHAT IT CHECKS
    Whether `/wp-admin/install.php` responds as a WordPress installer page.

WHY IT MATTERS
    Two outcomes, both bad, and which one applies depends on the site's state.

    On a finished install the page says so and names the version — a disclosure
    equivalent to `readme.html`.

    On an UNFINISHED one — a fresh deployment, a restored backup whose database
    did not come with it, a staging copy — the page offers to configure the site.
    Whoever reaches it first chooses the administrator password. That is a
    complete takeover requiring no vulnerability and no skill, and it is why this
    is High rather than Low.

DETECTION
    A GET to a fixed, documented path on a site already identified as WordPress.
    The response is READ; no form is submitted and no installation step is
    triggered. Submitting one would be exploitation, which ADR-006 excludes — and
    on an unfinished site it would take the site over.

SEVERITY
    High, per SCANNER_CATALOG.md §7. CVSS 7.5
    (AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N) for the disclosure case. The takeover
    case is worse, and deliberately not scored higher: the scanner cannot tell the
    two apart without submitting the form, which it will not do.

FALSE POSITIVE PREVENTION
    * CONFIRMED ON THE PAGE'S OWN TEXT, matching both the finished and unfinished
      wording. A status check alone would report every soft-404.
    * THE FORM IS NEVER SUBMITTED, so the rule cannot distinguish the two states
      and does not claim to. The finding says the installer is reachable, and the
      guidance explains why that matters in either case.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.wordpress.base import (
    OWASP_ACCESS_CONTROL,
    WordPressRule,
)


@register_rule
class InstallationFilesExposed(WordPressRule):
    rule_id = "WP-010"
    slug = "installation_files_exposed"
    rule_name = "Installation Files Exposed"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-WP-010"
    owasp = (OWASP_ACCESS_CONTROL,)
    cwe = ("CWE-200",)
    cvss = 7.5
    probe_path = "/wp-admin/install.php"
    priority = 11

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        artifact = self.artifact(context)
        if artifact is None or artifact.skip_reason:
            return self.skip("install.php was not probed")
        if not artifact.confirmed:
            return None

        return self.fail(
            self.file_evidence(
                artifact,
                expected="404, or the installer blocked at the server",
                observed=f"HTTP {artifact.status_code}, installer page served",
            ),
            detail_code="installer_reachable",
        )
