"""Verification token generation and HTML token extraction.

PURPOSE
    Mint the ownership-proof token, and find it in a fetched page or file.

TOKEN DESIGN
    32 hex characters — 128 bits from the OS CSPRNG.

    WHY 128 BITS. The token is a bearer proof of domain ownership: anyone who
    can guess it can verify a website they do not own, and a verified website
    may be scanned (§8.1). Guessing must therefore be infeasible, and at 128
    bits it is — an attacker making a million attempts per second against one
    website is still at odds of roughly 1 in 10^25 after a year, and §8.6's
    20-attempt cap means they get twenty tries per token, not a million.

    WHY HEX RATHER THAN base64url. The token is typed into an HTML attribute
    and pasted into a text file by hand. `+`, `/`, and `=` invite quoting
    mistakes, and a user who mangles one gets `token_mismatch` for a reason
    they cannot see. Hex has one case and no punctuation.

    WHY NOT A JWT OR A SIGNED VALUE. A signed token would let the server avoid
    storing it. But the token is not a credential the server issues to itself —
    it is a nonce a THIRD PARTY publishes, and the check is "is this exact
    value present at that URL". Signing adds structure that no participant
    reads and lengthens a string a human has to copy.

SECURITY CONSIDERATIONS
    * `secrets`, never `random`. `random` is a Mersenne Twister whose future
      output is predictable from observed values, so one leaked token would
      expose every token issued near it.
    * Token comparison is constant-time. The check compares an attacker-
      influenceable page against a server secret, and although the timing
      channel here is weak, using the safe primitive costs nothing.
    * Extraction reads only the parsed DOM's meta tags — a token appearing in
      a comment, a script string, or body text does NOT verify. §8.3 requires
      it "inside the `<head>` of your homepage", and accepting it anywhere
      would let a site that merely QUOTES a token (a forum post, a paste site)
      verify a domain it does not control.

FUTURE EXTENSIBILITY
    DNS TXT verification (Phase 2, §8.2) reuses `generate_token` unchanged and
    adds a resolver-based check beside the two here. The token format is not
    method-specific, which is what makes that additive.
"""

from __future__ import annotations

import hmac
import re
import secrets

#: 16 bytes -> 32 hex characters. See TOKEN DESIGN above.
TOKEN_BYTES = 16

#: §8.3 — the meta tag name a site owner adds.
#:
#: DIVERGENCE FROM THE STEP 8 BRIEF, which proposed `inspectwp-verification`.
#: docs/04_API/websites.md §8.3 specifies `inspectwp-site-verification`, and
#: the documented value wins: the API SERVES the snippet to every client
#: (§8.3's `instructions`), so the name a user pastes and the name the checker
#: looks for come from the same constant either way — but only one of them
#: matches the published contract.
META_TAG_NAME = "inspectwp-site-verification"

#: §8.4 — "/.well-known/ is used because it is the standardized location for
#: this class of file and is unlikely to collide with site content."
#:
#: DIVERGENCE FROM THE STEP 8 BRIEF, which proposed a per-website filename at
#: the site root. A fixed well-known path is better on two counts: it cannot
#: collide with a real page, and it is the location RFC 8615 reserves for
#: exactly this. A root-level file named after the token would also leak the
#: token to anyone who could list the directory.
VERIFICATION_FILE_PATH = "/.well-known/inspectwp-verification.txt"

#: A valid token: exactly 32 lowercase hex characters.
_TOKEN_PATTERN = re.compile(r"^[0-9a-f]{32}$")


def generate_token() -> str:
    """Mint a cryptographically secure verification token.

    `secrets.token_hex` draws from the OS CSPRNG. See TOKEN DESIGN for why the
    length and alphabet are what they are.
    """
    return secrets.token_hex(TOKEN_BYTES)


def is_valid_token_format(token: str) -> bool:
    """Whether a string has the shape of a token.

    Used to reject a malformed stored value before it is compared, so a
    corrupted or hand-edited row fails closed rather than matching something
    unexpected.
    """
    return bool(_TOKEN_PATTERN.match(token or ""))


