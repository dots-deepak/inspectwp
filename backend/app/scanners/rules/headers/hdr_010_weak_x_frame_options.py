"""HDR-010 — Weak X-Frame-Options.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report an X-Frame-Options header whose value provides no framing protection.

DETECTION LOGIC
    The header is present (so HDR-003 passed) and its value is not `DENY` or
    `SAMEORIGIN`.

    `ALLOW-FROM` IS THE CASE THIS RULE EXISTS FOR, and it is worse than a missing
    header. It was removed from the specification and is ignored by every current
    browser — Chrome never implemented it at all. A site using it has NO framing
    protection while its configuration says otherwise, so nobody revisits it. A
    missing header at least looks missing.

    Any other value — a typo, an empty string, a bare origin — has the same
    effect: the browser does not recognise it and applies no restriction.

EVIDENCE
    The header as sent with its exact value, `DENY` or `SAMEORIGIN` as the
    expectation, and the final URL. When the value is `ALLOW-FROM`, a second item
    names `frame-ancestors` as the replacement, because that is the only way to
    express the intent the operator had.

SEVERITY
    Medium, matching HDR-003 rather than sitting below it. The site is exactly as
    exposed as one with no header, so a lower severity would understate it.

    CVSS 4.3 (AV:N/AC:L/PR:N/UI:R/S:N/C:N/I:L/A:N).

FALSE POSITIVE PREVENTION
    * Comparison is case-insensitive and whitespace-tolerant: `deny`, `DENY` and
      ` Deny ` are all correct.
    * A missing header is HDR-003's finding, and this rule returns None for it.
    * A duplicated header producing `SAMEORIGIN, SAMEORIGIN` is accepted. Browsers
      that see a repeated X-Frame-Options with identical values apply it; this is
      a middleware artefact, not a security finding.
    * When a valid CSP `frame-ancestors` is also present, the finding is
      DOWNGRADED to Low rather than suppressed. The browser is protected by the
      CSP, so the risk is low — but the useless header is still there, still
      misleading anyone who reads the configuration.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import normalize_token, parse_csp, split_list

_FRAME_ANCESTORS = "frame-ancestors"
_CVSS_UNPROTECTED = 4.3
_CVSS_CSP_COVERS_IT = 2.0


@register_rule
class WeakXFrameOptions(HeaderRule):
    rule_id = "HDR-010"
    slug = "weak_x_frame_options"
    rule_name = "Weak X-Frame-Options"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-HDR-010"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1021",)
    cvss = _CVSS_UNPROTECTED

    header_name = c.X_FRAME_OPTIONS
    priority = 31

    async def detect(self, context: RuleContext) -> RuleResult | None:
        raw = context.header(self.header_name)
        if not raw:
            # Absent, or present and empty — HDR-003's finding.
            return None

        value = normalize_token(raw)

        # A repeated header collapses to identical tokens. See FALSE POSITIVE
        # PREVENTION — this is middleware noise, not a misconfiguration.
        tokens = split_list(raw)
        if value in c.XFO_STRONG_VALUES or (
            tokens and all(token in c.XFO_STRONG_VALUES for token in tokens)
        ):
            return None

        evidence = [self.header_evidence(context, expected="DENY or SAMEORIGIN")]

        if value.startswith(c.XFO_ALLOW_FROM):
            evidence.append(
                Evidence(
                    subject="Content-Security-Policy: frame-ancestors",
                    observed=None,
                    expected=(
                        "frame-ancestors with the permitted origins — ALLOW-FROM was "
                        "removed from the specification and is ignored by all browsers"
                    ),
                    location=self._location(context),
                    method="response_header",
                )
            )
            detail_code = "allow_from_deprecated"
        else:
            detail_code = "unrecognized_value"

        # A CSP that covers framing means the browser IS protected; the header is
        # merely misleading. Reported low rather than suppressed — see above.
        policy = parse_csp(context.header(c.CSP))
        if policy is not None and policy.has(_FRAME_ANCESTORS):
            evidence.append(
                self.header_evidence(
                    context,
                    header=c.CSP,
                    observed=policy.raw,
                    expected="already provides framing protection; remove the stale header",
                )
            )
            return self.fail(
                evidence,
                detail_code=f"{detail_code}_csp_covers_it",
                severity=Severity.LOW,
                cvss=_CVSS_CSP_COVERS_IT,
            )

        return self.fail(evidence, detail_code=detail_code)
