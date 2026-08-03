"""HDR-011 — Weak Referrer-Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report a Referrer-Policy that is present but discloses the full URL to third
    parties.

DETECTION LOGIC
    The header is present (so HDR-005 passed) and the effective policy is
    `unsafe-url`, or empty, or a value no browser recognises.

    THE LAST RECOGNISED TOKEN WINS, which is the subtlety in this rule. The
    specification allows a comma-separated list so a site can ship a fallback
    alongside a newer policy: `no-referrer, strict-origin-when-cross-origin`. A
    browser applies the LAST value it understands, so reading only the first
    token would judge the fallback and report a correctly configured site.

    An unrecognised value alone means the browser falls back to its default,
    which on current browsers is safe. That is why an unknown token is reported at
    Low and described as ineffective rather than as leaking.

EVIDENCE
    The header as sent, the effective token the browser would apply, and
    `strict-origin-when-cross-origin` as the expectation.

SEVERITY
    Low, matching HDR-005. `unsafe-url` is an explicit decision to send full URLs
    including paths and query strings to every third party — on a site with
    tokens in URLs that is a genuine leak, which is why it is not Info.

    CVSS 3.1 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N).

FALSE POSITIVE PREVENTION
    * The last recognised token is judged, not the first — see above.
    * A missing header is HDR-005's finding; this rule returns None for it.
    * Every policy in `REFERRER_POLICY_STRONG` passes, including `origin` and
      `no-referrer-when-downgrade`. Neither is ideal, but both withhold the path
      and query from cross-origin requests, which is what this rule is about.
      Flagging them would be flagging a preference as a defect.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import split_list

_EXPECTED = "strict-origin-when-cross-origin"


@register_rule
class WeakReferrerPolicy(HeaderRule):
    rule_id = "HDR-011"
    slug = "weak_referrer_policy"
    rule_name = "Weak Referrer-Policy"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-011"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.1

    header_name = c.REFERRER_POLICY
    priority = 51

    async def detect(self, context: RuleContext) -> RuleResult | None:
        raw = context.header(self.header_name)
        if not raw:
            # Absent or empty — HDR-005's finding.
            return None

        tokens = split_list(raw)
        effective = self._effective(tokens)

        if effective in c.REFERRER_POLICY_STRONG:
            return None

        location = self._location(context)

        if effective is None:
            # No token the browser recognises, so it uses its own default.
            # Ineffective rather than leaking — described as such.
            return self.fail(
                [
                    self.header_evidence(context, expected=_EXPECTED),
                    Evidence(
                        subject="Referrer-Policy: effective value",
                        observed="(none recognised)",
                        expected=_EXPECTED,
                        location=location,
                        raw=raw,
                        method="response_header",
                    ),
                ],
                detail_code="unrecognized_value",
            )

        return self.fail(
            [
                self.header_evidence(context, expected=_EXPECTED),
                Evidence(
                    subject="Referrer-Policy: effective value",
                    observed=effective,
                    expected=_EXPECTED,
                    location=location,
                    raw=raw,
                    method="response_header",
                ),
            ],
            detail_code="full_url_disclosed",
        )

    @staticmethod
    def _effective(tokens: tuple[str, ...]) -> str | None:
        """The last token a browser would recognise. See DETECTION LOGIC."""
        known = set(c.REFERRER_POLICY_STRONG) | set(c.REFERRER_POLICY_WEAK)
        for token in reversed(tokens):
            if token in known:
                return token
        return None
