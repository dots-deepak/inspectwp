"""INF-007 — X-AspNetMvc-Version Exposed.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented INF range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report the ASP.NET MVC framework version, which identifies the application
    framework rather than the runtime beneath it.

DETECTION LOGIC
    `X-AspNetMvc-Version` is present with a version value.

    DISTINCT FROM INF-006, AND THE DISTINCTION IS THE POINT. `X-AspNet-Version`
    names the runtime build, which tracks the operating system's update channel.
    `X-AspNetMvc-Version` names the MVC framework the application was built
    against, which tracks the application's own dependency updates — and those are
    updated far less often.

    An MVC 3 or 4 disclosure therefore indicates an application that has not been
    rebuilt in a decade, and those versions have known advisories. That is a
    different signal from a runtime build number, which is why folding the two
    into one rule would lose information.

EVIDENCE
    The header as sent, the framework version, `omitted` as the expectation, and
    the final URL.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — reconnaissance value.
    The disclosure is Low; whether the disclosed version is vulnerable is a
    question for a vulnerability database, which ADR-006 keeps out of a passive
    scanner's remit.

KNOWLEDGE BASE
    KB-INF-007.

FALSE POSITIVE PREVENTION
    * A non-numeric value passes, as in INF-006.
    * The rule does not judge whether the disclosed version is outdated. Doing so
      would require a vulnerability feed, and asserting "MVC 4 is vulnerable"
      without one would be inference rather than observation — which §16 forbids.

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

_HEADER = "x-aspnetmvc-version"
_EXPECTED = "omitted — set MvcHandler.DisableMvcResponseHeader to true"


@register_rule
class AspNetMvcVersionExposed(DisclosureRule):
    rule_id = "INF-007"
    slug = "aspnetmvc_version_exposed"
    rule_name = "ASP.NET MVC Version Exposed"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-INF-007"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    priority = 50

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = context.header(_HEADER)
        if not value or not value.strip():
            return None

        _, framework_version = extract_version(value)
        if framework_version is None:
            return None

        return self.fail(
            self.header_evidence(context, _HEADER, expected=_EXPECTED),
            detail_code="framework_version_disclosed",
        )
