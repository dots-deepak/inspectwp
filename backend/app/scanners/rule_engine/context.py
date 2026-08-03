"""`RuleContext` — what every rule reads.

PURPOSE
    Give each rule one read-only view of everything the scan collected.

RESPONSIBILITIES
    Carrying data. It fetches nothing, and it holds no client — a rule that
    could issue its own request would bypass the shared client's SSRF
    revalidation and its duplicate-request cache.

ARCHITECTURE DECISIONS
    READ-ONLY, ENFORCED. RULE_ENGINE.md §10: "Rules may only read this data.
    Rules must never modify it."

    That is not politeness. Rules run in sequence over one context; a rule that
    mutated it would change what every later rule sees, making the outcome
    depend on execution order in a way nobody documents. A finding would then
    be reproducible only by running the same rules in the same order — which
    is not reproducible at all.

    So the dataclass is frozen, `headers` is an immutable `Headers`, and the
    collections are tuples.

    EVERY FIELD §10 NAMES IS PRESENT, INCLUDING THOSE NOT YET COLLECTED.
    `dns_records`, `ssl_certificate`, and `wordpress_fingerprint` are declared
    and default to empty. A rule written today against `context.dns_records`
    compiles and finds nothing; when the DNS module lands, the same rule starts
    finding things without editing this file or the rule.

    Declaring them now also stops each future module inventing its own name for
    the same thing.

FUTURE INTEGRATION
    The technology detection module fills `technologies`; the SSL/TLS scanner
    fills `ssl_certificate`; the WordPress detection module fills
    `wordpress_fingerprint`. None of them changes the rules already written.

    Named by module rather than by step number on purpose — step numbers drift
    as the plan is revised, and a docstring that cites one goes stale silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.scanners.context import ScanContext
from app.scanners.http.cookies import Cookie
from app.scanners.http.headers import Headers
from app.scanners.http.redirects import RedirectChain
from app.scanners.http.response import HTTPResponse


@dataclass(frozen=True, slots=True)
class RuleContext:
    """Everything a rule may read about one scan of one target.

    Built once per scan by the engine and shared by every rule. Frozen, so a
    rule cannot change what a later rule sees.
    """

    # ── Scan identity ─────────────────────────────────────────────────
    scan_id: UUID
    website_id: UUID
    target_url: str
    normalized_domain: str

    # ── The primary response ──────────────────────────────────────────
    #
    # THE HOMEPAGE RESPONSE, and the source of most header rules' evidence.
    # Optional because a scan of an unreachable target still runs its rules —
    # each one reports that it could not evaluate, rather than the scan
    # producing nothing at all.
    response: HTTPResponse | None = None

    # ── Convenience views ─────────────────────────────────────────────
    #
    # DERIVED FROM `response`, not independent. They exist because a header
    # rule reading `context.headers.get("strict-transport-security")` is
    # clearer than `context.response.headers.get(...)` guarded by a None check
    # in every rule.
    #
    # `Headers()` when there is no response, so a rule reads "absent" rather
    # than raising — which is the correct finding for an unreachable target
    # only if the rule ALSO checks `has_response`. See `can_evaluate`.
    headers: Headers = field(default_factory=Headers)
    cookies: tuple[Cookie, ...] = field(default_factory=tuple)
    redirect_chain: RedirectChain = field(default_factory=RedirectChain)
    html: str = ""

    # ── Collected by later steps ──────────────────────────────────────
    #
    # DECLARED NOW, EMPTY UNTIL THEIR MODULE LANDS. See the module docstring:
    # a rule written against these today compiles and finds nothing, and starts
    # working when the module arrives, with no edit to either.
    technologies: tuple[Any, ...] = field(default_factory=tuple)
    dns_records: dict[str, Any] = field(default_factory=dict)
    ssl_certificate: dict[str, Any] | None = None
    server_info: dict[str, Any] = field(default_factory=dict)
    wordpress_fingerprint: dict[str, Any] | None = None
    robots_txt: str | None = None

    # ── Collected artifacts ───────────────────────────────────────────
    #
    # Filled by `app.scanners.collectors`. `Any` rather than the concrete types
    # ON PURPOSE: the engine must not import the collector layer, or the
    # dependency between them inverts and `rule_engine` acquires a reason to
    # change when a collector does. A rule imports the concrete types itself.

    #: `ArtifactSet` — every probed path, whether or not the file was there.
    #:
    #: A rule MUST distinguish three states, which is why an artifact exists even
    #: for a 404: present, absent, and NOT PROBED. Treating "not probed" as
    #: "absent" turns an unspent request budget into a clean bill of health.
    artifacts: Any = None

    #: `SoftErrorBaseline` — how the target answers a path that cannot exist.
    #:
    #: Two rules read it directly (verbose errors, stack traces) and every file
    #: probe was already measured against it by the collector.
    error_baseline: Any = None

    #: `ServerProbe` — advertised HTTP methods, the opposite scheme's response,
    #: `robots.txt`, and any directory index found at a path the SITE referenced.
    #:
    #: A rule must distinguish "probed and absent" from "not probed": an
    #: `Allow` header that was never requested is not a server that allows nothing.
    #: `ServerProbe.options_probed` and its siblings exist for that.
    server_probe: Any = None

    #: `DNSSnapshot` — every DNS lookup the scan made, keyed by name and type.
    #:
    #: A rule MUST check `DNSLookup.conclusive` before reporting an absence. A DNS
    #: lookup has five outcomes and two of them mean "we do not know": a `SERVFAIL` for
    #: `_dmarc` looks exactly like "no DMARC record" to a rule that only checks whether
    #: the answer list is empty, and reporting a missing record because a resolver
    #: hiccuped is a false positive on a correctly configured domain.
    dns_snapshot: Any = None

    # ── Scan metadata ─────────────────────────────────────────────────
    scan_context: ScanContext | None = None
    evaluated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    # ── Guards ────────────────────────────────────────────────────────

    @property
    def has_response(self) -> bool:
        """Whether the target answered at all.

        A RULE MUST CHECK THIS BEFORE REPORTING AN ABSENCE. Reporting "missing
        HSTS header" for a site that never responded is a false positive of the
        worst kind: it names a real problem the user does not have, on evidence
        that does not exist.

        `can_evaluate` is the single check every rule should use.
        """
        return self.response is not None

    @property
    def is_https(self) -> bool:
        """Whether the FINAL response was served over HTTPS.

        Read from `final_url` rather than `target_url`, because a site
        registered as `http://` that redirects to `https://` is serving HTTPS —
        and HSTS rules apply to what was actually served, not to what was typed.
        """
        source = self.response.final_url if self.response else self.target_url
        return source.lower().startswith("https://")

    def can_evaluate(self) -> bool:
        """Whether a rule has enough to reach a verdict.

        THE ONE PRECONDITION EVERY RULE SHARES. §16 sets confidence to High
        only for a directly observed fact, and there is no observation without
        a response — so a rule that cannot evaluate returns a SKIPPED result
        rather than a passing or failing one.

        Skipping is not a gap in coverage; it is an honest statement that the
        check did not run, which `rules_skipped` on the Scan Session reports.
        """
        return self.has_response

    def header(self, name: str) -> str | None:
        """One header value, case-insensitively."""
        return self.headers.get(name)

    def has_header(self, name: str) -> bool:
        """Whether a header is present, EVEN IF EMPTY.

        Distinct from a truthy value on purpose: `X-Frame-Options:` with an
        empty value is present and useless, which is a different finding from
        absent and has a different remediation.
        """
        return self.headers.has(name)

    @classmethod
    def from_response(
        cls,
        *,
        scan_id: UUID,
        website_id: UUID,
        target_url: str,
        normalized_domain: str,
        response: HTTPResponse | None,
        scan_context: ScanContext | None = None,
        **extra: Any,
    ) -> RuleContext:
        """Build a context from a fetched response.

        The convenience views are populated HERE, once, rather than by each
        rule — so `headers` and `response.headers` cannot disagree.
        """
        return cls(
            scan_id=scan_id,
            website_id=website_id,
            target_url=target_url,
            normalized_domain=normalized_domain,
            response=response,
            headers=response.headers if response else Headers(),
            cookies=response.cookies if response else (),
            redirect_chain=response.redirect_chain if response else RedirectChain(),
            html=response.body if response else "",
            scan_context=scan_context,
            **extra,
        )


__all__ = ["RuleContext"]
