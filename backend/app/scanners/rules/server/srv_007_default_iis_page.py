"""SRV-007 — Default IIS Page Detected.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a host serving IIS's stock default document instead of a site.

DETECTION LOGIC
    The homepage body references `iisstart.png` or carries the stock IIS title.

    `iisstart.png` IS THE RELIABLE MARKER. IIS's default page is mostly an image
    with almost no text, so a text signature has little to work with — but the image
    filename is unique to that page and appears in its markup. That is why it is
    listed as standalone.

    The same reasoning as SRV-005 and SRV-006 applies: a default page means the site
    binding serving this hostname is not the site anybody configured, and on IIS it
    frequently means the request landed on the "Default Web Site" binding rather than
    on the intended one.

EVIDENCE
    The matched marker, the status, the URL, and the `Server` header when present.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — as SRV-005 and SRV-006.

KNOWLEDGE BASE
    KB-SRV-007.

FALSE POSITIVE PREVENTION
    * `iisstart.png` is specific to the default page. A page about IIS does not
      reference it.
    * `Server: Microsoft-IIS/10.0` is NOT used to confirm — it appears on every
      correctly configured IIS site, and INF-001 already reports the banner.
    * Only the homepage is examined.

PERFORMANCE
    No request. Substring matching over the first 8 KB of an already-fetched body.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule
from app.scanners.rules.server.signatures import IIS_DEFAULT, matches_default_page

_EXPECTED = "the site's own homepage, served by the intended site binding"


@register_rule
class DefaultIISPage(ServerRule):
    rule_id = "SRV-007"
    slug = "default_iis_page"
    rule_name = "Default IIS Page Detected"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-007"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1188", "CWE-200")
    cvss = 3.7
    priority = 42

    requires_html = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        marker = matches_default_page(IIS_DEFAULT, context.html)
        if marker is None:
            return None

        evidence: list[Evidence] = [
            self.response_evidence(
                subject=f"{IIS_DEFAULT.product} default page",
                observed=f"matched {marker!r}",
                expected=_EXPECTED,
                url=self.location(context),
                status=context.response.status_code if context.response else None,
            )
        ]

        if context.header("server"):
            evidence.append(
                self.header_evidence(
                    context,
                    "server",
                    expected="consistent with the site actually being served here",
                )
            )

        return self.fail(evidence, detail_code="default_document_served")
