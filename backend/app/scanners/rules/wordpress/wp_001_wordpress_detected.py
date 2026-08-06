"""WP-001 — the site runs WordPress.

WHAT IT CHECKS
    Markup and headers on the homepage for at least two independent WordPress
    signals.

WHY IT MATTERS AS AN *INFO* FINDING
    Running WordPress is not a vulnerability, which is why this is Info and
    carries no CVSS. It is recorded because it is the fact that makes every other
    rule in this pack applicable — and because a report that lists WordPress
    findings without ever stating that the site IS WordPress reads as an
    assumption rather than an observation.

    It also matters for what happens next: a customer disputing a WordPress
    finding needs to see what the scanner used to conclude WordPress, and the
    evidence here is that list.

DETECTION
    Passive. Asset paths, the REST API link, the generator meta tag, and headers —
    all from a response already fetched. No probe, no version request.

SEVERITY
    Info, per SCANNER_CATALOG.md §7. No CVSS: a CVSS score on an informational
    finding is a contradiction a report will display without resolving.

FALSE POSITIVE PREVENTION
    * TWO INDEPENDENT SIGNALS ARE REQUIRED. A single `wp-content` URL appears on
      any site that links to a WordPress blog, and a leftover generator tag
      survives a migration away from WordPress. Two coincidences are needed.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.wordpress.base import (
    WordPressRule,
)


@register_rule
class WordPressDetected(WordPressRule):
    rule_id = "WP-001"
    slug = "wordpress_detected"
    rule_name = "WordPress Detected"
    version = "1.0.0"
    severity = Severity.INFO
    knowledge_base_id = "KB-WP-001"
    owasp = ()
    cwe = ("CWE-200",)
    cvss = None
    evidence_type = "html_content"
    priority = 10

    async def detect(self, context: RuleContext) -> RuleResult | None:
        found = self.wordpress(context)
        if not found.detected:
            return None

        evidence = [
            Evidence(
                subject="WordPress",
                observed=", ".join(found.signals),
                expected=None,
                location=context.target_url,
                method="response_body",
            )
        ]
        if found.version:
            evidence.append(
                Evidence(
                    subject="WordPress version",
                    observed=found.version,
                    expected=None,
                    location=context.target_url,
                    method="response_body",
                )
            )
        return self.fail(evidence, detail_code="wordpress_detected")
