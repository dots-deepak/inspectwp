"""Cookie parsing and the `Cookie` evidence model.

PURPOSE
    Turn `Set-Cookie` headers into structured values a rule can examine.

RESPONSIBILITIES
    Parsing and representation ONLY. It judges nothing: whether a missing
    `Secure` flag is a finding is COK-001's decision, and this module must not
    pre-empt it.

WHY IT EXISTS
    Four of the eight rules in SCANNER_CATALOG.md's Cookie Security category
    read exactly these attributes — `Secure`, `HttpOnly`, `SameSite`, and the
    general configuration. Each rule parsing `Set-Cookie` itself would give
    four subtly different parsers, and the one that mishandled a quoted value
    or an unusual `Expires` format would produce a finding about a cookie that
    does not exist.

    Parsing is also genuinely awkward: `Expires` uses a date format with commas
    in it, which naive splitting on `;` then `,` gets wrong.

DETECTION-ADJACENT, NOT DETECTION
    `is_session_cookie` and `looks_like_auth_cookie` are OBSERVATIONS, not
    verdicts. A rule uses them to decide relevance — a missing `HttpOnly` on a
    session cookie is more serious than on an analytics cookie — but this
    module never decides that a cookie is wrong.

FUTURE MODULES THAT WILL USE IT
    Step 11 reads cookie NAMES to fingerprint platforms (`wordpress_logged_in`,
    `PHPSESSID`, `laravel_session`). Steps 16-17's COK rules read the flags.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import StrEnum

from app.scanners.http.headers import Headers


class SameSite(StrEnum):
    """`SameSite` values, plus the state where the attribute is absent.

    ABSENT IS A DISTINCT MEMBER, not `None`. Browsers now default an absent
    attribute to `Lax`, so a cookie without one BEHAVES as Lax while being
    configured as nothing — and COK-003 reports on the configuration, because
    the effective default varies by browser and version. Collapsing the two
    would make the rule unable to say what it needs to say.
    """

    STRICT = "Strict"
    LAX = "Lax"
    NONE = "None"
    ABSENT = "absent"


#: Cookie names that commonly carry a session or authentication credential.
#:
#: USED FOR RELEVANCE, NEVER FOR A VERDICT. A missing `HttpOnly` matters more
#: on a session cookie than on an analytics one, and a rule uses this to say so
#: — but a cookie not on this list is not thereby safe, and one on it is not
#: thereby a finding.
_AUTH_COOKIE_HINTS: frozenset[str] = frozenset(
    {
        "phpsessid",
        "jsessionid",
        "asp.net_sessionid",
        "connect.sid",
        "laravel_session",
        "_session_id",
        "sessionid",
        "session",
        "auth",
        "token",
        "sid",
    }
)

#: WordPress cookie prefixes — wp-login sets hashed suffixes, so a prefix match
#: is the only reliable form.
_WORDPRESS_COOKIE_PREFIXES: tuple[str, ...] = (
    "wordpress_logged_in_",
    "wordpress_sec_",
    "wp-settings-",
    "wp_woocommerce_session_",
    "comment_author_",
)

#: Splits attributes on `;` but NOT inside a quoted value.
_ATTRIBUTE_SPLIT = re.compile(r';(?=(?:[^"]*"[^"]*")*[^"]*$)')


@dataclass(slots=True)
class Cookie:
    """One cookie, as the server set it.

    EVERY FIELD IS AS RECEIVED. `domain` and `path` are not defaulted to the
    request's values when absent, because the ABSENCE is itself meaningful: a
    cookie without an explicit `Domain` is host-only, which is more restrictive
    than one scoped to a parent domain, and a rule examining scope needs to see
    the difference.
    """

    name: str
    value: str
    domain: str | None = None
    path: str | None = None
    secure: bool = False
    http_only: bool = False
    same_site: SameSite = SameSite.ABSENT
    expires: datetime | None = None
    max_age: int | None = None
    raw: str = field(default="", repr=False)

    @property
    def is_session_cookie(self) -> bool:
        """Whether the cookie expires when the browser closes.

        A cookie with neither `Expires` nor `Max-Age` is a session cookie. It
        is the more conservative configuration, so a rule reporting on
        persistence needs to distinguish it from one that survives a restart.
        """
        return self.expires is None and self.max_age is None

    @property
    def is_expired(self) -> bool:
        """Whether the cookie is already expired at parse time.

        A server sending an already-expired cookie is DELETING it — the
        standard way to clear one — so a rule must not report a missing
        `Secure` flag on a deletion.
        """
        if self.max_age is not None:
            return self.max_age <= 0
        return self.expires is not None and self.expires <= datetime.now(UTC)

    @property
    def looks_like_auth_cookie(self) -> bool:
        """Whether the NAME suggests a session or credential cookie.

        A HEURISTIC, and used only to weight relevance — see the module
        docstring. A rule must never treat this as proof.
        """
        lowered = self.name.lower()
        if lowered in _AUTH_COOKIE_HINTS:
            return True
        if any(lowered.startswith(prefix) for prefix in _WORDPRESS_COOKIE_PREFIXES):
            return True
        return any(hint in lowered for hint in ("session", "auth", "token", "login"))

    def to_evidence(self) -> dict[str, object]:
        """Evidence-safe representation.

        THE VALUE IS NEVER INCLUDED. A session cookie's value IS the
        credential: a finding that quoted it would put a live session token
        into the database, into a report, and into whatever the customer
        forwards that report to.

        Its LENGTH is included instead, which is what a rule commenting on
        entropy or truncation actually needs.
        """
        return {
            "name": self.name,
            "value_length": len(self.value),
            "domain": self.domain,
            "path": self.path,
            "secure": self.secure,
            "http_only": self.http_only,
            "same_site": self.same_site.value,
            "expires": self.expires.isoformat() if self.expires else None,
            "max_age": self.max_age,
            "is_session_cookie": self.is_session_cookie,
        }


def parse_set_cookie(header_value: str) -> Cookie | None:
    """Parse one `Set-Cookie` header. Returns None if unparseable.

    RETURNS None RATHER THAN RAISING. A malformed `Set-Cookie` is a server bug,
    not a scan failure — refusing to parse it must not fail the whole scan, and
    a rule reporting on the cookies it COULD read is more useful than no scan
    at all.

    SPLITTING IS QUOTE-AWARE. A value may legitimately contain a semicolon
    inside quotes, and naive splitting would truncate it — producing a rule
    verdict about a cookie whose attributes were mis-attributed.
    """
    if not header_value or "=" not in header_value:
        return None

    parts = [part.strip() for part in _ATTRIBUTE_SPLIT.split(header_value) if part.strip()]
    if not parts:
        return None

    name, _, value = parts[0].partition("=")
    name = name.strip()
    if not name:
        return None

    cookie = Cookie(name=name, value=value.strip().strip('"'), raw=header_value)

    for attribute in parts[1:]:
        key, _, raw_value = attribute.partition("=")
        key = key.strip().lower()
        raw_value = raw_value.strip()

        if key == "domain":
            # A leading dot is legacy syntax meaning "and subdomains"; RFC 6265
            # ignores it, so it is stripped for comparison while the raw header
            # is retained on the cookie.
            cookie.domain = raw_value.lstrip(".") or None
        elif key == "path":
            cookie.path = raw_value or None
        elif key == "secure":
            cookie.secure = True
        elif key == "httponly":
            cookie.http_only = True
        elif key == "samesite":
            cookie.same_site = _parse_same_site(raw_value)
        elif key == "max-age":
            cookie.max_age = _parse_int(raw_value)
        elif key == "expires":
            cookie.expires = _parse_expires(raw_value)

    return cookie


def parse_cookies(headers: Headers) -> list[Cookie]:
    """Parse every `Set-Cookie` in a response.

    USES `get_all`, which is why `Headers` supports repeated names at all. A
    response setting a session cookie and a CSRF cookie sends two headers, and
    a single-value read would examine one and silently ignore the other.
    """
    cookies: list[Cookie] = []
    for value in headers.get_all("set-cookie"):
        cookie = parse_set_cookie(value)
        if cookie is not None:
            cookies.append(cookie)
    return cookies


def _parse_same_site(value: str) -> SameSite:
    """Map a `SameSite` value, tolerating case.

    An unrecognised value returns ABSENT rather than raising: browsers ignore
    what they do not understand, so the EFFECTIVE state is the same as absent,
    and reporting the effective state is what a rule needs.
    """
    match value.strip().lower():
        case "strict":
            return SameSite.STRICT
        case "lax":
            return SameSite.LAX
        case "none":
            return SameSite.NONE
        case _:
            return SameSite.ABSENT


def _parse_int(value: str) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_expires(value: str) -> datetime | None:
    """Parse an `Expires` date, tolerating the formats servers actually send.

    RFC 6265 mandates one format and servers send several. `parsedate_to_datetime`
    handles the common ones; anything else returns None, which a rule reads as
    "no expiry stated" — the conservative interpretation, since it makes the
    cookie look like a session cookie rather than inventing a lifetime.
    """
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    # A naive datetime is assumed UTC: `Expires` is defined in GMT, and leaving
    # it naive would make every later comparison raise.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


__all__ = ["Cookie", "SameSite", "parse_cookies", "parse_set_cookie"]
