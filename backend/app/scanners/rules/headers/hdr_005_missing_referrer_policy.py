"""HDR-005 — Missing Referrer-Policy.

PURPOSE
    Report a site that does not control what URL information it discloses to
    third parties in outbound requests.

DETECTION LOGIC
    `Referrer-Policy` is absent, and no `<meta name="referrer">` is present in
    the HTML.

    THE BROWSER DEFAULT MATTERS HERE, and it is why this is Low rather than
    Medium. Every current browser defaults to `strict-origin-when-cross-origin`,
    which already withholds the path and query from cross-origin requests. A site
    with no header is therefore not leaking full URLs in a modern browser.

    The finding is still worth making: the default is recent, it is not
    guaranteed, and a site that states its policy explicitly does not depend on
    the browser's choice. But a rule that treated this as a serious leak would be
    overstating what it knows, which
    docs/00_OVERVIEW/00_PROJECT_VISION.md §4 treats as a first-order failure.

EVIDENCE
    Absent header, `strict-origin-when-cross-origin` as the expectation, and the
    final URL.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.1
    (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — information disclosure only, and only
    of URLs the user already visited, on browsers that predate the safe default.

FALSE POSITIVE PREVENTION
    * `<meta name="referrer" content="...">` is a valid delivery mechanism and is
      checked before reporting. Several WordPress privacy plugins use it.
    * A present-but-permissive policy is HDR-011's finding. This rule reports only
      absence, so `unsafe-url` produces one accurate finding rather than two.
"""

from __future__ import annotations

import re

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule

_META_REFERRER = re.compile(r"<meta[^>]+name\s*=\s*[\"']referrer[\"'][^>]*>", re.IGNORECASE)

_EXPECTED = "strict-origin-when-cross-origin"


@register_rule
class MissingReferrerPolicy(HeaderRule):
    rule_id = "HDR-005"
    slug = "missing_referrer_policy"
    rule_name = "Missing Referrer-Policy"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-005"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.1

    header_name = c.REFERRER_POLICY
    priority = 50

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if context.header(self.header_name):
            return None

        # A meta-delivered policy is a real policy. See FALSE POSITIVE PREVENTION.
        if context.html and _META_REFERRER.search(context.html):
            return None

        return self.fail(
            self.header_evidence(context, expected=_EXPECTED),
            detail_code="header_absent",
        )
