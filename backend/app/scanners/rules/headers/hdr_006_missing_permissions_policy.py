"""HDR-006 — Missing Permissions-Policy.

PURPOSE
    Report a site that does not restrict which powerful browser features it and
    its embedded frames may use.

DETECTION LOGIC
    `Permissions-Policy` is absent, and the deprecated `Feature-Policy` is also
    absent.

    `Feature-Policy` IS ACCEPTED AS A PASS, which needs justifying because the
    header is obsolete. A site sending it has made the deliberate decision this
    rule exists to encourage, and the header is still honoured by browsers that
    have not removed support. Reporting it as missing would tell a customer who
    configured feature restrictions that they configured nothing — and the correct
    advice for them is "migrate the header", which is a different finding from
    "add one". HDR-016 reports deprecated headers, which is where that belongs.

EVIDENCE
    Absent header, a restrictive policy for the sensitive features as the
    expectation, and the final URL.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.1
    (AV:N/AC:H/PR:N/UI:R/S:N/C:L/I:N/A:N) — this is defence in depth. Its absence
    does not grant access to a camera; it removes a barrier that would have
    constrained an already-compromised page or a third-party embed.

FALSE POSITIVE PREVENTION
    * `Feature-Policy` counts — see above.
    * A present-but-permissive policy is HDR-012's finding, so a header of
      `camera=*` produces one accurate finding rather than two.
    * The rule does not require any particular feature to be listed. The header
      only constrains what it names, and demanding a specific feature list would
      be InspectWP imposing a policy rather than reporting a configuration.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule

_EXPECTED = "camera=(), microphone=(), geolocation=()"


@register_rule
class MissingPermissionsPolicy(HeaderRule):
    rule_id = "HDR-006"
    slug = "missing_permissions_policy"
    rule_name = "Missing Permissions-Policy"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-006"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    cvss = 3.1

    header_name = c.PERMISSIONS_POLICY
    priority = 60

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if context.header(self.header_name):
            return None

        # The obsolete predecessor still expresses the same intent and is still
        # honoured by some browsers. See DETECTION LOGIC.
        if context.header(c.FEATURE_POLICY):
            return None

        return self.fail(
            self.header_evidence(context, expected=_EXPECTED),
            detail_code="header_absent",
        )
