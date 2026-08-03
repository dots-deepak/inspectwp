"""Header names and the thresholds the pack judges against.

PURPOSE
    Put every literal a header rule compares against in one file, with the
    reasoning for the value beside it.

RESPONSIBILITIES
    Constants. No parsing, no detection.

WHY THIS FILE EXISTS
    Two reasons, and the second is the important one.

    A header name written as a literal in sixteen rules is sixteen chances to
    typo it, and a typo'd header name does not fail — it reads as "header
    absent", which is a FALSE POSITIVE reported at High confidence. Naming them
    once removes that failure mode entirely.

    More importantly, every threshold here is a JUDGEMENT, and a judgement in a
    security product needs its reasoning recorded next to it. `max-age=31536000`
    is not arbitrary and neither is the 86400 floor below which the pack calls
    HSTS weak. A reviewer who cannot see why a number was chosen cannot tell
    whether changing it is safe.

FUTURE INTEGRATION
    Thresholds a customer may eventually tune (the HSTS floor, say) become
    settings that DEFAULT to these values. The defaults stay here so a scan run
    with no configuration behaves the way this file documents.
"""

from __future__ import annotations

# ══════════════════════════════════════════════════════════════════════
# Header names
# ══════════════════════════════════════════════════════════════════════
#
# Lowercase because `Headers` is case-insensitive and lookups normalize anyway;
# written in canonical casing only where the value appears in evidence, which
# `Headers` preserves from the wire.

HSTS = "strict-transport-security"
CSP = "content-security-policy"
CSP_REPORT_ONLY = "content-security-policy-report-only"
X_FRAME_OPTIONS = "x-frame-options"
X_CONTENT_TYPE_OPTIONS = "x-content-type-options"
REFERRER_POLICY = "referrer-policy"
PERMISSIONS_POLICY = "permissions-policy"
FEATURE_POLICY = "feature-policy"
COOP = "cross-origin-opener-policy"
COEP = "cross-origin-embedder-policy"
CORP = "cross-origin-resource-policy"

ACCESS_CONTROL_ALLOW_ORIGIN = "access-control-allow-origin"
ACCESS_CONTROL_ALLOW_CREDENTIALS = "access-control-allow-credentials"
ACCESS_CONTROL_ALLOW_METHODS = "access-control-allow-methods"
ACCESS_CONTROL_ALLOW_HEADERS = "access-control-allow-headers"

X_XSS_PROTECTION = "x-xss-protection"
PUBLIC_KEY_PINS = "public-key-pins"
PUBLIC_KEY_PINS_REPORT_ONLY = "public-key-pins-report-only"
EXPECT_CT = "expect-ct"


# ══════════════════════════════════════════════════════════════════════
# HSTS thresholds — RFC 6797
# ══════════════════════════════════════════════════════════════════════

#: One year, in seconds. What the pack recommends and what preload requires.
#:
#: `hstspreload.org` refuses submissions below this, so it is the de facto
#: industry floor rather than an InspectWP opinion.
HSTS_RECOMMENDED_MAX_AGE = 31_536_000

#: One day. Below this the pack reports HSTS as weak rather than as present.
#:
#: The reasoning is about what HSTS is FOR. Its protection is that a browser
#: remembers to use HTTPS; a max-age shorter than a typical gap between visits
#: means the memory has expired before the user returns, so the header is
#: present and doing nothing. A day is the point at which that becomes true for
#: an ordinary visitor pattern.
#:
#: Chosen as the FLOOR rather than the target on purpose: a site midway through
#: the gradual rollout KB-HDR-001 recommends is at 300 or 3600 deliberately, and
#: flagging it at High severity would punish correct process. It is reported,
#: because a rollout that stalled looks identical from outside.
HSTS_MINIMUM_MAX_AGE = 86_400


# ══════════════════════════════════════════════════════════════════════
# Content-Security-Policy
# ══════════════════════════════════════════════════════════════════════

