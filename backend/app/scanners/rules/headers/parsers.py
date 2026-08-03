"""Header value parsing, shared by the pack.

PURPOSE
    Turn raw header strings into structures a rule can reason about.

RESPONSIBILITIES
    Parsing only. Nothing here decides whether a value is acceptable — that is
    each rule's judgement, and keeping the two apart is what lets a parser be
    tested against real-world header strings without asserting on severities.

ARCHITECTURE DECISIONS
    EVERY FUNCTION HERE IS PURE AND TOTAL. No exceptions, no I/O, no `None`
    surprises: a malformed header returns an empty or default structure rather
    than raising.

    That is not defensive habit, it is a requirement. These parse strings a
    third party controls. A parser that raised on unexpected input would turn a
    site with an odd header into an ERROR result — the rule contributes nothing,
    the check silently stops working for that site, and the customer sees a scan
    that looks complete. RULE_ENGINE.md §9 says a rule should never throw; the
    only way to honour that is for its inputs never to throw either.

    SHARING PARSERS DOES NOT COUPLE RULES. §2: "Rules must never depend on other
    rules." A shared pure function is not a dependency between rules — HDR-002
    and HDR-007 both parse CSP, and neither can observe or affect the other.
    What §2 forbids is one rule needing another's VERDICT, which nothing here
    provides.

FUTURE INTEGRATION
    A CSP report-only rule, or a CSP nonce-quality rule, reuses `parse_csp`
    without changing it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.scanners.rules.headers import constants as c

#: `max-age` in an HSTS header. RFC 6797 §6.1.1 permits an optional quoted form.
_MAX_AGE = re.compile(r"\bmax-age\s*=\s*\"?(\d+)\"?", re.IGNORECASE)

#: A Permissions-Policy item: `feature=(allowlist)` or `feature=*`.
_PERMISSIONS_ITEM = re.compile(r"([a-z0-9-]+)\s*=\s*(\*|\(([^)]*)\)|[^,\s]+)", re.IGNORECASE)


# ══════════════════════════════════════════════════════════════════════
# HSTS
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class HSTSPolicy:
    """A parsed Strict-Transport-Security value — RFC 6797."""

    raw: str
    #: `None` when the directive is absent or unparseable.
    #:
    #: DISTINCT FROM ZERO. `max-age=0` is a valid instruction meaning "forget
    #: this host's HSTS entry", which a site uses deliberately when backing out
    #: of HTTPS. Collapsing the two would report an intentional rollback as a
    #: parse failure, and a parse failure as a rollback.
    max_age: int | None = None
    include_subdomains: bool = False
    preload: bool = False

    @property
    def is_effective(self) -> bool:
        """Whether a browser will remember anything from this header.

        `max-age=0` is present, valid, and grants no protection.
        """
        return self.max_age is not None and self.max_age > 0


def parse_hsts(value: str | None) -> HSTSPolicy | None:
    """Parse an HSTS value. `None` in, `None` out."""
    if value is None:
        return None
    match = _MAX_AGE.search(value)
    max_age: int | None = None
    if match:
        try:
            max_age = int(match.group(1))
        except ValueError:  # pragma: no cover - the regex only matches digits
            max_age = None
    lowered = value.lower()
    return HSTSPolicy(
        raw=value,
        max_age=max_age,
        include_subdomains="includesubdomains" in lowered,
        preload="preload" in lowered,
    )


# ══════════════════════════════════════════════════════════════════════
# Content-Security-Policy
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class CSPPolicy:
    """A parsed Content-Security-Policy value.

    Directive names are lowercased; source expressions keep their original case,
    because a nonce and a hash are case-sensitive base64 and evidence must quote
    what was actually sent.
    """

    raw: str
    directives: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def has(self, directive: str) -> bool:
        return directive.lower() in self.directives

    def sources(self, directive: str) -> tuple[str, ...]:
        return self.directives.get(directive.lower(), ())

    def effective_sources(self, directive: str) -> tuple[str, ...]:
        """Sources for a directive, falling back to `default-src`.

        CSP's fallback is what makes naive checks wrong: a policy of
        `default-src 'self'` DOES restrict scripts, so reporting a missing
        `script-src` on it would be a false positive. This models the fallback
        rather than pretending each directive stands alone.
        """
        if self.has(directive):
            return self.sources(directive)
        return self.sources(c.CSP_FETCH_FALLBACK)

    def is_neutralized(self, directive: str) -> bool:
        """Whether a nonce or hash makes `'unsafe-inline'` inert here.

        CSP Level 2+ browsers ignore `'unsafe-inline'` in a directive that also
        carries a nonce or a hash; sites keep it for older ones. Treating such a
        policy as weak is the most common false positive in CSP tooling, so this
        exists to prevent exactly that.
        """
        sources = self.effective_sources(directive)
        return any(
            source.startswith(c.CSP_NONCE_PREFIX) or source.startswith(c.CSP_HASH_PREFIXES)
            for source in sources
        )


def parse_csp(value: str | None) -> CSPPolicy | None:
    """Parse a CSP value into directives.

    A REPEATED DIRECTIVE KEEPS THE FIRST OCCURRENCE, which is what browsers do
    per CSP §8.1 — later duplicates are ignored. Keeping the last instead would
    have the scanner judge a policy no browser enforces.
    """
    if value is None:
        return None

    directives: dict[str, tuple[str, ...]] = {}
    for segment in value.split(";"):
        parts = segment.split()
        if not parts:
            continue
        name = parts[0].lower()
        if name in directives:
            continue
        directives[name] = tuple(parts[1:])

    return CSPPolicy(raw=value, directives=directives)


# ══════════════════════════════════════════════════════════════════════
# Permissions-Policy
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class PermissionsPolicy:
    """A parsed Permissions-Policy value — W3C Permissions Policy."""

    raw: str
    #: Feature name -> allowlist tokens. An empty tuple means `()`, which
    #: DISABLES the feature everywhere and is the strongest setting.
    features: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def is_restricted(self, feature: str) -> bool:
        """Whether the feature is denied or limited to this origin.

        A feature absent from the header is NOT restricted — the header only
        constrains what it names, and everything else keeps the browser default.
        That asymmetry is why HDR-006 (header missing entirely) and HDR-012
        (header present but permissive) are separate findings.
        """
        if feature not in self.features:
            return False
        allowlist = self.features[feature]
        if not allowlist:
            return True
        return c.PERMISSIONS_WILDCARD not in allowlist


def parse_permissions_policy(value: str | None) -> PermissionsPolicy | None:
    """Parse a Permissions-Policy value."""
    if value is None:
        return None

    features: dict[str, tuple[str, ...]] = {}
    for match in _PERMISSIONS_ITEM.finditer(value):
        name = match.group(1).lower()
        wildcard_or_group = match.group(2)
        inner = match.group(3)

        if wildcard_or_group == c.PERMISSIONS_WILDCARD:
            features[name] = (c.PERMISSIONS_WILDCARD,)
        elif inner is not None:
            features[name] = tuple(token for token in inner.split() if token)
        else:
            features[name] = (wildcard_or_group,)

    return PermissionsPolicy(raw=value, features=features)


# ══════════════════════════════════════════════════════════════════════
# Simple token headers
# ══════════════════════════════════════════════════════════════════════


def normalize_token(value: str | None) -> str:
    """Lowercase and strip a single-token header value.

    Used for X-Frame-Options, COOP, COEP, CORP and Referrer-Policy comparisons.
    Returns `""` for `None`, so a caller comparing against a value list does not
    need a separate None branch — the empty string matches nothing.
    """
    return value.strip().lower() if value else ""


def split_list(value: str | None) -> tuple[str, ...]:
    """Split a comma-separated header value into lowercased tokens.

    Referrer-Policy permits a comma-separated list where the LAST value the
    browser understands wins, which is how sites ship a fallback alongside a
    newer policy. A rule that read only the first token would judge the fallback.
    """
    if not value:
        return ()
    return tuple(token.strip().lower() for token in value.split(",") if token.strip())


__all__ = [
    "CSPPolicy",
    "HSTSPolicy",
    "PermissionsPolicy",
    "normalize_token",
    "parse_csp",
    "parse_hsts",
    "parse_permissions_policy",
    "split_list",
]
