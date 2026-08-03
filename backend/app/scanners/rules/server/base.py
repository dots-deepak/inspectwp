"""`ServerRule` — what the thirteen server-configuration rules share.

PURPOSE
    Give the pack one category, one set of preconditions, and one evidence shape.

RESPONSIBILITIES
    Defaults and construction. Every judgement is a rule's.

ARCHITECTURE DECISIONS
    THE PROBE PRECONDITION IS DECLARED, NOT CHECKED.
    Six of these rules need the `ServerProbe` — the advertised methods, the
    opposite scheme's response, a directory index. `requires_probe` and
    `requires_options` are class attributes the base turns into a SKIP, so a rule
    cannot forget the guard.

    That matters more here than in any previous pack, because the failure is
    silent in the dangerous direction: a rule that read "no `Allow` header" from a
    request that never happened would report a server as not advertising `TRACE`
    when nobody asked it. `rules_skipped` says "we did not check"; a pass says
    "we checked and it is fine", and only one of those is true.

    A REVERSE PROXY OR CDN IS THE PACK'S MAIN FALSE-POSITIVE SOURCE.
    Nine of the fifteen checks in the Step 18 brief can be produced by
    infrastructure rather than by the origin: a CDN answers `OPTIONS` itself,
    normalises `Cache-Control`, adds compression, and serves its own error pages.

    `edge_fingerprint()` is here so every rule can say so in its evidence rather
    than each one re-deriving it. It does NOT suppress findings — a CDN-normalised
    header is still what a visitor receives, and telling a customer "this is fine
    because you use Cloudflare" would be guessing about a configuration we cannot
    see. It annotates.

SECURITY CONSIDERATIONS
    Every rule in this pack is read-only over already-fetched responses. No rule
    holds a client; the collector made all six requests.

FUTURE INTEGRATION
    A WordPress pack's directory rules can subclass this for the same probe
    preconditions.
"""

from __future__ import annotations

from app.models.enums import RuleCategory
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.result import Evidence

#: OWASP Top 10 2021 categories used across the pack.
OWASP_MISCONFIGURATION = "A05:2021"  # Security Misconfiguration
OWASP_CRYPTO_FAILURES = "A02:2021"  # Cryptographic Failures

#: Headers that indicate an edge cache or reverse proxy is in front of the origin.
#:
#: USED FOR ANNOTATION, NEVER FOR SUPPRESSION. See ARCHITECTURE DECISIONS.
_EDGE_HEADERS: tuple[tuple[str, str], ...] = (
    ("cf-ray", "Cloudflare"),
    ("cf-cache-status", "Cloudflare"),
    ("x-amz-cf-id", "Amazon CloudFront"),
    ("x-served-by", "Fastly or Varnish"),
    ("x-fastly-request-id", "Fastly"),
    ("x-akamai-transformed", "Akamai"),
    ("x-azure-ref", "Azure Front Door"),
    ("x-cache", "an HTTP cache"),
    ("via", "a proxy"),
)


class ServerRule(BaseRule):
    """Base for every `SRV-*` rule."""

    category = RuleCategory.SERVER_CONFIGURATION
    requires_response = True

    #: Whether this rule needs the `ServerProbe` at all.
    requires_probe: bool = False
    #: Whether it needs the `OPTIONS` response specifically.
    requires_options: bool = False
    #: Whether it needs the opposite-scheme response specifically.
    requires_opposite_scheme: bool = False

    def applies_to(self, context: RuleContext) -> bool:
        """Turn the declared probe preconditions into a skip.

        See ARCHITECTURE DECISIONS for why this must skip rather than pass.
        """
        probe = context.server_probe

        if self.requires_probe and probe is None:
            return False
        if self.requires_options and (probe is None or not probe.options_probed):
            return False
        return not (
            self.requires_opposite_scheme and (probe is None or probe.opposite_scheme_url is None)
        )

    # ── Evidence ──────────────────────────────────────────────────────

    def location(self, context: RuleContext) -> str:
        """The URL the observation came from — the FINAL one after redirects."""
        if context.response is not None:
            return context.response.final_url
        return context.target_url

    def header_evidence(
        self,
        context: RuleContext,
        header: str,
        *,
        expected: str,
        observed: str | None = None,
    ) -> Evidence:
        """A header observation, quoted as the server cased it."""
        wire_name = self._wire_name(context, header)
        value = observed if observed is not None else context.header(header)
        return Evidence(
            subject=wire_name,
            observed=value,
            expected=expected,
            location=self.location(context),
            raw=f"{wire_name}: {value}" if value is not None else None,
            method="response_header",
        )

    def response_evidence(
        self,
        *,
        subject: str,
        observed: str | None,
        expected: str,
        url: str,
        status: int | None = None,
        raw: str | None = None,
        method: str = "response_body",
    ) -> Evidence:
        """An observation about a response as a whole.

        `status` is folded into `observed` when supplied, because for this pack the
        status IS most of the observation — "200 with a directory index" and "403"
        are the finding and its absence.
        """
        detail = observed or ""
        if status is not None:
            detail = f"HTTP {status}{f' — {detail}' if detail else ''}"
        return Evidence(
            subject=subject,
            observed=detail or None,
            expected=expected,
            location=url,
            raw=raw,
            method=method,
        )

    def edge_evidence(self, context: RuleContext) -> Evidence | None:
        """An annotation naming the edge in front of the origin, if any.

        Appended by rules whose finding a CDN could plausibly have produced, so the
        customer knows where to look. It changes no severity — see ARCHITECTURE
        DECISIONS.
        """
        product = self.edge_fingerprint(context)
        if product is None:
            return None
        return Evidence(
            subject="Edge or proxy detected",
            observed=product,
            expected=(
                "check the origin's configuration as well — this header may be set, "
                "rewritten, or removed at the edge"
            ),
            location=self.location(context),
            method="response_header",
        )

    @staticmethod
    def edge_fingerprint(context: RuleContext) -> str | None:
        """Which edge product the response headers indicate, if any."""
        for header, product in _EDGE_HEADERS:
            if context.has_header(header):
                return product
        return None

    @staticmethod
    def _wire_name(context: RuleContext, name: str) -> str:
        lowered = name.lower()
        for wire, _ in context.headers.raw_pairs():
            if wire.lower() == lowered:
                return wire
        return "-".join(part.capitalize() for part in name.split("-"))


__all__ = ["OWASP_CRYPTO_FAILURES", "OWASP_MISCONFIGURATION", "ServerRule"]
