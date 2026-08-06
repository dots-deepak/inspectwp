"""WP-003 — `xmlrpc.php` is reachable.

WHAT IT CHECKS
    Whether `/xmlrpc.php` responds with the endpoint's own refusal string.

WHY IT MATTERS
    XML-RPC is not a flaw, but it removes the rate limiting from two attacks.
    `system.multicall` lets one HTTP request carry hundreds of password attempts,
    so a login-throttling plugin that counts requests counts one. `pingback.ping`
    turns the site into a reflector for requests at a third party, which makes it
    a participant in someone else's attack.

    Most sites do not need it. It exists for the classic mobile app and for
    trackbacks, both largely superseded by the REST API.

DETECTION
    A GET to a fixed, well-known path already identified as WordPress. The
    endpoint answers a GET with a one-line refusal, and that exact string is the
    confirmation — it proves the endpoint executes, which a 200 alone does not.

    NO XML-RPC CALL IS MADE. Sending `system.multicall` to see whether it works
    would be exercising the attack, which ADR-006 excludes.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:L) — availability, via amplification.

FALSE POSITIVE PREVENTION
    * CONFIRMED ON THE REFUSAL STRING, NOT THE STATUS. WordPress themes render
      their 404 template with a 200, so a status check alone reports every site.
    * NOT PROBED IS A SKIP. If the budget ran out the rule says nothing rather
      than reporting the endpoint as absent.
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
class XmlRpcEnabled(WordPressRule):
    rule_id = "WP-003"
    slug = "xmlrpc_enabled"
    rule_name = "XML-RPC Enabled"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-WP-003"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    cvss = 5.3
    probe_path = "/xmlrpc.php"
    priority = 30

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        artifact = self.artifact(context)
        if artifact is None or artifact.skip_reason:
            return self.skip("xmlrpc.php was not probed")
        if not artifact.confirmed:
            return None

        return self.fail(
            self.file_evidence(artifact, expected="disabled, or restricted to known callers"),
            detail_code="xmlrpc_reachable",
        )
