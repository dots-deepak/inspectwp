"""SRV-003 — OPTIONS Method Exposure.

PURPOSE
    Report a server that answers `OPTIONS` with a full inventory of its supported
    methods, or with additional headers a client has no use for.

DETECTION LOGIC
    An `OPTIONS /` response succeeds and either:

      1. its `Allow` header names a WRITE method — `PUT`, `DELETE`, `PATCH` — on a
         path that serves a public web page; or
      2. it discloses additional configuration headers, such as WebDAV's `DAV` and
         `MS-Author-Via`.

    A PLAIN `Allow: GET, HEAD, POST, OPTIONS` IS NOT A FINDING. `OPTIONS` is a
    documented part of HTTP, CORS preflight requires it, and a server answering it
    correctly is doing its job. A rule that fired on every `OPTIONS` response would
    fire on every well-configured site — which is how a Low-severity rule teaches
    customers to ignore the Low tier.

    So the finding is about what the answer CONTAINS, not that an answer exists.

    WHY A WRITE METHOD ON A PAGE PATH MATTERS. `PUT` advertised at the document root
    was how file-upload compromises worked before WebDAV was usually disabled. It
    does not prove writes are permitted — authorisation may still refuse them, and
    this scanner will not test that, because testing it means attempting a write.
    It proves the method is enabled and reachable, which is worth telling the
    customer.

    `DAV` headers indicate WebDAV is configured. On a site serving web pages that is
    almost always unintended.

EVIDENCE
    The `Allow` header as sent, which write methods it names, any WebDAV headers, the
    URL asked, and an edge annotation when a CDN is in front.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.7
    (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — reconnaissance value. Whether the write
    actually succeeds is a question only an active test could answer, and ADR-006
    excludes it, so the finding does not claim more than it observed.

KNOWLEDGE BASE
    KB-SRV-003.

FALSE POSITIVE PREVENTION
    * SKIPS when `OPTIONS` was not probed.
    * A plain read-only `Allow` list PASSES — see above. This is the single most
      important control in this rule.
    * A CDN answering `OPTIONS` on the origin's behalf is annotated, not suppressed.
    * `TRACE`, `TRACK` and `DEBUG` are NOT reported here. SRV-002 owns them at High,
      and reporting them again at Low would give a customer two findings for one
      `Allow` header with different severities.
    * A 405 or 501 for `OPTIONS` passes: the server declining to answer is the
      conservative configuration.

PERFORMANCE
    No request of its own — the `OPTIONS` response is shared with SRV-002.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule

#: Methods that change state. Advertised on a page path, they are worth reporting.
_WRITE_METHODS = ("PUT", "DELETE", "PATCH", "MKCOL", "COPY", "MOVE", "PROPPATCH", "LOCK")

#: WebDAV advertisement headers.
_WEBDAV_HEADERS = ("dav", "ms-author-via")

#: Owned by SRV-002 at High. Excluded here so one `Allow` header is one finding.
_OWNED_BY_SRV_002 = {"TRACE", "TRACK", "DEBUG"}

_EXPECTED = "GET, HEAD, POST, OPTIONS only on a path that serves web pages"


@register_rule
class OptionsMethodExposure(ServerRule):
    rule_id = "SRV-003"
    slug = "options_method_exposure"
    rule_name = "OPTIONS Method Exposure"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-003"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    cvss = 3.7
    priority = 20

    requires_probe = True
    requires_options = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = context.server_probe
        response = probe.options_response

        # The server declining to answer is the conservative configuration.
        if not response.is_success:
            return None

        methods = [m for m in probe.allowed_methods if m not in _OWNED_BY_SRV_002]
        writes = [method for method in methods if method in _WRITE_METHODS]
        webdav = [header for header in _WEBDAV_HEADERS if response.headers.has(header)]

        # A plain read-only Allow list is correct behaviour. See DETECTION LOGIC.
        if not writes and not webdav:
            return None

        allow_header = response.headers.get("allow")
        url = response.final_url
        evidence: list[Evidence] = [
            self.response_evidence(
                subject="Allow (OPTIONS response)",
                observed=allow_header,
                expected=_EXPECTED,
                url=url,
                status=response.status_code,
                raw=f"Allow: {allow_header}" if allow_header else None,
                method="options_request",
            )
        ]

        if writes:
            evidence.append(
                Evidence(
                    subject="State-changing methods advertised",
                    observed=", ".join(writes),
                    expected=(
                        "not advertised on a page path — this does not prove writes "
                        "succeed, only that the methods are enabled"
                    ),
                    location=url,
                    method="options_request",
                )
            )

        evidence.extend(
            Evidence(
                subject=f"WebDAV header: {header}",
                observed=response.headers.get(header),
                expected="WebDAV disabled on a site serving web pages",
                location=url,
                method="options_request",
            )
            for header in webdav
        )

        edge = self.edge_evidence(context)
        if edge is not None:
            evidence.append(edge)

        return self.fail(
            evidence,
            detail_code="webdav_advertised" if webdav else "write_methods_advertised",
        )
