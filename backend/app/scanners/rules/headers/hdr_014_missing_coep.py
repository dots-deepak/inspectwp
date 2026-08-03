"""HDR-014 — Missing Cross-Origin-Embedder-Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report a site that has started configuring cross-origin isolation and has not
    finished, leaving the isolation inactive.

DETECTION LOGIC
    `Cross-Origin-Embedder-Policy` is absent AND `Cross-Origin-Opener-Policy` is
    already set to `same-origin`.

    THE COOP PRECONDITION IS THE MOST IMPORTANT DECISION IN THIS RULE, and it is
    a deliberate departure from a literal reading of "Missing COEP".

    `require-corp` refuses to load ANY cross-origin resource that has not opted in
    with its own CORP header. On a typical WordPress site that means fonts, embedded
    video, analytics, ad tags and third-party images all stop loading. A rule that
    reported missing COEP on every site would be recommending a change that visibly
    breaks the site — and a scanner whose advice breaks sites is worse than no
    scanner, because a customer who follows it once will not follow it again.

    COEP is only useful as one half of cross-origin isolation, whose other half is
    `COOP: same-origin`. A site that has set COOP to `same-origin` has demonstrably
    chosen that path — most likely for `SharedArrayBuffer` or high-resolution
    timers — and its isolation is silently INACTIVE without COEP. That is a real,
    specific, actionable finding rather than generic advice.

    So this rule fires on incomplete isolation, not on absence. The trade-off is
    that a site with no isolation at all is not told to adopt it, which is correct:
    adopting it is an architectural decision, not a security fix.

EVIDENCE
    The absent COEP header, `require-corp` as the expectation, and the COOP value
    that establishes the intent — the second item is what makes this finding
    justifiable to a customer.

SEVERITY
    Info. Nothing is exposed by this; a protection the operator intended is simply
    not in effect. No CVSS is published, because there is no vulnerability to
    score — inventing one would misrepresent an informational observation.

FALSE POSITIVE PREVENTION
    * Not reported unless COOP is `same-origin` — see above.
    * `same-origin-allow-popups` does NOT trigger the rule. It is incompatible with
      cross-origin isolation by design, so a site using it has chosen popups over
      isolation and is not half-configured.
    * `credentialless` PASSES. It achieves isolation without requiring every
      cross-origin resource to opt in, and is the better choice for most sites.
    * Non-HTML responses are skipped.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import HeaderRule
from app.scanners.rules.headers.parsers import normalize_token

_COOP_ISOLATING = "same-origin"


@register_rule
class MissingCOEP(HeaderRule):
    rule_id = "HDR-014"
    slug = "missing_cross_origin_embedder_policy"
    rule_name = "Missing Cross-Origin-Embedder-Policy"
    version = "1.0.0"
    severity = Severity.INFO
    knowledge_base_id = "KB-HDR-014"
    #: No OWASP mapping. `BaseRule.validate` permits this for INFO rules: the Top
    #: 10 categorises weaknesses, and an inactive optional isolation feature is
    #: not one. A mapping here would have to be invented.
    cwe = ("CWE-16",)
    #: No CVSS — see SEVERITY.
    cvss = None

    header_name = c.COEP
    requires_html = True
    priority = 91

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if normalize_token(context.header(self.header_name)) in c.COEP_STRONG_VALUES:
            return None

        # Only a site that has already committed to isolation is half-configured.
        # See DETECTION LOGIC — this is what keeps the rule from breaking sites.
        coop = normalize_token(context.header(c.COOP))
        if coop != _COOP_ISOLATING:
            return None

        return self.fail(
            [
                self.header_evidence(context, expected="require-corp or credentialless"),
                self.header_evidence(
                    context,
                    header=c.COOP,
                    expected=(
                        "already set to same-origin, so cross-origin isolation is "
                        "intended but inactive without COEP"
                    ),
                ),
            ],
            detail_code="isolation_incomplete",
        )
