"""WP-002 — the WordPress version is published to anyone.

WHAT IT CHECKS
    A version number in the `generator` meta tag, in a `?ver=` on a core asset, or
    in `readme.html`.

WHY IT MATTERS
    The version turns "is this site vulnerable" from research into a lookup. An
    attacker with a version number consults a public advisory list and knows
    exactly which exploits to try; without one they must probe, which is slower,
    noisier and often gives up.

    It is not itself a vulnerability, which is why this is Medium rather than
    High. It is a force multiplier for every other one.

DETECTION
    Passive. The generator tag and asset query strings come from the homepage;
    `readme.html` is a probed path, and probed only because the site was already
    identified as WordPress.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N) — confidentiality only, and low.

FALSE POSITIVE PREVENTION
    * A `?ver=` ON A PLUGIN ASSET IS IGNORED. Plugins version their own files, so
      reading one as the core version produces a plausible and wrong number. The
      fingerprint anchors the pattern to `/wp-includes/`.
    * THE VERSION IS READ, NEVER INFERRED. If no source publishes it, the rule
      reports the `readme.html` exposure alone rather than deducing a version
      from which files exist.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.wordpress.base import (
    OWASP_MISCONFIGURATION,
    WordPressRule,
)


@register_rule
class WordPressVersionExposed(WordPressRule):
    rule_id = "WP-002"
    slug = "wordpress_version_exposed"
    rule_name = "WordPress Version Exposed"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-WP-002"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 5.3
    priority = 20

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        found = self.wordpress(context)
        evidence = []

        if found.version:
            evidence.append(
                Evidence(
                    subject="WordPress version",
                    observed=found.version,
                    expected="no version published",
                    location=context.target_url,
                    raw=f"source: {found.version_source}",
                    method="response_body",
                )
            )

        readme = self.artifact(context, "/readme.html")
        if readme is not None and readme.confirmed:
            evidence.append(self.file_evidence(readme, expected="404 or removed"))

        if not evidence:
            return None
        return self.fail(evidence, detail_code="version_disclosed")
