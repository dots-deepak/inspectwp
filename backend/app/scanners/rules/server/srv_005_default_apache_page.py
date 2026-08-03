"""SRV-005 — Default Apache Page Detected.

NEW RULE. Not in SCANNER_CATALOG.md §7; numbered above the documented SRV range so
SRV-001 to SRV-004 keep their documented meanings. Recorded in ROADMAP.md.

PURPOSE
    Report a host serving Apache's stock default document instead of a site.

DETECTION LOGIC
    The homepage body matches `signatures.APACHE_DEFAULT` — either a standalone
    marker such as "this is the default welcome page used to test the correct
    operation", or a stock `<title>` together with a stock body phrase.

    TWO INDEPENDENT SIGNALS, unless the marker is unambiguous on its own. A page
    whose title is "Apache2 Ubuntu Default Page" AND whose body says "It works!" is
    a default page. One containing only the word "Apache" is a page that mentions
    Apache, and matching that would fire on documentation, blog posts, and this
    project's own notes.

    WHY A DEFAULT PAGE IS A SECURITY FINDING AND NOT MERELY UNTIDY. It means the
    virtual host serving this name is not the site anybody configured. Three things
    follow:

      * the host is unmanaged, so nothing on it is being patched deliberately
      * the default document root is exposed, and Apache's default configuration
        enables `Indexes` on it in several distributions
      * the page itself names the distribution and the config file layout, which is
        a free fingerprint

    It is also frequently a symptom rather than the problem: a certificate on the
    wrong virtual host, or a DNS record pointing at a decommissioned server that
    somebody will eventually reuse.

EVIDENCE
    The matched marker, the status, the URL, and the `Server` header when present so
    the customer can see the two agree.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — nothing is exposed
    directly; the finding is that a host is unmanaged and self-identifying.

    Deliberately not Medium: on a deliberately parked domain this is expected, and a
    Medium finding on an intentionally blank host would be noise.

KNOWLEDGE BASE
    KB-SRV-005.

FALSE POSITIVE PREVENTION
    * TWO SIGNALS, or one unambiguous marker — see DETECTION LOGIC. This is the
      whole rule.
    * A page ABOUT Apache does not match. The signature list contains no bare
      product name.
    * The `Server` header is NOT used to confirm. A reverse proxy or CDN rewrites it
      routinely, and a site correctly served by Apache sends it on every response —
      keying on it would fire on a large share of the web.
    * Only the homepage is examined. The default page for some other virtual host is
      not this site's configuration.

PERFORMANCE
    No request. Substring matching over the first 8 KB of an already-fetched body.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule
from app.scanners.rules.server.signatures import APACHE_DEFAULT, matches_default_page

_EXPECTED = "the site's own homepage, and no default document in the web root"


@register_rule
class DefaultApachePage(ServerRule):
    rule_id = "SRV-005"
    slug = "default_apache_page"
    rule_name = "Default Apache Page Detected"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-005"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1188", "CWE-200")
    cvss = 3.7
    priority = 40

    requires_html = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        marker = matches_default_page(APACHE_DEFAULT, context.html)
        if marker is None:
            return None

        evidence: list[Evidence] = [
            self.response_evidence(
                subject=f"{APACHE_DEFAULT.product} default page",
                observed=f"matched {marker!r}",
                expected=_EXPECTED,
                url=self.location(context),
                status=context.response.status_code if context.response else None,
            )
        ]

        server = context.header("server")
        if server:
            evidence.append(
                self.header_evidence(
                    context,
                    "server",
                    expected="consistent with the site actually being served here",
                )
            )

        return self.fail(evidence, detail_code="default_document_served")
