"""SRV-008 — Default Server Error Pages.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a server returning its stock error document instead of a custom one.

DETECTION LOGIC
    The error-probe response body matches a signature in
    `signatures.ERROR_PAGE_SIGNATURES` — Apache's `<address>Apache/`, nginx's
    `<center>nginx`, IIS's "HTTP Error 404. The requested resource is not found",
    Tomcat's `<h1>HTTP Status 404`.

    THE PROBE IS THE ONE THE COLLECTOR ALREADY MADE. One `GET` for a fixed,
    obviously-synthetic path that cannot exist. No additional request, and no
    sequence of paths — requesting several to find one that behaves differently is
    fuzzing, which the Step 18 brief excludes.

    THIS IS A DIFFERENT FINDING FROM INF-008, and the boundary matters.

      * INF-008 reports DIAGNOSTIC output: a PHP warning, a SQL error, a filesystem
        path. Something the application leaked.
      * SRV-008 reports a STOCK page: three lines of vendor text with no diagnostic
        content at all. Something the server did because nobody configured it.

    A debug page trips both, so SRV-008 DEFERS when INF-008's signatures match —
    the diagnostic finding is the more serious and the more specific, and two
    findings for one unconfigured error handler would mean a customer fixing one and
    still seeing the other.

    WHY IT IS WORTH REPORTING AT ALL. The stock page names the server, and on Apache
    it names the version too — which is a banner disclosure on a path where nobody
    thinks to look for one. It also confirms no custom error handling exists, which
    means a future application error will be presented to visitors however the
    framework chooses.

EVIDENCE
    The matched marker, the product it identifies, the status, and the probed URL.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — the disclosure is the
    server product and sometimes its version, which is reconnaissance.

    ESCALATED TO MEDIUM when the stock page carries a VERSION — Apache's default
    `<address>Apache/2.4.41 (Ubuntu) Server at ... Port 80</address>` publishes the
    exact build on a page most operators never see, and `ServerTokens Prod` does not
    remove it from every distribution's error document.

KNOWLEDGE BASE
    KB-SRV-008.

FALSE POSITIVE PREVENTION
    * SIGNATURE-BASED, and the signatures are anchored to vendor markup — a custom
      404 with friendly copy trips none of them.
    * A CDN's error page — Cloudflare's "Error 1016", Fastly's — is NOT in the
      signature list and does not match. Where an edge is detected, the finding is
      annotated so the customer knows the origin may differ.
    * DEFERS TO INF-008 when diagnostic output is present — see DETECTION LOGIC.
    * SKIPS when the error probe was not made. A page nobody requested is not a
      server with custom error handling.

PERFORMANCE
    No request of its own; the error probe is shared with INF-008 and INF-009.
    Substring matching over the first 8 KB.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.patterns import matched_signatures
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule
from app.scanners.rules.server.signatures import matched_error_page

_EXPECTED = "a custom error document with no server product or version"
_CVSS_WITH_VERSION = 4.3


@register_rule
class DefaultErrorPage(ServerRule):
    rule_id = "SRV-008"
    slug = "default_error_page"
    rule_name = "Default Server Error Pages"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-008"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200", "CWE-1188")
    cvss = 3.7
    priority = 45

    def applies_to(self, context: RuleContext) -> bool:
        """Skip unless the error probe produced a body."""
        return self._probe_response(context) is not None

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = self._probe_response(context)
        if probe is None:  # pragma: no cover - applies_to already skipped
            return None

        # INF-008 and INF-009 own diagnostic output. See DETECTION LOGIC.
        if matched_signatures(probe.body):
            return None

        match = matched_error_page(probe.body)
        if match is None:
            return None

        _, marker, product = match
        version = self._version_in(probe.body)

        evidence: list[Evidence] = [
            self.response_evidence(
                subject=f"Default {product} error page",
                observed=f"matched {marker!r}",
                expected=_EXPECTED,
                url=probe.final_url,
                status=probe.status_code,
            )
        ]

        if version is not None:
            evidence.append(
                Evidence(
                    subject="Server version in the error page",
                    observed=version,
                    expected=(
                        "no version — ServerTokens Prod does not remove it from every "
                        "distribution's error document"
                    ),
                    location=probe.final_url,
                    method="response_body",
                )
            )

        edge = self.edge_evidence(context)
        if edge is not None:
            evidence.append(edge)

        if version is not None:
            return self.fail(
                evidence,
                detail_code="default_error_page_with_version",
                severity=Severity.MEDIUM,
                cvss=_CVSS_WITH_VERSION,
            )
        return self.fail(evidence, detail_code="default_error_page")

    @staticmethod
    def _probe_response(context: RuleContext):
        baseline = context.error_baseline
        probe = getattr(baseline, "response", None) if baseline is not None else None
        return probe if probe is not None and probe.body else None

    @staticmethod
    def _version_in(body: str) -> str | None:
        """A product/version pair inside the stock page's signature block.

        Restricted to Apache's `<address>` element and nginx's `<center>` footer,
        which is where a default page publishes it. Searching the whole body would
        match a version mentioned in page content.
        """
        import re

        match = re.search(r"(?is)<(?:address|center)>\s*([A-Za-z][\w\-.]*/\d+(?:\.\d+)*)", body)
        return match.group(1) if match else None
