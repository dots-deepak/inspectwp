"""HDR-002 — Missing CSP Header.

PURPOSE
    Report a site with no Content-Security-Policy, the single most effective
    defence against cross-site scripting.

DETECTION LOGIC
    `Content-Security-Policy` is absent or has no parseable directive.

    A `Content-Security-Policy-Report-Only` header does NOT satisfy this rule,
    and that distinction is the whole point of the header. Report-only observes
    violations and blocks nothing; a site running it has instrumentation, not
    protection. But it is also evidence of deliberate work in progress, so the
    finding records it — a customer mid-rollout reads a different message from
    one who never started.

EVIDENCE
    Absent value, a minimal safe policy as the expectation, and — when present —
    the report-only policy quoted as a second evidence item, so the finding shows
    what the site already has.

SEVERITY
    High, per SCANNER_CATALOG.md §7.

    CVSS 6.1 (AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N) — the standard reflected-XSS
    vector score. CSP's absence does not create XSS; it removes the mitigation,
    so the score reflects the exposure it would have contained.

FALSE POSITIVE PREVENTION
    * A CSP delivered by `<meta http-equiv>` is a valid delivery mechanism, so
      the HTML is checked before reporting. Missing this is a real false positive
      — WordPress plugins commonly inject the policy that way, and reporting a
      protected site as unprotected is the failure mode that loses trust fastest.
    * Report-only is reported as a distinct `detail_code`, not silently treated
      as absent.
    * A policy consisting only of `report-uri` or `report-to` is instrumentation
      with no restriction, and counts as no policy — `parse_csp` returns it, and
      the rule requires at least one non-reporting directive.

PERFORMANCE
    The meta-tag check is a bounded substring scan over an already-fetched body.
    No request is issued, and the body ceiling was applied when it was read.
"""

from __future__ import annotations

import re

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import CSPPolicy, parse_csp

#: A CSP delivered in HTML. Attribute order varies, so both orders are matched.
_META_CSP = re.compile(
    r"<meta[^>]+http-equiv\s*=\s*[\"']content-security-policy[\"'][^>]*>"
    r"|<meta[^>]+content\s*=\s*[\"'][^\"']*[\"'][^>]*http-equiv\s*=\s*"
    r"[\"']content-security-policy[\"'][^>]*>",
    re.IGNORECASE,
)

#: Directives that report but restrict nothing.
_REPORTING_ONLY = frozenset({"report-uri", "report-to"})

#: A starting policy, not a recommendation to paste blindly. The Knowledge Base
#: article carries the rollout guidance; evidence needs something concrete.
_EXPECTED = "default-src 'self'; frame-ancestors 'self'; base-uri 'self'"


@register_rule
class MissingCSP(HeaderRule):
    rule_id = "HDR-002"
    slug = "missing_csp"
    rule_name = "Missing CSP Header"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-HDR-002"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1021", "CWE-79")
    cvss = 6.1

    header_name = c.CSP
    priority = 20

    async def detect(self, context: RuleContext) -> RuleResult | None:
        policy = parse_csp(context.header(self.header_name))

        if policy is not None and self._restricts_anything(policy):
            return None

        # A policy delivered in HTML is a real policy. Checked before reporting,
        # because reporting a protected site is worse than missing an unprotected
        # one — see FALSE POSITIVE PREVENTION.
        if context.html and _META_CSP.search(context.html):
            return None

        evidence = [self.header_evidence(context, expected=_EXPECTED)]
        detail_code = "header_absent"

        report_only = context.header(c.CSP_REPORT_ONLY)
        if report_only:
            detail_code = "report_only_mode"
            evidence.append(
                self.header_evidence(
                    context,
                    header=c.CSP_REPORT_ONLY,
                    observed=report_only,
                    expected="an enforcing Content-Security-Policy header",
                )
            )
        elif policy is not None:
            detail_code = "reporting_directives_only"
            evidence.append(
                Evidence(
                    subject="Content-Security-Policy directives",
                    observed=", ".join(sorted(policy.directives)) or "(none)",
                    expected="at least one restricting directive",
                    location=self._location(context),
                    method="response_header",
                )
            )

        return self.fail(evidence, detail_code=detail_code)

    @staticmethod
    def _restricts_anything(policy: CSPPolicy) -> bool:
        """Whether the policy contains a directive that actually restricts.

        A header of `report-uri /csp` is syntactically a policy and enforces
        nothing. Treating it as present would mark an unprotected site as
        passing — the exact inversion this rule exists to catch.
        """
        return any(name not in _REPORTING_ONLY for name in policy.directives)
