"""SRV-006 — Default Nginx Page Detected.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a host serving nginx's stock "Welcome to nginx!" document instead of a
    site.

DETECTION LOGIC
    The homepage body contains nginx's standalone marker — "if you see this page,
    the nginx web server is successfully installed" — or the stock `<title>`
    together with a stock body phrase.

    NGINX'S DEFAULT PAGE IS A STRONGER SIGNAL THAN APACHE'S, and the reason is worth
    stating: nginx's default configuration serves this document for any server name
    it does not recognise. So finding it usually means the requested hostname
    matches no `server_name` block at all — the site is not merely unmanaged, it is
    not configured on this host.

    That distinction is why the finding's evidence says "no matching server block"
    rather than "a default page is present": it points the customer at the actual
    cause.

EVIDENCE
    The matched marker, the status, the URL, and the `Server` header when present.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — as SRV-005. Nothing is
    exposed; the finding is that the hostname reaches a host that does not serve it.

KNOWLEDGE BASE
    KB-SRV-006.

FALSE POSITIVE PREVENTION
    * Two signals, or one unambiguous marker.
    * A page about nginx does not match — no bare product name is in the signature.
    * The `Server` header is not used to confirm; nginx sends it on a large share of
      correctly configured sites.
    * Only the homepage is examined.

PERFORMANCE
    No request. Substring matching over the first 8 KB of an already-fetched body.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule
from app.scanners.rules.server.signatures import NGINX_DEFAULT, matches_default_page

_EXPECTED = "the site's own homepage, served by a matching server_name block"


@register_rule
class DefaultNginxPage(ServerRule):
    rule_id = "SRV-006"
    slug = "default_nginx_page"
    rule_name = "Default Nginx Page Detected"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-006"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1188", "CWE-200")
    cvss = 3.7
    priority = 41

    requires_html = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        marker = matches_default_page(NGINX_DEFAULT, context.html)
        if marker is None:
            return None

        evidence: list[Evidence] = [
            self.response_evidence(
                subject=f"{NGINX_DEFAULT.product} default page",
                observed=f"matched {marker!r}",
                expected=_EXPECTED,
                url=self.location(context),
                status=context.response.status_code if context.response else None,
            ),
            Evidence(
                subject="Likely cause",
                # Named because it points at the actual fix. See DETECTION LOGIC.
                observed=(
                    "the requested hostname matches no server_name block, so nginx "
                    "served its default site"
                ),
                expected="a server block whose server_name covers this hostname",
                location=self.location(context),
                method="response_body",
            ),
        ]

        if context.header("server"):
            evidence.append(
                self.header_evidence(
                    context,
                    "server",
                    expected="consistent with the site actually being served here",
                )
            )

        return self.fail(evidence, detail_code="default_document_served")
