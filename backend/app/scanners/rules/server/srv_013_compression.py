"""SRV-013 — Weak Compression Configuration.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a compression configuration that either compresses a response carrying a
    session cookie, or does not compress a large text response at all.

DETECTION LOGIC
    Two cases:

      1. `Content-Encoding` is present AND the response sets a session-shaped cookie.
         Low.
      2. No `Content-Encoding` on an HTML response over 32 KB. Info.

    CASE 1 IS THE BREACH CONSIDERATION, AND IT IS DELIBERATELY LOW — which needs
    justifying, because compression-side-channel findings are often reported higher
    than they deserve.

    BREACH requires all of: a secret reflected in the response body, attacker-
    controlled input also reflected in the same response, compression enabled, and
    the ability to observe compressed sizes across many requests. A scanner can
    observe exactly one of those four passively. Reporting High on a quarter of the
    preconditions would be asserting a vulnerability we cannot see.

    So the finding says what was observed — compression on a response that carries a
    session — and states plainly that the remaining preconditions were not checked.
    Disabling compression is usually the WRONG remediation; the article recommends
    per-request CSRF tokens and length masking instead.

    CASE 2 IS NOT A SECURITY FINDING AT ALL and is reported at Info because the brief
    asks about compression configuration and an uncompressed 200 KB page is a real
    misconfiguration — just not a security one. Saying so is more useful than
    silently omitting it or dressing it up.

EVIDENCE
    The `Content-Encoding` header, the body size, the cookie names when present, and
    an edge annotation — compression is very often applied at the CDN rather than the
    origin.

SEVERITY
    Low for case 1 with CVSS 3.1; Info for case 2 with no score.

KNOWLEDGE BASE
    KB-SRV-013.

FALSE POSITIVE PREVENTION
    * COMPRESSION ALONE IS NEVER REPORTED. Compression is correct, expected, and on
      almost every site. Only its combination with a session cookie is reported, and
      then at Low.
    * A non-session cookie does not trigger case 1 — an analytics or consent cookie
      is not a secret worth a side channel.
    * Case 2 requires an HTML content type. An uncompressed image or PDF is correct;
      those formats are already compressed and re-compressing them wastes CPU.
    * Case 2's threshold is 32 KB, above which the omission is deliberate or an
      oversight rather than a rounding matter.
    * The edge annotation exists because a CDN commonly compresses on the origin's
      behalf, so "no `Content-Encoding`" from the origin may still mean a compressed
      response for real visitors.

PERFORMANCE
    No request. Two header lookups and a length comparison on an already-fetched body.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule

_CONTENT_ENCODING = "content-encoding"
_SET_COOKIE = "set-cookie"

#: Cookie-name fragments indicating a session credential.
_SESSION_HINTS = ("session", "sess", "sid", "auth", "token", "logged_in", "wordpress_sec")

#: Bytes above which an uncompressed HTML response is worth noting.
#:
#: 32 KB. Below this the saving is marginal and the omission is not a decision
#: anybody made; above it, it is either deliberate or an oversight.
_LARGE_BODY_BYTES = 32 * 1024

_CVSS_COMPRESSED_SESSION = 3.1


@register_rule
class WeakCompressionConfiguration(ServerRule):
    rule_id = "SRV-013"
    slug = "weak_compression_configuration"
    rule_name = "Weak Compression Configuration"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-013"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-310",)
    cvss = _CVSS_COMPRESSED_SESSION
    #: The observation is direct; the RELEVANCE is a judgement, because three of
    #: BREACH's four preconditions cannot be observed passively. §16 reserves High
    #: for a directly observed FINDING, and this is a directly observed condition.
    confidence = Confidence.MEDIUM
    priority = 65

    async def detect(self, context: RuleContext) -> RuleResult | None:
        response = context.response
        if response is None:  # pragma: no cover - requires_response guarantees this
            return None

        encoding = context.header(_CONTENT_ENCODING)
        cookies = self._session_cookies(context)
        edge = self.edge_evidence(context)

        if encoding and cookies:
            evidence: list[Evidence] = [
                self.header_evidence(
                    context,
                    _CONTENT_ENCODING,
                    expected=(
                        "compression is fine — but pair it with per-request CSRF tokens "
                        "rather than disabling it"
                    ),
                ),
                Evidence(
                    subject="Session cookie on a compressed response",
                    observed=f"cookies issued: {', '.join(cookies)}",
                    expected="a secret not reflected in a compressed body",
                    location=self.location(context),
                    method="response_header",
                ),
                Evidence(
                    subject="What was NOT checked",
                    # SAID EXPLICITLY. A scanner can observe one of BREACH's four
                    # preconditions passively, and a finding that implied otherwise
                    # would be asserting a vulnerability it cannot see.
                    observed=(
                        "whether a secret is reflected in the body, whether "
                        "attacker-controlled input is reflected alongside it, and "
                        "whether response sizes are observable"
                    ),
                    expected="reviewed manually before treating this as exploitable",
                    location=self.location(context),
                    method="response_header",
                ),
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(evidence, detail_code="compression_with_session_cookie")

        if (
            not encoding
            and response.content_type == "text/html"
            and len(response.body) >= _LARGE_BODY_BYTES
        ):
            evidence = [
                self.header_evidence(
                    context,
                    _CONTENT_ENCODING,
                    expected="gzip or br on a text response of this size",
                ),
                Evidence(
                    subject="Uncompressed HTML response size",
                    observed=f"{len(response.body)} bytes",
                    expected=(
                        "informational — a performance matter rather than a security "
                        "one, reported because the configuration is observable"
                    ),
                    location=self.location(context),
                    method="response_header",
                ),
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(
                evidence,
                detail_code="large_response_uncompressed",
                severity=Severity.INFO,
                cvss=None,
            )

        return None

    @staticmethod
    def _session_cookies(context: RuleContext) -> tuple[str, ...]:
        """Session-shaped cookie NAMES. Never the values."""
        names: list[str] = []
        for value in context.headers.get_all(_SET_COOKIE):
            name = value.split("=", 1)[0].strip()
            if name and any(hint in name.lower() for hint in _SESSION_HINTS):
                names.append(name)
        return tuple(names)
