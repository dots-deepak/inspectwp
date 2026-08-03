"""HDR-016 — Deprecated Security Headers.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report headers that no longer do what their presence implies, so a site does
    not go on believing it has a protection that was removed from browsers.

DETECTION LOGIC
    Any of `X-XSS-Protection`, `Public-Key-Pins`,
    `Public-Key-Pins-Report-Only` or `Expect-CT` is present. One finding lists all
    of them, with the reason each is inert.

    THE FINDING IS ABOUT A FALSE SENSE OF SECURITY, NOT ABOUT RISK. None of these
    headers makes a site less safe by being present — browsers ignore them. What
    they do is occupy the place in a configuration where a working protection
    should be. An operator who sees `X-XSS-Protection: 1; mode=block` in their
    config concludes XSS is handled and does not add a Content-Security-Policy.

    That is why the evidence for each header names its REPLACEMENT rather than
    just saying "remove this". Removing the header changes nothing; adding what
    replaced it is the actual work.

    ONE FINDING, NOT FOUR. These co-occur — they arrive together from the same
    copied hardening snippet — and four separate Low findings for one stale
    snippet would pad the report without adding information.

EVIDENCE
    One item per deprecated header found: the header as sent, its value, and the
    replacement mechanism as the expectation. `constants.DEPRECATED_HEADERS`
    carries the per-header reasoning, so the explanation is in one place rather
    than duplicated between this rule and its Knowledge Base article.

SEVERITY
    Low. Nothing is exposed. It is reported because the misconception it sustains
    leads directly to a real gap, and because it is trivially fixable.

    CVSS 0.0 is not published; the score is omitted, because a header that has no
    effect has no attack vector to score. HDR-014 and HDR-015 omit it for the same
    reason.

FALSE POSITIVE PREVENTION
    * `X-XSS-Protection: 0` is NOT reported. Setting it to zero is the documented
      way to disable the legacy auditor on browsers that still have one, and it is
      what several hardening guides now recommend. Reporting a correct explicit
      opt-out would be reporting the fix as the problem.
    * `Feature-Policy` is reported here rather than by HDR-006, so a site with a
      working feature policy in the obsolete header gets one accurate "migrate
      this" finding instead of a wrong "you have no policy" finding.
    * The rule reports only headers actually observed. It never infers.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import normalize_token

#: The explicit opt-out. See FALSE POSITIVE PREVENTION.
_XSS_PROTECTION_DISABLED = "0"

#: `Feature-Policy` is deprecated but functional, so its replacement advice
#: differs from the inert headers — hence its own entry rather than a shared one.
_FEATURE_POLICY_REASON = (
    "Feature-Policy was renamed to Permissions-Policy and its syntax changed. It "
    "is still honoured by some browsers, so the feature restrictions may be "
    "working — but new browsers read Permissions-Policy only."
)


@register_rule
class DeprecatedSecurityHeaders(HeaderRule):
    rule_id = "HDR-016"
    slug = "deprecated_security_headers"
    rule_name = "Deprecated Security Headers"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-016"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1104",)
    #: Omitted deliberately — an inert header has no attack vector. See SEVERITY.
    cvss = None

    #: Several headers, so no single `header_name`; each is passed explicitly.
    header_name = ""
    priority = 95

    async def detect(self, context: RuleContext) -> RuleResult | None:
        location = self._location(context)
        found: list[Evidence] = []

        for header, reason in c.DEPRECATED_HEADERS.items():
            value = context.header(header)
            if value is None:
                continue

            # An explicit `0` disables the legacy auditor and is the recommended
            # setting. Reporting it would report the fix. See above.
            if header == c.X_XSS_PROTECTION and normalize_token(value) == _XSS_PROTECTION_DISABLED:
                continue

            found.append(
                self.header_evidence(
                    context,
                    header=header,
                    observed=value,
                    expected=reason,
                )
            )

        feature_policy = context.header(c.FEATURE_POLICY)
        if feature_policy is not None:
            found.append(
                self.header_evidence(
                    context,
                    header=c.FEATURE_POLICY,
                    observed=feature_policy,
                    expected=_FEATURE_POLICY_REASON,
                )
            )

        if not found:
            return None

        found.append(
            Evidence(
                subject="Deprecated headers present",
                observed=str(len(found)),
                expected="0",
                location=location,
                method="response_header",
            )
        )

        return self.fail(found, detail_code="deprecated_headers_present")