#: Directives whose absence leaves a real gap.
#:
#: `default-src` covers most fetch directives, so a policy with it is not
#: missing `script-src` in the dangerous sense. `frame-ancestors` and
#: `base-uri` are NOT covered by `default-src` — a policy can look complete and
#: still permit framing and base-tag injection, which is exactly the case worth
#: reporting.
CSP_FETCH_FALLBACK = "default-src"
CSP_REQUIRED_DIRECTIVES = ("frame-ancestors", "base-uri")

#: Source expressions that defeat the policy they appear in.
#:
#: `unsafe-inline` in `script-src` re-permits exactly the injection CSP exists
#: to stop. `unsafe-eval` re-permits string-to-code. A bare `*` permits any
#: origin. `data:` in `script-src` allows a script to be carried in its own URL.
CSP_DANGEROUS_SOURCES = ("'unsafe-inline'", "'unsafe-eval'", "*", "data:")

#: Directives where a dangerous source actually matters.
#:
#: `'unsafe-inline'` in `style-src` is a real weakening but a much smaller one —
#: it enables CSS-based exfiltration, not script execution. Scoping the check
#: keeps HDR-007 from firing at Medium on every site that has a styled button.
CSP_SCRIPT_DIRECTIVES = ("script-src", "script-src-elem", "default-src")

#: A nonce or hash makes `'unsafe-inline'` inert in modern browsers.
#:
#: CSP Level 2 and later ignore `'unsafe-inline'` when a nonce or hash is
#: present in the same directive; it is kept for old browsers on purpose. A rule
#: that flagged it anyway would be reporting a correctly configured policy as
#: weak, which is the single most common false positive in CSP tooling.
CSP_NONCE_PREFIX = "'nonce-"
CSP_HASH_PREFIXES = ("'sha256-", "'sha384-", "'sha512-")


# ══════════════════════════════════════════════════════════════════════
# X-Frame-Options — RFC 7034
# ══════════════════════════════════════════════════════════════════════

XFO_DENY = "deny"
XFO_SAMEORIGIN = "sameorigin"

#: Values that are safe on their own.
XFO_STRONG_VALUES = (XFO_DENY, XFO_SAMEORIGIN)

#: `ALLOW-FROM` was removed from the spec and is ignored by every current
#: browser, so a site relying on it has NO framing protection while appearing to
#: have configured some. That is worse than absence, because it looks handled.
XFO_ALLOW_FROM = "allow-from"


# ══════════════════════════════════════════════════════════════════════
# Referrer-Policy
# ══════════════════════════════════════════════════════════════════════

#: Policies that do not leak a path or query across origins.
REFERRER_POLICY_STRONG = (
    "no-referrer",
    "same-origin",
    "strict-origin",
    "strict-origin-when-cross-origin",
    "no-referrer-when-downgrade",
    "origin",
    "origin-when-cross-origin",
)

#: Policies that send the full URL to a third party.
#:
#: `unsafe-url` does so always. An EMPTY policy is equivalent to absent, and the
#: bare `""` value appears in the wild from misconfigured templates.
REFERRER_POLICY_WEAK = ("unsafe-url", "")


# ══════════════════════════════════════════════════════════════════════
# Permissions-Policy
# ══════════════════════════════════════════════════════════════════════

#: Features whose unrestricted availability is worth reporting.
#:
#: Restricted to the three that reach hardware a user would object to sharing.
#: A longer list produces a longer finding without making the site safer, and
#: HDR-012 is Low severity precisely because the header is defence in depth.
PERMISSIONS_SENSITIVE_FEATURES = ("camera", "microphone", "geolocation")

#: An allowlist of `*` grants the feature to every embedded frame, including
#: third-party ones, which is what the header exists to prevent.
PERMISSIONS_WILDCARD = "*"


# ══════════════════════════════════════════════════════════════════════
# Cross-Origin isolation
# ══════════════════════════════════════════════════════════════════════

