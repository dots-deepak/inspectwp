"""HDR-015 — Missing Cross-Origin-Resource-Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Note that the page does not declare who may embed it as a subresource,
    leaving it available for cross-origin inclusion and the side-channel reads
    that enables.

DETECTION LOGIC
    `Cross-Origin-Resource-Policy` is absent.

    THIS IS INFORMATIONAL, AND THE HONEST REASON IS THAT ITS ABSENCE ON AN HTML
    DOCUMENT IS NORMAL. CORP protects SUBRESOURCES — images, scripts, fonts —
    from being read cross-origin. A top-level HTML document is not usually
    embedded as a subresource, and the header does not stop framing; that is
    `frame-ancestors` and X-Frame-Options, covered by HDR-003 and HDR-010.

    So the finding is worth recording and is not worth alarming anyone about. It
    matters most for a site pursuing cross-origin isolation, where every resource
    needs CORP to remain loadable — and for that case the observation on the
    document is a useful signal about the site's posture.

    Reporting this at Low or Medium would put a header almost no site sets beside
    genuine misconfigurations, and the customer would learn that the Low tier is
    noise. Info is where an observation with no exploit belongs.

EVIDENCE
    Absent header, `same-origin` as the expectation, and the final URL.

SEVERITY
    Info, with no CVSS. There is no vulnerability to score, and publishing a
    number would give an informational note the appearance of a measured risk.

FALSE POSITIVE PREVENTION
    * `same-origin` and `same-site` both pass.
    * `cross-origin` is an explicit, valid, and frequently correct choice — a CDN
      or a public asset host needs it — so it is recorded with its own
      `detail_code` and NOT reported as a weakness.
    * Non-HTML responses are skipped, because judging a JSON API's CORP from a
      homepage scan would attribute a header to the wrong resource.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import HeaderRule
from app.scanners.rules.headers.parsers import normalize_token

_CROSS_ORIGIN = "cross-origin"


@register_rule
class MissingCORP(HeaderRule):
    rule_id = "HDR-015"
    slug = "missing_cross_origin_resource_policy"
    rule_name = "Missing Cross-Origin-Resource-Policy"
    version = "1.0.0"
    severity = Severity.INFO
    knowledge_base_id = "KB-HDR-015"
    #: No OWASP mapping — see HDR-014 for why `validate()` permits this on INFO.
    cwe = ("CWE-200",)
    cvss = None

    header_name = c.CORP
    requires_html = True
    priority = 92

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = normalize_token(context.header(self.header_name))

        if value in c.CORP_STRONG_VALUES:
            return None

        # An explicit `cross-origin` is a deliberate and often correct choice.
        # Not a weakness — see FALSE POSITIVE PREVENTION.
        if value == _CROSS_ORIGIN:
            return None

        return self.fail(
            self.header_evidence(context, expected="same-origin or same-site"),
            detail_code="header_absent",
        )
