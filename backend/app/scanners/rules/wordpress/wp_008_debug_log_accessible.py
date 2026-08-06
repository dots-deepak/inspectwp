"""WP-008 — `wp-content/debug.log` is readable over HTTP.

WHAT IT CHECKS
    Whether `/wp-content/debug.log` returns a PHP error log.

WHY IT MATTERS
    This is the one in the pack that leaks live operational data. `WP_DEBUG_LOG`
    writes every notice, warning and fatal error to a file inside the web root,
    and PHP error output routinely carries absolute filesystem paths, SQL
    fragments, POST data, API keys passed as arguments, and the stack of whatever
    was executing.

    A developer turns debugging on to diagnose a problem, fixes the problem, and
    leaves the setting. The log then grows for months in a directory the web
    server happily serves.

DETECTION
    A GET to a fixed path on a site already identified as WordPress, confirmed on
    PHP's own log format.

SEVERITY
    High, per SCANNER_CATALOG.md §7. CVSS 7.5
    (AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N) — unauthenticated, remote, and the
    confidentiality impact is bounded only by what the site logged.

FALSE POSITIVE PREVENTION
    * CONFIRMED ON PHP'S LOG FORMAT, not on the path. A soft-404 returning the
      theme is not a log.
    * THE CONTENTS ARE NEVER QUOTED. The finding says the file is readable and
      where; putting a line of it into evidence would copy whatever the log
      leaked into the report as well.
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
class DebugLogAccessible(WordPressRule):
    rule_id = "WP-008"
    slug = "debug_log_accessible"
    rule_name = "Debug Log Accessible"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-WP-008"
    owasp = (OWASP_ACCESS_CONTROL,)
    cwe = ("CWE-532",)
    cvss = 7.5
    probe_path = "/wp-content/debug.log"
    priority = 12

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        artifact = self.artifact(context)
        if artifact is None or artifact.skip_reason:
            return self.skip("debug.log was not probed")
        if not artifact.confirmed:
            return None

        # THE SIZE, NOT THE CONTENT. How much was leaked is useful; what was
        # leaked belongs in the customer's own copy of the file, not in a finding
        # that will be emailed around.
        size = artifact.content_length if hasattr(artifact, "content_length") else None
        observed = f"HTTP {artifact.status_code}, PHP error log"
        if size:
            observed += f", {size} bytes"

        return self.fail(
            self.file_evidence(
                artifact,
                expected="404, and WP_DEBUG_LOG written outside the web root",
                observed=observed,
            ),
            detail_code="debug_log_readable",
        )