COOP_STRONG_VALUES = ("same-origin", "same-origin-allow-popups")
COEP_STRONG_VALUES = ("require-corp", "credentialless")
CORP_STRONG_VALUES = ("same-origin", "same-site")


# ══════════════════════════════════════════════════════════════════════
# CORS
# ══════════════════════════════════════════════════════════════════════

CORS_WILDCARD = "*"

#: Origin values that reflect back whatever was asked for.
#:
#: `null` is the origin a sandboxed iframe or a `file://` document sends, and
#: allowing it with credentials is trivially forgeable by any attacker page.
CORS_NULL_ORIGIN = "null"


# ══════════════════════════════════════════════════════════════════════
# Deprecated headers — HDR-016
# ══════════════════════════════════════════════════════════════════════

#: Headers that no longer do what their presence implies, with why.
#:
#: Reported at Low, informationally. None of these makes a site less safe by
#: being present — the finding is that someone believes they are protected by a
#: mechanism that no longer exists, and will not add the header that replaced it.
DEPRECATED_HEADERS: dict[str, str] = {
    X_XSS_PROTECTION: (
        "The XSS Auditor was removed from Chrome 78 and Edge, and was never "
        "implemented by Firefox. It is ignored, and `mode=block` was itself a "
        "source of information-disclosure side channels. Content-Security-Policy "
        "is the replacement."
    ),
    PUBLIC_KEY_PINS: (
        "HPKP was removed from Chrome 72 and is ignored by every current "
        "browser. It was withdrawn because a pinning mistake bricked a domain "
        "for the pin lifetime with no recovery path. Certificate Transparency "
        "and CAA records replaced it."
    ),
    PUBLIC_KEY_PINS_REPORT_ONLY: (
        "Report-only variant of a mechanism no browser still implements, so no "
        "reports are generated and the absence of reports reads as success."
    ),
    EXPECT_CT: (
        "Chrome enforces Certificate Transparency unconditionally since 2018 "
        "and removed Expect-CT support in version 107. The header is now inert."
    ),
}


__all__ = [
    "ACCESS_CONTROL_ALLOW_CREDENTIALS",
    "ACCESS_CONTROL_ALLOW_HEADERS",
    "ACCESS_CONTROL_ALLOW_METHODS",
    "ACCESS_CONTROL_ALLOW_ORIGIN",
    "COEP",
    "COEP_STRONG_VALUES",
    "COOP",
    "COOP_STRONG_VALUES",
    "CORP",
    "CORP_STRONG_VALUES",
    "CORS_NULL_ORIGIN",
    "CORS_WILDCARD",
    "CSP",
    "CSP_DANGEROUS_SOURCES",
    "CSP_FETCH_FALLBACK",
    "CSP_HASH_PREFIXES",
    "CSP_NONCE_PREFIX",
    "CSP_REPORT_ONLY",
    "CSP_REQUIRED_DIRECTIVES",
    "CSP_SCRIPT_DIRECTIVES",
    "DEPRECATED_HEADERS",
    "EXPECT_CT",
    "FEATURE_POLICY",
    "HSTS",
    "HSTS_MINIMUM_MAX_AGE",
    "HSTS_RECOMMENDED_MAX_AGE",
    "PERMISSIONS_POLICY",
    "PERMISSIONS_SENSITIVE_FEATURES",
    "PERMISSIONS_WILDCARD",
    "PUBLIC_KEY_PINS",
    "PUBLIC_KEY_PINS_REPORT_ONLY",
    "REFERRER_POLICY",
    "REFERRER_POLICY_STRONG",
    "REFERRER_POLICY_WEAK",
    "XFO_ALLOW_FROM",
    "XFO_DENY",
    "XFO_SAMEORIGIN",
    "XFO_STRONG_VALUES",
    "X_CONTENT_TYPE_OPTIONS",
    "X_FRAME_OPTIONS",
    "X_XSS_PROTECTION",
]
