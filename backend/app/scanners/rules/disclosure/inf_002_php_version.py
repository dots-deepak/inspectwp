"""INF-002 — PHP Version Disclosure.

PURPOSE
    Report the exact PHP version, which is the single most useful version an
    attacker can learn about a WordPress site.

DETECTION LOGIC
    A PHP version appears in any of three places, checked in order of reliability:

      1. `X-Powered-By: PHP/8.2.10` — the usual source.
      2. `Server: ... PHP/8.2.10` — some Apache builds append it.
      3. A `PHPSESSID` cookie confirms PHP is in use but carries no version, so
         it is NOT reported by this rule. That absence is deliberate — see below.

    WHY PHP RANKS ABOVE THE WEB SERVER. A WordPress site's attack surface is
    dominated by PHP: the interpreter version determines which core and plugin
    exploits apply, and unsupported branches stop receiving security patches
    entirely. Knowing a site runs 7.4 — end of life since November 2022 — is more
    actionable to an attacker than knowing the nginx build.

    A VERSION PAST END OF LIFE IS REPORTED AT MEDIUM RATHER THAN LOW. The
    disclosure is the same; the consequence is not. An EOL interpreter receives no
    security patches, so the disclosure points at a version that is known to be
    unpatchable rather than merely identifiable.

EVIDENCE
    The disclosing header as sent, the extracted version, `omitted` as the
    expectation, and the final URL. When the branch is end of life, a second
    evidence item states which branch and that it is unsupported.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. Above INF-001's Low because the PHP version
    is materially more actionable. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:N/C:L/I:N/A:N).

KNOWLEDGE BASE
    KB-INF-002.

FALSE POSITIVE PREVENTION
    * A `PHPSESSID` cookie is NOT treated as a version disclosure. It proves PHP
      is present and says nothing about which version, and inferring one would
      breach §16's rule that High confidence requires direct observation.
    * `X-Powered-By: PHP` with no version passes here; INF-003 reports the header
      itself. Two rules, one finding each, no overlap.
    * The end-of-life list is a data constant with a review date recorded beside
      it. A hardcoded list that silently goes stale would start reporting
      supported versions as EOL, which is a false positive that grows over time.

PERFORMANCE
    Two header lookups and one regex. No request.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import (
    OWASP_MISCONFIGURATION,
    OWASP_VULNERABLE_COMPONENTS,
    DisclosureRule,
)
from app.scanners.rules.disclosure.patterns import extract_version

_X_POWERED_BY = "x-powered-by"
_SERVER = "server"
_EXPECTED = "omitted — expose_php = Off, and no PHP version in Server"

#: PHP minor branches past end of life.
#:
#: REVIEWED 3 AUGUST 2026, against php.net's supported-versions page. 8.1 left
#: security support in December 2025.
#:
#: A LIST WITH A REVIEW DATE, not an open-ended rule. Computing "EOL" from the
#: version number alone is not possible — PHP's schedule is published, not
#: derived — and a list nobody dates becomes a list that reports supported
#: versions as unsupported.
_END_OF_LIFE_BRANCHES: frozenset[str] = frozenset(
    {
        "5.0",
        "5.1",
        "5.2",
        "5.3",
        "5.4",
        "5.5",
        "5.6",
        "7.0",
        "7.1",
        "7.2",
        "7.3",
        "7.4",
        "8.0",
        "8.1",
    }
)


@register_rule
class PHPVersionDisclosure(DisclosureRule):
    rule_id = "INF-002"
    slug = "php_version_disclosure"
    rule_name = "PHP Version Disclosure"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-INF-002"
    owasp = (OWASP_MISCONFIGURATION, OWASP_VULNERABLE_COMPONENTS)
    cwe = ("CWE-200",)
    cvss = 5.3
    priority = 20

    async def detect(self, context: RuleContext) -> RuleResult | None:
        for header in (_X_POWERED_BY, _SERVER):
            value = context.header(header)
            product, php_version = extract_version(value)
            if php_version is None or not value:
                continue
            if "php" not in value.lower():
                continue
            # `Server: Apache/2.4.41 (Unix) PHP/8.2.10` — the first match is
            # Apache, so the PHP version has to be pulled out specifically.
            if product and product.lower() != "php":
                php_version = self._php_version_in(value)
                if php_version is None:
                    continue

            return self._report(context, header, php_version)

        return None

    @staticmethod
    def _php_version_in(value: str) -> str | None:
        """The version that follows the `PHP` token specifically."""
        lowered = value.lower()
        index = lowered.find("php")
        if index < 0:
            return None
        _, php_version = extract_version(value[index:])
        return php_version

    def _report(self, context: RuleContext, header: str, php_version: str) -> RuleResult:
        branch = ".".join(php_version.split(".")[:2])
        evidence = [
            self.header_evidence(context, header, expected=_EXPECTED),
            Evidence(
                subject="PHP version",
                observed=php_version,
                expected="not disclosed",
                location=self.location(context),
                method="response_header",
            ),
        ]

        if branch in _END_OF_LIFE_BRANCHES:
            evidence.append(
                Evidence(
                    subject=f"PHP {branch} support status",
                    observed="end of life — no longer receives security patches",
                    expected="a branch still in active or security support",
                    location=self.location(context),
                    method="response_header",
                )
            )
            return self.fail(evidence, detail_code="end_of_life_version_disclosed")

        return self.fail(evidence, detail_code="version_disclosed")
