"""INF-006 — X-AspNet-Version Exposed.

NEW RULE. Not in SCANNER_CATALOG.md §7; numbered above the documented INF range
so INF-001 to INF-005 keep their documented meanings. Recorded in ROADMAP.md as a
catalog amendment.

PURPOSE
    Report the exact .NET Framework build, which identifies the patch level of the
    runtime rather than of the application.

DETECTION LOGIC
    `X-AspNet-Version` is present with a version value.

    The value is a BARE version — `4.0.30319` — with no product token, because the
    header name is the product. `patterns.extract_version` handles that shape and
    returns `(None, version)`.

    WHY THIS IS WORTH ITS OWN RULE RATHER THAN FOLDING INTO INF-011. The value
    identifies the .NET Framework revision precisely enough to determine which
    monthly security rollups have been applied. `4.0.30319` is not a product
    marketing version; it is a build number, and build numbers map to patch dates.

EVIDENCE
    The header as sent, the build number, `omitted` as the expectation, and the
    final URL.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — reconnaissance value,
    matching INF-001 and INF-003. It is not Medium: unlike PHP, a disclosed .NET
    Framework build does not usually indicate an unsupported runtime, because the
    framework ships with the operating system's update channel.

KNOWLEDGE BASE
    KB-INF-006.

FALSE POSITIVE PREVENTION
    * An empty or non-numeric value passes. Some proxies rewrite the header to a
      placeholder, and reporting a placeholder as a build number would be wrong.
    * The rule reads only this header. It does not infer a .NET version from
      `Server: Microsoft-IIS/10.0`, which names the web server, not the runtime.

PERFORMANCE
    One header lookup and one regex. No request.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule
from app.scanners.rules.disclosure.patterns import extract_version

_HEADER = "x-aspnet-version"
_EXPECTED = "omitted — set enableVersionHeader to false in web.config"


@register_rule
class AspNetVersionExposed(DisclosureRule):
    rule_id = "INF-006"
    slug = "aspnet_version_exposed"
    rule_name = "ASP.NET Version Exposed"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-INF-006"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    priority = 40

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = context.header(_HEADER)
        if not value or not value.strip():
            return None

        _, build = extract_version(value)
        if build is None:
            # Present but not a version — a rewritten or placeholder value
            # discloses nothing. See FALSE POSITIVE PREVENTION.
            return None

        return self.fail(
            self.header_evidence(context, _HEADER, expected=_EXPECTED),
            detail_code="runtime_build_disclosed",
        )
