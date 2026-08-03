"""HDR-007 — Weak CSP Configuration.

PURPOSE
    Report a Content-Security-Policy that is present but permits what it exists
    to prevent.

DETECTION LOGIC
    The policy exists (so HDR-002 passed) and at least one of:

      1. a script directive permits `'unsafe-inline'` with no nonce or hash;
      2. a script directive permits `'unsafe-eval'`;
      3. a script directive permits a bare `*` or `data:`;
      4. neither `frame-ancestors` nor `base-uri` is present.

    CONFIDENCE IS MEDIUM, DELIBERATELY, and it is the only rule in this pack that
    is not High. RULE_ENGINE.md §16 reserves High for a directly observed fact.
    Cases 1–3 are directly observed. Case 4 is a judgement about completeness,
    and a policy without `base-uri` may be entirely adequate for a site that
    emits no `<base>` tag. The rule reports what it sees; it does not claim
    certainty it lacks.

    A NONCE OR HASH NEUTRALIZES `'unsafe-inline'`. CSP Level 2 and later ignore
    `'unsafe-inline'` in a directive that also carries a nonce or hash — sites
    keep it deliberately for older browsers. This is the most common false
    positive in CSP tooling, and `CSPPolicy.is_neutralized` exists to prevent it.

EVIDENCE
    One item per weakness found, each naming the directive, the offending source
    expression, and what it should be instead. The full policy is quoted once, so
    the customer can see the whole thing rather than fragments.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. Deliberately BELOW HDR-002's High: a weak
    policy still blocks a great deal, and ranking it equal to no policy would tell
    a customer their partial work bought them nothing.

    CVSS 5.4 (AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N).

FALSE POSITIVE PREVENTION
    * A nonce or hash makes `'unsafe-inline'` inert — see above.
    * `'unsafe-inline'` in `style-src` is NOT reported. It enables CSS-based
      exfiltration, not script execution, and nearly every real site needs it.
      Reporting it would fire on almost every scan and train customers to ignore
      the rule.
    * `default-src` is only judged as a script directive when no `script-src`
      overrides it, which `effective_sources` models.
    * `data:` is only reported in script directives. It is ordinary and necessary
      in `img-src`.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import CSPPolicy, parse_csp

_UNSAFE_INLINE = "'unsafe-inline'"
_UNSAFE_EVAL = "'unsafe-eval'"
_WILDCARD = "*"
_DATA = "data:"


@register_rule
class WeakCSP(HeaderRule):
    rule_id = "HDR-007"
    slug = "weak_csp_configuration"
    rule_name = "Weak CSP Configuration"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-HDR-007"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1021", "CWE-79")
    cvss = 5.4
    #: See DETECTION LOGIC — completeness is a judgement, not an observation.
    confidence = Confidence.MEDIUM

    header_name = c.CSP
    priority = 70

    async def detect(self, context: RuleContext) -> RuleResult | None:
        policy = parse_csp(context.header(self.header_name))

        # No policy at all is HDR-002's finding. Reporting it here as well would
        # produce two findings for one problem, and the customer would fix one.
        if policy is None or not policy.directives:
            return None

        weaknesses = self._weaknesses(context, policy)
        if not weaknesses:
            return None

        # The whole policy, once, alongside the specific weaknesses. A customer
        # editing a CSP needs to see the line they are editing.
        weaknesses.append(
            self.header_evidence(
                context,
                observed=policy.raw,
                expected="a policy without unsafe-inline, unsafe-eval or wildcard script sources",
            )
        )

        return self.fail(weaknesses, detail_code="weak_directives")

    def _weaknesses(self, context: RuleContext, policy: CSPPolicy) -> list[Evidence]:
        """Every observed weakness, as evidence items."""
        found: list[Evidence] = []
        location = self._location(context)

        for directive in c.CSP_SCRIPT_DIRECTIVES:
            # `default-src` is only the effective script source when no
            # `script-src` overrides it — otherwise its sources are irrelevant
            # to script execution and reporting them would be wrong.
            if directive == c.CSP_FETCH_FALLBACK and any(
                policy.has(other)
                for other in c.CSP_SCRIPT_DIRECTIVES
                if other != c.CSP_FETCH_FALLBACK
            ):
                continue
            if not policy.has(directive):
                continue

            sources = policy.sources(directive)

            if _UNSAFE_INLINE in sources and not policy.is_neutralized(directive):
                found.append(
                    Evidence(
                        subject=f"Content-Security-Policy: {directive}",
                        observed=_UNSAFE_INLINE,
                        expected="a nonce or hash instead of 'unsafe-inline'",
                        location=location,
                        raw=f"{directive} {' '.join(sources)}",
                        method="response_header",
                    )
                )

            if _UNSAFE_EVAL in sources:
                found.append(
                    Evidence(
                        subject=f"Content-Security-Policy: {directive}",
                        observed=_UNSAFE_EVAL,
                        expected="no 'unsafe-eval'",
                        location=location,
                        raw=f"{directive} {' '.join(sources)}",
                        method="response_header",
                    )
                )

            for permissive in (_WILDCARD, _DATA):
                if permissive in sources:
                    found.append(
                        Evidence(
                            subject=f"Content-Security-Policy: {directive}",
                            observed=permissive,
                            expected="an explicit origin allowlist",
                            location=location,
                            raw=f"{directive} {' '.join(sources)}",
                            method="response_header",
                        )
                    )

        for required in c.CSP_REQUIRED_DIRECTIVES:
            # Not covered by `default-src`, so their absence is a real gap rather
            # than a fallback the browser will apply.
            if not policy.has(required):
                found.append(
                    Evidence(
                        subject=f"Content-Security-Policy: {required}",
                        observed=None,
                        expected=f"{required} 'self'",
                        location=location,
                        method="response_header",
                    )
                )

        return found
