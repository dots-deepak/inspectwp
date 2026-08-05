"""INF-001 — Server Banner Disclosure.

PURPOSE
    Report a `Server` header that names the web server, and especially its
    version.

DETECTION LOGIC
    `Server` is present and non-empty. Two outcomes, because they are different
    findings:

      * WITH A VERSION (`nginx/1.18.0`) — Low. An attacker can check the exact
        build against a CVE list without sending another request.
      * WITHOUT A VERSION (`nginx`, `cloudflare`) — Info. The product alone
        narrows the field and grants nothing specific.

    `patterns.extract_version` makes that distinction, requiring a digit group
    after a separator. `Microsoft-IIS` is a product; `Microsoft-IIS/10.0` is a
    version.

EVIDENCE
    The header as the server cased it, its value, `omitted or product name only`
    as the expectation, and the final URL.

SEVERITY
    Low, per SCANNER_CATALOG.md §7, downgraded to Info when no version is
    present. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) for the version case;
    none published for the product-only case, because there is no exploitable
    weakness in naming your web server.

KNOWLEDGE BASE
    KB-INF-001.

FALSE POSITIVE PREVENTION
    * A CDN banner is NOT reported as a version leak. `cloudflare`, `Fastly` and
      similar send no version, so they fall into the Info branch naturally rather
      than needing a suppression list — a list that would go stale.
    * An absent or empty header passes. Some servers omit it entirely, which is
      the recommended configuration.
    * The rule reports what the header says and never infers a version from
      anything else. §16 reserves High confidence for direct observation, and this
      is a direct read.

PERFORMANCE
    One dictionary lookup and one regex over a value under 100 bytes. No request.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule
from app.scanners.rules.disclosure.patterns import extract_version

_HEADER = "server"
_EXPECTED = "omitted entirely, or the product name without a version"


@register_rule
class ServerBannerDisclosure(DisclosureRule):
    rule_id = "INF-001"
    slug = "server_banner_disclosure"
    rule_name = "Server Banner Disclosure"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-INF-001"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    priority = 10
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.3 names this rule explicitly: "Aids reconnaissance; not directly
    #: exploitable."
    exploitability = Exploitability.THEORETICAL

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = context.header(_HEADER)
        if not value or not value.strip():
            return None

        product, product_version = extract_version(value)

        if product_version is None:
            # A product name with no version. Reported so a customer sees what
            # they publish, at a severity that reflects that it grants nothing.
            return self.fail(
                self.header_evidence(context, _HEADER, expected=_EXPECTED),
                detail_code="product_only",
                severity=Severity.INFO,
                cvss=None,
            )

        return self.fail(
            self.header_evidence(
                context,
                _HEADER,
                expected=_EXPECTED,
                observed=f"{product or 'unknown'}/{product_version}",
            ),
            detail_code="version_disclosed",
        )
