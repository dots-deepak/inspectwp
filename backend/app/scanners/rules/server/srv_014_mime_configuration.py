"""SRV-014 — Improper MIME Type Configuration.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a response whose declared content type is missing, generic, or does not
    match what the body actually is.

DETECTION LOGIC
    Three cases, in descending seriousness:

      1. AN HTML BODY DECLARED AS SOMETHING ELSE — `text/plain`,
         `application/octet-stream` — or an HTML body with no `Content-Type` at all.
         Medium.
      2. `Content-Type` absent entirely. Low.
      3. `Content-Type` present with NO `charset` on a text response. Info.

    CASE 1 IS THE SECURITY CASE, and it is the mirror of HDR-004. A browser that
    receives HTML labelled `text/plain` may sniff the bytes and render it as HTML
    anyway — which is the whole mechanism `X-Content-Type-Options: nosniff` exists to
    stop. Where the declared type is wrong AND `nosniff` is absent, the two combine:
    the site is relying on sniffing to render correctly, so it cannot enable the
    header without breaking itself.

    That combination is the finding worth making. It tells the customer why HDR-004's
    remediation will break their site until this is fixed first — which is an ordering
    dependency neither rule could state alone.

    CASE 3 IS INFO. A missing charset lets a browser guess the encoding, and a guess
    can be exploited for UTF-7 based XSS in very old browsers. No current browser is
    affected. It is reported because it is observable and cheap to fix, at a severity
    that reflects that nothing current is at risk.

EVIDENCE
    The `Content-Type` as sent, what the body actually appears to be, whether
    `nosniff` is present, and the URL.

SEVERITY
    Medium for case 1 with CVSS 4.3; Low for case 2 with 3.1; Info for case 3 with no
    score. Declared Low.

    Case 1 is escalated to HIGH when the mismatch is HTML-declared-as-non-HTML AND
    `nosniff` is absent, with CVSS 6.1 — that is the configuration where a
    content-type confusion attack has a path.

KNOWLEDGE BASE
    KB-SRV-014.

FALSE POSITIVE PREVENTION
    * THE BODY IS SNIFFED CONSERVATIVELY. Only a document opening with a doctype or
      an `<html>` element counts as HTML. A page fragment or a template snippet does
      not, because those are legitimately served as text.
    * `text/html` with any parameters PASSES case 1. `text/html; charset=UTF-8` and
      `text/html;charset=utf-8` are both correct.
    * An XHTML or XML content type on an HTML-looking body PASSES — both render as
      markup and the distinction is not a security matter.
    * A non-HTML body is NOT judged. The scan fetches one HTML page; asserting that a
      JSON endpoint's type is wrong would require fetching one, and this rule reads
      only the homepage.
    * A CDN is annotated where detected — `Content-Type` is occasionally rewritten at
      the edge.

PERFORMANCE
    No request. One header lookup and a substring check over the first 2 KB.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule

_CONTENT_TYPE = "content-type"
_NOSNIFF_HEADER = "x-content-type-options"

#: Content types under which an HTML body is correctly declared.
_MARKUP_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "application/xml",
    "text/xml",
)

#: Types that indicate the server does not know what it is serving.
_GENERIC_TYPES = ("application/octet-stream", "text/plain", "unknown/unknown")

#: Text types where a missing charset is worth an Info note.
_TEXT_TYPES = ("text/html", "text/plain", "text/css", "text/xml")

_CVSS_MISMATCH_SNIFFABLE = 6.1
_CVSS_MISMATCH = 4.3
_CVSS_ABSENT = 3.1


@register_rule
class ImproperMimeConfiguration(ServerRule):
    rule_id = "SRV-014"
    slug = "improper_mime_configuration"
    rule_name = "Improper MIME Type Configuration"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-014"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-430", "CWE-16")
    cvss = _CVSS_ABSENT
    priority = 70

    async def detect(self, context: RuleContext) -> RuleResult | None:
        response = context.response
        if response is None:  # pragma: no cover - requires_response guarantees this
            return None

        raw = context.header(_CONTENT_TYPE)
        media_type = response.content_type
        body_is_html = self._looks_like_html(response.body)
        nosniff = "nosniff" in (context.header(_NOSNIFF_HEADER) or "").lower()
        edge = self.edge_evidence(context)

        # Case 1 — the body is HTML and the declaration says otherwise.
        if body_is_html and (media_type is None or media_type in _GENERIC_TYPES):
            evidence: list[Evidence] = [
                self.header_evidence(
                    context,
                    _CONTENT_TYPE,
                    expected="text/html; charset=UTF-8",
                    observed=raw,
                ),
                Evidence(
                    subject="What the body actually is",
                    observed="an HTML document",
                    expected="a declaration matching the content",
                    location=self.location(context),
                    method="response_body",
                ),
            ]
            if edge is not None:
                evidence.append(edge)

            if not nosniff:
                # THE COMBINATION THAT MATTERS. The site relies on sniffing to render,
                # so it cannot enable nosniff without breaking itself — an ordering
                # dependency neither this rule nor HDR-004 could state alone.
                evidence.append(
                    Evidence(
                        subject="X-Content-Type-Options",
                        observed=None,
                        expected=(
                            "nosniff — but fix the Content-Type FIRST, because this "
                            "page currently depends on sniffing to render"
                        ),
                        location=self.location(context),
                        method="response_header",
                    )
                )
                return self.fail(
                    evidence,
                    detail_code="html_mislabelled_and_sniffable",
                    severity=Severity.HIGH,
                    cvss=_CVSS_MISMATCH_SNIFFABLE,
                )

            return self.fail(
                evidence,
                detail_code="html_mislabelled",
                severity=Severity.MEDIUM,
                cvss=_CVSS_MISMATCH,
            )

        # Case 2 — nothing declared.
        if raw is None:
            evidence = [
                self.header_evidence(
                    context, _CONTENT_TYPE, expected="an explicit type on every response"
                )
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(evidence, detail_code="content_type_absent")

        # Case 3 — a text type with no charset.
        if media_type in _TEXT_TYPES and response.encoding is None:
            evidence = [
                self.header_evidence(
                    context, _CONTENT_TYPE, expected=f"{media_type}; charset=UTF-8"
                ),
                Evidence(
                    subject="Character encoding",
                    observed="not declared — the browser will guess",
                    expected=(
                        "informational — no current browser is exploitable through "
                        "encoding confusion, and the fix is one parameter"
                    ),
                    location=self.location(context),
                    method="response_header",
                ),
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(
                evidence, detail_code="charset_not_declared", severity=Severity.INFO, cvss=None
            )

        return None

    @staticmethod
    def _looks_like_html(body: str) -> bool:
        """Whether the body is an HTML DOCUMENT, conservatively.

        Requires a doctype or an `<html>` element. A fragment containing a `<div>` is
        legitimately served as text — see FALSE POSITIVE PREVENTION.
        """
        head = body[:2048].lstrip().lower()
        return head.startswith("<!doctype html") or head.startswith("<html")
