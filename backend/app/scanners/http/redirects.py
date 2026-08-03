"""Redirect chain capture and policy.

PURPOSE
    Record every hop a request took, and decide which hops may be followed.

RESPONSIBILITIES
    Chain representation and the follow/refuse decision. It performs no IO —
    the client asks it whether to continue.

WHY IT EXISTS
    The redirect chain is EVIDENCE in its own right. SCANNER_MODULES.md §18's
    redirect scanner reports on inconsistent configuration, and SSL-001 depends
    on knowing whether `http://` redirected to `https://` — a rule cannot
    answer either from a final response alone.

    It is also a SECURITY BOUNDARY. INPUT_VALIDATION.md §6.7: "Every hop
    re-validated through stages 1-3 — a redirect is a new target." A client
    that follows redirects internally validates nothing between them, which is
    why this package follows them by hand.

REGISTRABLE DOMAIN, DONE PROPERLY
    Step 8 approximated it as the last two labels, which treats
    `a.example.co.uk` and `b.example.co.uk` as different sites. `tldextract`
    uses the Public Suffix List, so the comparison is now exact — closing a
    carry-forward rather than living with the approximation.

FUTURE MODULES THAT WILL USE IT
    Step 12's HTTP scanner reports the chain. Step 13 checks for
    scheme downgrades. SRV-004 and INF-004 read intermediate statuses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import urljoin, urlsplit

import tldextract

#: A PSL extractor that NEVER fetches at scan time.
#:
#: `suffix_list_urls=()` disables the network refresh, so the bundled snapshot
#: is used. A scan must not depend on an outbound fetch to decide whether a
#: redirect is same-domain — that would add a failure mode to every scan and a
#: request to a third party that has nothing to do with the target.
_extract = tldextract.TLDExtract(suffix_list_urls=())

#: Statuses that are redirects — the Step 10 brief's list, plus 303.
#:
#: 303 is included because it IS a redirect and omitting it would leave the
#: client treating a `See Other` as a final response, recording a chain that
#: stops short of where the request actually went.
REDIRECT_STATUSES: frozenset[int] = frozenset({301, 302, 303, 307, 308})

#: INPUT_VALIDATION.md §6.7 — "Maximum 5 redirects".
#:
#: Wider than verification's 3 (websites.md §8.6) because a scan follows a
#: site's real canonicalisation chain — `http` to `https` to `www` to a
#: trailing slash is four hops on an ordinary, correctly configured site.
DEFAULT_MAX_REDIRECTS = 5


class RedirectDecision(StrEnum):
    """Why a hop was or was not followed. Recorded as evidence.

    A REFUSAL IS A RESULT, not an error. A rule reporting that a site redirects
    off-domain needs to know the scanner SAW that and declined, which is
    different from the scanner failing.
    """

    FOLLOW = "follow"
    STOP_MAX_REDIRECTS = "stop_max_redirects"
    STOP_CROSS_DOMAIN = "stop_cross_domain"
    STOP_SCHEME_DOWNGRADE = "stop_scheme_downgrade"
    STOP_BLOCKED_TARGET = "stop_blocked_target"
    STOP_LOOP = "stop_loop"


@dataclass(frozen=True, slots=True)
class Redirect:
    """One hop in a chain."""

    from_url: str
    to_url: str
    status_code: int
    decision: RedirectDecision

    @property
    def is_scheme_downgrade(self) -> bool:
        """https -> http.

        Reported even when followed, because it is a finding in its own right:
        a site that downgrades moves the user's session to cleartext.
        """
        return urlsplit(self.from_url).scheme == "https" and urlsplit(self.to_url).scheme == "http"

    @property
    def is_cross_domain(self) -> bool:
        return registrable_domain(self.from_url) != registrable_domain(self.to_url)

    def to_evidence(self) -> dict[str, object]:
        return {
            "from": self.from_url,
            "to": self.to_url,
            "status": self.status_code,
            "decision": self.decision.value,
            "scheme_downgrade": self.is_scheme_downgrade,
            "cross_domain": self.is_cross_domain,
        }


@dataclass(slots=True)
class RedirectChain:
    """Every hop a request took, in order."""

    hops: list[Redirect] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.hops)

    def __iter__(self):
        return iter(self.hops)

    @property
    def was_truncated(self) -> bool:
        """Whether the chain stopped for a reason other than reaching the end."""
        return bool(self.hops) and self.hops[-1].decision is not RedirectDecision.FOLLOW

    @property
    def has_scheme_downgrade(self) -> bool:
        return any(hop.is_scheme_downgrade for hop in self.hops)

    @property
    def crosses_domain(self) -> bool:
        return any(hop.is_cross_domain for hop in self.hops)

    @property
    def upgraded_to_https(self) -> bool:
        """Whether the chain moved from http to https.

        SSL-001 needs exactly this: a site registered as `http://` that
        redirects to `https://` is configured very differently from one that
        serves plaintext throughout, and the finding differs accordingly.
        """
        if not self.hops:
            return False
        return (
            urlsplit(self.hops[0].from_url).scheme == "http"
            and urlsplit(self.hops[-1].to_url).scheme == "https"
        )

    def to_evidence(self) -> list[dict[str, object]]:
        return [hop.to_evidence() for hop in self.hops]


def registrable_domain(url_or_host: str) -> str:
    """The registrable domain — `blog.example.co.uk` -> `example.co.uk`.

    USES THE PUBLIC SUFFIX LIST, which is the whole point. A two-label rule
    gets `.co.uk` wrong in both directions: it treats `example.co.uk` and
    `other.co.uk` as the same site (they are not), and `a.example.co.uk` and
    `b.example.co.uk` as different (they are the same registrable domain).

    The first of those errors is the dangerous one — it would let a redirect
    from one customer's `.co.uk` site to an unrelated one count as same-domain.
    """
    host = url_or_host
    if "://" in url_or_host:
        host = urlsplit(url_or_host).hostname or ""

    result = _extract(host)
    if result.suffix and result.domain:
        return f"{result.domain}.{result.suffix}".lower()
    # No recognised suffix — an internal name or a bare label. Returning the
    # host means the comparison is exact-match, which is the conservative
    # answer for something the PSL does not know.
    return host.lower()


def same_registrable_domain(first: str, second: str) -> bool:
    return registrable_domain(first) == registrable_domain(second)


def resolve_location(current_url: str, location: str) -> str:
    """Resolve a `Location` header against the current URL.

    `Location` may be relative, and RFC 9110 requires resolution against the
    request URI. Treating a relative value as absolute would produce a
    nonsensical target that then fails validation for the wrong reason.
    """
    return urljoin(current_url, location.strip())


def decide(
    *,
    from_url: str,
    to_url: str,
    hops_so_far: int,
    visited: set[str],
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    allow_cross_domain: bool = True,
    allow_scheme_downgrade: bool = False,
) -> RedirectDecision:
    """Whether a hop may be followed — INPUT_VALIDATION.md §6.7.

    THE DEFAULTS DIFFER FROM VERIFICATION'S, deliberately.

    `allow_cross_domain` DEFAULTS TO TRUE here and is FALSE for verification.
    The rules protect different things: verification must not follow a redirect
    off-domain because that would let an attacker prove ownership of a site
    they do not control (§6.7). A SCAN following the same redirect proves
    nothing and claims nothing — and refusing would mean failing to scan every
    site that canonicalises to a different registrable domain, which is a
    normal configuration.

    The chain still RECORDS the crossing, so a rule can report on it.

    `allow_scheme_downgrade` DEFAULTS TO FALSE in both. Following https -> http
    moves the request to cleartext, and a scanner should not be the thing that
    demonstrates it is willing to.

    A LOOP IS DETECTED BY URL, not only by count. A two-URL cycle would
    otherwise consume the whole budget before stopping, issuing five requests
    to make a determination the second one already supported.
    """
    if to_url in visited:
        return RedirectDecision.STOP_LOOP

    if hops_so_far >= max_redirects:
        return RedirectDecision.STOP_MAX_REDIRECTS

    from_scheme = urlsplit(from_url).scheme
    to_scheme = urlsplit(to_url).scheme
    if not allow_scheme_downgrade and from_scheme == "https" and to_scheme == "http":
        return RedirectDecision.STOP_SCHEME_DOWNGRADE

    if not allow_cross_domain and not same_registrable_domain(from_url, to_url):
        return RedirectDecision.STOP_CROSS_DOMAIN

    return RedirectDecision.FOLLOW


__all__ = [
    "DEFAULT_MAX_REDIRECTS",
    "REDIRECT_STATUSES",
    "Redirect",
    "RedirectChain",
    "RedirectDecision",
    "decide",
    "registrable_domain",
    "resolve_location",
    "same_registrable_domain",
]
