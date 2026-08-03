"""INF-011 — Technology Version Leakage.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented INF range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report a version disclosed by a technology header or an HTML generator tag
    that no other rule covers.

DETECTION LOGIC
    A version appears in one of:

      * a platform header — `X-Generator`, `X-Drupal-Cache`, `X-Shopify-Stage`,
        `Liferay-Portal`, `X-Litespeed-Cache`, `X-Redirect-By`
      * an HTML `<meta name="generator" content="...">` tag

    THE CATCH-ALL, SCOPED SO IT CATCHES ONLY WHAT IS NOT ALREADY CAUGHT.
    `Server`, `X-Powered-By`, `X-AspNet-Version` and `X-AspNetMvc-Version` each
    have their own rule, and none of them is read here. A version disclosure
    therefore produces exactly one finding with one remediation, rather than a
    specific finding and a generic one that both point at the same header.

    THE GENERATOR META TAG IS THE MOST VALUABLE HALF. `<meta name="generator"
    content="WordPress 6.4.2">` is how a WordPress version is most commonly
    disclosed, and it is emitted by default — suppressing it is the deliberate act.

    A VERSION IS REQUIRED. `X-Generator: Drupal 10 (https://www.drupal.org)`
    discloses a major version and is reported; `<meta name="generator"
    content="Hugo">` names a product with no version and is not. See INF-001 for
    the same distinction and the reasoning behind it.

EVIDENCE
    The source — header name or `<meta name="generator">` — the product and version
    extracted, `omitted` as the expectation, and the URL.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — reconnaissance value.
    A disclosed version turns targeting into a lookup; it is not itself a
    weakness, and the fix for the weakness it points at is updating, not hiding.

KNOWLEDGE BASE
    KB-INF-011.

FALSE POSITIVE PREVENTION
    * Headers owned by other rules are not read — see DETECTION LOGIC.
    * A product name with no version does not fire.
    * The meta-tag search is restricted to `<head>`. A `<meta name="generator">`
      inside page content — a forum post quoting HTML, a documentation example —
      is user content, not the site's own declaration, and reporting it would let
      any commenter create a finding on the site they are commenting on.
    * The rule reports the version it read and does not judge whether it is
      current. That needs a vulnerability feed, and asserting staleness without
      one would be inference rather than observation.

PERFORMANCE
    Six header lookups plus one bounded regex over the `<head>` section only. The
    head is located by a substring search and the regex never runs over the whole
    document, so a large page costs the same as a small one. No request.
"""

from __future__ import annotations

import re

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule
from app.scanners.rules.disclosure.patterns import extract_version

#: Platform headers this rule owns.
#:
#: DELIBERATELY EXCLUDES `Server`, `X-Powered-By`, `X-AspNet-Version` and
#: `X-AspNetMvc-Version` — see DETECTION LOGIC.
_PLATFORM_HEADERS: tuple[str, ...] = (
    "x-generator",
    "x-drupal-cache",
    "x-shopify-stage",
    "liferay-portal",
    "x-litespeed-cache",
    "x-redirect-by",
)

_META_GENERATOR = re.compile(
    r"<meta[^>]*\bname\s*=\s*[\"']generator[\"'][^>]*\bcontent\s*=\s*[\"']([^\"']+)[\"']"
    r"|<meta[^>]*\bcontent\s*=\s*[\"']([^\"']+)[\"'][^>]*\bname\s*=\s*[\"']generator[\"']",
    re.IGNORECASE,
)

_EXPECTED = "omitted — publish the product name at most, never the version"


@register_rule
class TechnologyVersionLeakage(DisclosureRule):
    rule_id = "INF-011"
    slug = "technology_version_leakage"
    rule_name = "Technology Version Leakage"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-INF-011"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    priority = 90

    async def detect(self, context: RuleContext) -> RuleResult | None:
        location = self.location(context)
        disclosures: list[Evidence] = []

        for header in _PLATFORM_HEADERS:
            value = context.header(header)
            if not value:
                continue
            product, platform_version = extract_version(value)
            if platform_version is None:
                continue
            disclosures.append(
                self.header_evidence(
                    context,
                    header,
                    expected=_EXPECTED,
                    observed=f"{product or value.strip()} {platform_version}".strip(),
                )
            )

        generator = self._generator_in_head(context.html)
        if generator is not None:
            product, generator_version = extract_version(generator)
            if generator_version is not None:
                disclosures.append(
                    Evidence(
                        subject='<meta name="generator">',
                        observed=generator,
                        expected=_EXPECTED,
                        location=location,
                        raw=f'<meta name="generator" content="{generator}">',
                        method="html_meta",
                    )
                )

        if not disclosures:
            return None

        return self.fail(disclosures, detail_code="version_disclosed")

    @staticmethod
    def _generator_in_head(html: str) -> str | None:
        """The generator tag's content, searched in `<head>` ONLY.

        THE RESTRICTION IS A SECURITY CONTROL, NOT AN OPTIMISATION. A
        `<meta name="generator">` inside page content is user-supplied — a forum
        post, a comment, a documentation example. Searching the whole document
        would let anyone who can post to a site create a finding on it, which is
        the same user-generated-content bypass the verification meta-tag check had
        to close in Step 8.
        """
        if not html:
            return None

        lowered = html.lower()
        head_start = lowered.find("<head")
        if head_start < 0:
            return None
        head_end = lowered.find("</head", head_start)
        head = html[head_start : head_end if head_end > 0 else len(html)]

        match = _META_GENERATOR.search(head)
        if match is None:
            return None
        return (match.group(1) or match.group(2) or "").strip() or None