def tokens_match(expected: str, found: str) -> bool:
    """Constant-time token comparison.

    `hmac.compare_digest` rather than `==`. Python's string equality
    short-circuits on the first differing byte, so its timing reveals how many
    leading characters matched.

    The practical exposure is small — an attacker would need to control the
    page AND measure the server's response time across many attempts, and
    §8.6 caps attempts at 20 per token. It is used because reaching for the
    safe primitive costs nothing and removes the need to reason about it.
    """
    return hmac.compare_digest(expected.strip(), found.strip())


def extract_meta_token(html: str) -> str | None:
    """Find the verification token in a page's meta tags — §8.3.

    PARSED, NOT REGEX-MATCHED, and the difference is a correctness one rather
    than a style preference. A regex over raw HTML would match a token inside
    an HTML COMMENT, inside a `<script>` string, or in body text — so a site
    that merely QUOTES someone else's token (a forum thread, a paste, a
    documentation page showing the snippet) would verify a domain it does not
    control.

    `html.parser` is the standard library's, chosen over `lxml` so no compiled
    dependency is added and no external parser's quirks affect a security
    decision.

    ONLY `<meta>` ELEMENTS ARE CONSIDERED, and only their `content` attribute.
    The name match is case-insensitive because HTML attribute values are
    frequently typed by hand, and rejecting `InspectWP-Site-Verification` would
    produce a `token_not_found` the user cannot diagnose.

    THE SEARCH IS RESTRICTED TO `<head>`, which is not merely following §8.3's
    wording ("Add the following tag inside the <head> of your homepage").

    A `<meta>` tag rendered in the BODY is a real bypass on any site that
    displays user-generated content unescaped. Someone posts the verification
    snippet to a forum, a paste site, or a comment thread; the page renders it
    as an actual tag; and the attacker verifies ownership of a domain belonging
    to whoever runs that forum — which then permits scanning it (§8.1).

    Restricting to the head means the token has to be placed by someone who
    controls the site's TEMPLATE, which is what ownership actually means.

    When a document has no `<head>` element at all — a bare fragment, which
    some minimal servers return — meta tags outside any `<body>` are accepted,
    since there is no body/head distinction to respect and the UGC scenario
    cannot arise.
    """
    if not html:
        return None

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")

    head = soup.head
    if head is not None:
        candidates = head.find_all("meta")
    else:
        # No <head>: accept meta tags that are not inside a <body>.
        candidates = [tag for tag in soup.find_all("meta") if tag.find_parent("body") is None]

    for tag in candidates:
        name = tag.get("name") or tag.get("property") or ""
        if str(name).strip().lower() != META_TAG_NAME:
            continue
        content = tag.get("content")
        if content:
            return str(content).strip()

    return None


def extract_file_token(body: str) -> str | None:
    """Read the token from a verification file — §8.4.

    THE WHOLE BODY IS THE TOKEN, trimmed. §8.4: "The file must return HTTP 200
    with the exact content shown. Content-Type is not checked; a plain text
    file is recommended."

    Content-Type is deliberately not checked because a great many servers
    misreport it for `.txt`, and rejecting on that basis would fail
    verification for a file whose contents are perfectly correct.

    Only the FIRST LINE is taken, so a trailing newline added by an editor —
    which almost every editor adds — does not cause a mismatch. A file
    containing anything beyond the token on later lines still fails, since the
    comparison is exact.
    """
    if not body:
        return None
    first_line = body.strip().splitlines()[0] if body.strip() else ""
    return first_line.strip() or None


def meta_tag_snippet(token: str) -> str:
    """The exact tag a user pastes — §8.3's `instructions.snippet`.

    SERVED BY THE API rather than hardcoded in a client. §8.3: "Returning
    instructions from the API rather than hardcoding them in the frontend means
    the WordPress plugin, the CLI, and the web application all present
    identical guidance, and a change to the verification mechanism does not
    require a frontend release."
    """
    return f'<meta name="{META_TAG_NAME}" content="{token}" />'


__all__ = [
    "META_TAG_NAME",
    "TOKEN_BYTES",
    "VERIFICATION_FILE_PATH",
    "extract_file_token",
    "extract_meta_token",
    "generate_token",
    "is_valid_token_format",
    "meta_tag_snippet",
    "tokens_match",
]
