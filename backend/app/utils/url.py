"""URL normalization and SSRF validation.

PURPOSE
    Turn user input into a stable website identity, and refuse any target that
    would make InspectWP a server-side request forgery proxy.

RESPONSIBILITIES
    Parsing, normalization, syntactic validation, and destination checking.
    It performs DNS resolution only when a resolver is supplied, which keeps
    the pure logic testable without a network.

ARCHITECTURE DECISIONS
    * NORMALIZE, THEN COMPARE. INPUT_VALIDATION.md §6.9: "Every one of these
      bypasses works by presenting a value the validator and the HTTP client
      interpret differently. Using the standard library's address parser —
      which produces the same canonical form the network stack will use —
      eliminates the class rather than enumerating it."
    * Scheme is an ALLOW-LIST, not a denylist (§6.3). A denylist misses
      `file:`, `gopher:`, `dict:`, `jar:`, and whatever the HTTP library
      supports next.
    * The resolver is INJECTED so tests exercise the blocking logic
      deterministically, without DNS and without the flakiness of relying on a
      real record.

VALIDATION RULES
    Implements docs/04_API/websites.md §6.3's rejected classes and
    docs/08_SECURITY/INPUT_VALIDATION.md §6.3-§6.9's stages 1, 2, and 3.

SECURITY CONSIDERATIONS
    THIS MODULE IS A SECURITY CONTROL, NOT INPUT HYGIENE. websites.md §18:
    "Syntactic rules reject unsupported schemes, private ranges, and cloud
    metadata endpoints; DNS resolution rejects public hostnames that resolve
    into private space... Together these are what prevent a passive scanner
    from becoming a server-side request forgery proxy."

    §17 of that document names the DNS-based blocking test as one of two that
    "must fail the build if broken".

    The resolved address is NEVER returned to the caller (§6.5, and
    API_SECURITY.md §10.5) — doing so would make registration a DNS oracle
    that reports internal addresses.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit

#: §6.3 — 2048 characters.
MAX_URL_LENGTH = 2048

#: §6.3 — an ALLOW-LIST. See the module docstring.
ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})

#: Default ports, dropped during normalization (§6.1).
DEFAULT_PORTS: dict[str, int] = {"http": 80, "https": 443}

#: docs/04_API/websites.md §6.3 rejects "Non-standard port | `:8080`, `:3000`".
#:
#: DELIBERATELY STRICTER THAN INPUT_VALIDATION.md §6.3, which permits 8000-9000
#: for development and staging servers. The two documents disagree, and the
#: resource-specific rule wins for website registration: a monitored production
#: website is served on a default port, and permitting a wider range here
#: widens the port-scanning surface §6.3 of the security document is itself
#: trying to bound. The wider range remains available to other entry points
#: through `allowed_ports`.
DEFAULT_ALLOWED_PORTS: frozenset[int] = frozenset({80, 443})

#: §6.1 — dropped so `/index.php` and `/` are one identity.
DEFAULT_DOCUMENTS: frozenset[str] = frozenset(
    {"index.php", "index.html", "index.htm", "default.aspx", "default.asp", "index.jsp"}
)

#: §6.3 — reserved TLDs. RFC 2606 and RFC 6761 guarantee these never resolve
#: publicly, so a website using one is either a private host or a typo.
RESERVED_TLDS: frozenset[str] = frozenset(
    {"local", "internal", "test", "invalid", "example", "localhost", "onion", "home", "lan"}
)

#: INPUT_VALIDATION.md §6.4 — denied by NAME, before any resolution.
#:
#: The platform's own service names are included because they resolve inside
#: the container network: "Without denying them, a user could register
#: `http://redis:6379/` and have the scanner speak to the platform's own
#: datastore."
DENIED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "metadata.google.internal",
        "metadata",
        "instance-data",
        # docs/10_DEPLOYMENT/DOCKER_COMPOSE.md service names.
        "postgres",
        "redis",
        "backend",
        "frontend",
        "nginx",
        "worker",
        "beat",
    }
)

#: §6.4 — cloud metadata, named separately from link-local on purpose:
#: "It is the single highest-value SSRF target in a cloud deployment — it
#: returns IAM credentials — and naming it separately means a change to the
#: link-local rule cannot accidentally expose it."
CLOUD_METADATA_ADDRESSES: frozenset[str] = frozenset({"169.254.169.254", "fd00:ec2::254"})

#: Control characters and whitespace anywhere in a URL (§6.3).
_CONTROL_CHARS = re.compile(r"[\x00-\x20\x7f-\x9f]")

#: A hostname label: alphanumeric and hyphens, not starting or ending with one.
_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


class UrlRejection(StrEnum):
    """Field codes from docs/04_API/websites.md §6.3.

    The exact strings the API returns, so a client can branch on them without
    parsing prose.
    """

    INVALID_URL = "invalid_url"
    INVALID_URL_SCHEME = "invalid_url_scheme"
    BLOCKED_URL_TARGET = "blocked_url_target"
    DNS_RESOLUTION_FAILED = "dns_resolution_failed"
    TOO_LONG = "too_long"


class UrlValidationError(ValueError):
    """A URL failed validation, carrying its documented field code.

    THE MESSAGE EXPLAINS THE CONSTRAINT rather than merely refusing. §6.6: "a
    user registering a staging site on a private network needs to understand
    that no configuration will make it scannable — passive URL-based scanning
    requires public reachability."
    """

    def __init__(self, code: UrlRejection, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class NormalizedUrl:
    """The result of normalizing a URL — websites.md §3.1, §6.1."""

    primary_url: str
    display_url: str
    normalized_domain: str
    scheme: str
    host: str


class Resolver(Protocol):
    """DNS resolution, injected so the logic is testable without a network.

    Returns every address for a hostname. §6.5 requires BOTH A and AAAA
    records: "An IPv6-only path would otherwise bypass the check."
    """

    def __call__(self, hostname: str) -> list[str]: ...


# ── Normalization ─────────────────────────────────────────────────────


def _strip_default_document(path: str) -> str:
    """Drop a trailing default document — §6.1.

    `https://example.com/index.php` and `https://example.com/` are the same
    site. Keeping both would create two records, two scan histories, and two
    security scores for one asset.
    """
    if not path or path == "/":
        return ""
    segments = path.split("/")
    if segments[-1].lower() in DEFAULT_DOCUMENTS:
        segments = segments[:-1]
        return "/".join(segments).rstrip("/")
    return path.rstrip("/")


def _punycode(host: str) -> str:
    """Convert an internationalized host to its ASCII form — §6.1.

    CONVERTED BEFORE VALIDATION, NOT AFTER. INPUT_VALIDATION.md §6.3:
    "Punycode conversion can produce a different host than the visual form
    suggests, so validation must run against the converted value. Validating
    before conversion checks a string that is not the one that will be
    resolved."

    That is also the defence against homograph confusables — `аpple.com` with
    a Cyrillic `а` becomes `xn--pple-43d.com`, visibly different from
    `apple.com`.
    """
    try:
        return host.encode("idna").decode("ascii")
    except (UnicodeError, UnicodeDecodeError) as exc:
        raise UrlValidationError(
            UrlRejection.INVALID_URL,
            "The hostname contains characters that are not a valid domain name.",
        ) from exc


def normalize_url(raw: str) -> NormalizedUrl:
    """Apply the §6.1 pipeline. Raises `UrlValidationError` on a bad URL.

    IDEMPOTENT — §17 requires "Normalizing a normalized URL is a no-op",
    because normalization runs at registration and could run again in a
    migration or a repair script.

    THREE DECISIONS FROM §6.2 THAT LOOK LIKE OVERSIGHTS AND ARE NOT:

    `www` IS PRESERVED. `example.com` and `www.example.com` stay distinct.
    "They can legitimately serve different content, present different
    certificates, and carry different security headers — collapsing them would
    produce findings attributed to a host that was never scanned."

    THE SCHEME IS NOT UPGRADED TO HTTPS. A site registered as `http://` stays
    `http://`, "because SSL-001 HTTPS Not Enabled is a Critical finding.
    Silently upgrading the scheme at registration would suppress the single
    most important finding the scanner produces."

    THE QUERY STRING IS DROPPED. "A query string identifies a page, not a
    site." Retaining tracking parameters would create separate records for one
    asset.
    """
    if raw is None:
        raise UrlValidationError(UrlRejection.INVALID_URL, "A URL is required.")

    candidate = raw.strip()
    display_url = candidate

    if not candidate:
        raise UrlValidationError(UrlRejection.INVALID_URL, "A URL is required.")

    if len(candidate) > MAX_URL_LENGTH:
        raise UrlValidationError(
            UrlRejection.TOO_LONG,
            f"A URL may be at most {MAX_URL_LENGTH} characters.",
        )

    # §6.3 — control characters. Checked before parsing, because a newline in
    # a URL is a request-splitting primitive that some parsers tolerate.
    if _CONTROL_CHARS.search(candidate):
        raise UrlValidationError(UrlRejection.INVALID_URL, "The URL contains invalid characters.")

    try:
        parts = urlsplit(candidate)
    except ValueError as exc:
        raise UrlValidationError(UrlRejection.INVALID_URL, "The URL could not be parsed.") from exc

    scheme = parts.scheme.lower()
    if not scheme:
        raise UrlValidationError(
            UrlRejection.INVALID_URL_SCHEME,
            "The URL must begin with http:// or https://.",
        )
    if scheme not in ALLOWED_SCHEMES:
        raise UrlValidationError(
            UrlRejection.INVALID_URL_SCHEME,
            f"The scheme '{scheme}' is not supported. Only http and https can be scanned.",
        )

    # §6.3 — userinfo is REJECTED, not stripped. INPUT_VALIDATION.md §6.3:
    # "`https://expected.example@attacker.example/` is read by humans as
    # pointing at expected.example and by parsers as pointing at
    # attacker.example. Rejecting removes the ambiguity entirely; stripping
    # silently changes the target the user asked for."
    if parts.username is not None or parts.password is not None or "@" in (parts.netloc or ""):
        raise UrlValidationError(
            UrlRejection.INVALID_URL,
            "A URL must not contain embedded credentials.",
        )

    try:
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError as exc:
        # `urlsplit` defers port parsing; a non-numeric port raises here.
        raise UrlValidationError(UrlRejection.INVALID_URL, "The URL has an invalid port.") from exc

    if not host:
        raise UrlValidationError(UrlRejection.INVALID_URL, "The URL must include a hostname.")

    # §6.9 — "Trailing dot — `http://localhost./` — stripped before
    # resolution." A trailing dot is a valid FQDN terminator that string
    # comparison against a denylist would miss.
    host = host.rstrip(".")
    host = _punycode(host)

    if port is not None and port not in DEFAULT_ALLOWED_PORTS:
        raise UrlValidationError(
            UrlRejection.INVALID_URL,
            "Only the default ports 80 and 443 are supported.",
        )

    # §6.1 — drop the default port, the fragment, and the query.
    path = _strip_default_document(parts.path or "")
    primary_url = urlunsplit((scheme, host, path, "", ""))

    return NormalizedUrl(
        primary_url=primary_url,
        display_url=display_url,
        normalized_domain=host,
        scheme=scheme,
        host=host,
    )


# ── Destination checking ──────────────────────────────────────────────


def _parse_relaxed_ipv4(value: str) -> ipaddress.IPv4Address | None:
    """Parse the `inet_aton` forms Python's `ipaddress` deliberately refuses.

    THIS EXISTS BECAUSE THE VALIDATOR AND THE NETWORK STACK DISAGREE, which is
    the exact shape of every bypass in INPUT_VALIDATION.md §6.9.

    `ipaddress.ip_address()` is strict — it accepts only dotted-quad — so it
    raises `ValueError` for all of these:

        2130706433      decimal
        0x7f000001      hexadecimal
        0177.0.0.1      octal
        127.1           partial

    The OS resolver, `inet_aton`, and most HTTP clients accept every one and
    reach `127.0.0.1`. A validator that treats them as ordinary hostnames
    passes them through to a client that treats them as loopback.

    `inet_aton` accepts one to four parts; the LAST part absorbs all remaining
    octets, so `127.1` is `127.0.0.1` and `127.256` is invalid. Each part may
    be decimal, octal with a leading zero, or hex with a `0x` prefix.

    Returns None when the value is not one of these forms, so an ordinary
    hostname is unaffected.
    """
    parts = value.split(".")
    if not 1 <= len(parts) <= 4:
        return None

    numbers: list[int] = []
    for part in parts:
        if not part:
            return None
        try:
            if part.lower().startswith("0x"):
                numbers.append(int(part, 16))
            elif part.startswith("0") and len(part) > 1:
                numbers.append(int(part, 8))
            else:
                # Reject a part that is not purely numeric, so a real hostname
                # label like `example` never reaches `int()`.
                if not part.isdigit():
                    return None
                numbers.append(int(part, 10))
        except ValueError:
            return None

    # Every part except the last is a single octet; the last absorbs the rest.
    if any(n < 0 or n > 255 for n in numbers[:-1]):
        return None

    remaining_octets = 4 - (len(numbers) - 1)
    if numbers[-1] < 0 or numbers[-1] >= (1 << (8 * remaining_octets)):
        return None

    packed = 0
    for number in numbers[:-1]:
        packed = (packed << 8) | number
    packed = (packed << (8 * remaining_octets)) | numbers[-1]

    try:
        return ipaddress.IPv4Address(packed)
    except (ipaddress.AddressValueError, ValueError):
        return None


def _canonical_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Reduce a string to the address it denotes, or return None.

    THE "NORMALIZE, THEN COMPARE" RULE (§6.9) implemented literally. Every
    encoding bypass works by presenting a value the validator and the HTTP
    client interpret differently, so the fix is to compare the CANONICAL form
    both would ultimately use.

    IPv4-MAPPED IPv6 IS UNWRAPPED (§6.8). `::ffff:7f00:1` IS `127.0.0.1`, and
    "a validator checking IPv4 ranges against an IPv6 address string finds no
    match and permits it. This is the kind of bypass that is obvious once known
    and absent from most implementations."

    Bracketed IPv6 (`[::1]`) is unwrapped too — `urlsplit().hostname` strips
    the brackets, but this function is also called on raw values.
    """
    candidate = value.strip().strip("[]")

    try:
        address: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.ip_address(candidate)
    except ValueError:
        relaxed = _parse_relaxed_ipv4(candidate)
        if relaxed is None:
            return None
        address = relaxed

    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def is_blocked_address(value: str) -> bool:
    """Whether an address falls in denied space — INPUT_VALIDATION.md §6.4.

    RELIES ON THE STANDARD LIBRARY'S CLASSIFICATION rather than a hand-written
    CIDR list. `is_private` covers RFC 1918, loopback, link-local, unique-local
    IPv6, and the unspecified address; `is_reserved` and `is_multicast` cover
    the rest. A hand-maintained list would omit whatever was overlooked, and
    the omission would be silent.

    Carrier-grade NAT (`100.64.0.0/10`) is added explicitly because Python
    does NOT classify it as private, and §6.4 lists it.
    """
    address = _canonical_address(value)
    if address is None:
        return False

    if str(address) in CLOUD_METADATA_ADDRESSES:
        return True

    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        return True

    # Not covered by `is_private` in Python's classification.
    if isinstance(address, ipaddress.IPv4Address):
        if address in ipaddress.ip_network("100.64.0.0/10"):
            return True
        if address in ipaddress.ip_network("240.0.0.0/4"):
            return True

    return False


def _validate_hostname(host: str) -> None:
    """Syntactic hostname checks — §6.3's rejected classes.

    A BARE IP ADDRESS IS REJECTED even when public. websites.md §6.3 lists
    `https://203.0.113.10` under `invalid_url`, and the reason is ownership
    rather than SSRF: verification (§8) proves control of a DOMAIN, and there
    is no way to prove control of a bare address. Registering one would create
    a website that can never become scannable.
    """
    if _canonical_address(host) is not None:
        raise UrlValidationError(
            UrlRejection.INVALID_URL,
            "Enter a domain name rather than an IP address. "
            "Ownership of a website is verified against its domain.",
        )

    if host in DENIED_HOSTNAMES:
        raise UrlValidationError(
            UrlRejection.BLOCKED_URL_TARGET,
            "This host is not publicly reachable and cannot be scanned. "
            "InspectWP only scans publicly accessible websites.",
        )

    labels = host.split(".")
    if len(labels) < 2:
        raise UrlValidationError(
            UrlRejection.INVALID_URL,
            "Enter a full domain name, for example https://example.com.",
        )

    for label in labels:
        if not _LABEL.match(label):
            raise UrlValidationError(
                UrlRejection.INVALID_URL, "The hostname is not a valid domain name."
            )

    if labels[-1] in RESERVED_TLDS:
        raise UrlValidationError(
            UrlRejection.BLOCKED_URL_TARGET,
            f"'.{labels[-1]}' is a reserved domain suffix that cannot resolve publicly. "
            "InspectWP only scans publicly accessible websites.",
        )

    # `*.localhost` — RFC 6761 reserves the whole subtree.
    if host.endswith(".localhost"):
        raise UrlValidationError(
            UrlRejection.BLOCKED_URL_TARGET,
            "This host is not publicly reachable and cannot be scanned.",
        )


def validate_target(normalized: NormalizedUrl, *, resolver: Resolver | None = None) -> None:
    """Run stages 1-3 against a normalized URL. Raises on rejection.

    STAGE 3 IS THE ONE THAT MATTERS MOST, and it is the reason `resolver` is a
    parameter rather than a hardcoded call. §6.5: "The stage that catches the
    attack a syntactic check cannot see."

        internal.attacker.example       public name, valid syntax
              -> resolves to 10.0.0.5
              -> rejected

    EVERY RESOLVED ADDRESS IS CHECKED, not the first. §6.5: "return one public
    and one private address and hope the validator samples the public one while
    the HTTP client picks the private one."

    RESOLUTION FAILURE REJECTS. An unresolvable target cannot be scanned
    anyway, so accepting it would create a website permanently stuck at
    registration.

    THE RESOLVED ADDRESS NEVER REACHES THE CALLER. §6.5 and API_SECURITY.md
    §10.5 — returning it would turn registration into a DNS oracle that maps a
    victim's internal network.

    Passing `resolver=None` SKIPS STAGE 3. That is correct for a unit test of
    syntactic rules and for a re-normalization pass over already-accepted
    data; it is NOT correct at registration, and `WebsiteService` always
    supplies one.
    """
    _validate_hostname(normalized.host)

    if resolver is None:
        return

    try:
        addresses = resolver(normalized.host)
    except Exception as exc:
        raise UrlValidationError(
            UrlRejection.DNS_RESOLUTION_FAILED,
            "This hostname could not be resolved. Check the domain name and its DNS records.",
        ) from exc

    if not addresses:
        raise UrlValidationError(
            UrlRejection.DNS_RESOLUTION_FAILED,
            "This hostname could not be resolved. Check the domain name and its DNS records.",
        )

    for address in addresses:
        if is_blocked_address(address):
            # The offending ADDRESS is deliberately absent from the message.
            raise UrlValidationError(
                UrlRejection.BLOCKED_URL_TARGET,
                "This host resolves to a private network address and cannot be scanned. "
                "InspectWP only scans publicly accessible websites.",
            )


def system_resolver(hostname: str) -> list[str]:
    """Resolve A and AAAA records through the operating system.

    `AF_UNSPEC` requests BOTH families in one call (§6.5: "An IPv6-only path
    would otherwise bypass the check").

    BLOCKING, and called from async code. `WebsiteService` runs it in a thread
    so a slow or unresponsive DNS server cannot stall the event loop — a
    hostile registrant controls their own nameserver and can make it hang.
    """
    import socket

    infos = socket.getaddrinfo(hostname, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


# ── Slug ──────────────────────────────────────────────────────────────

#: §7 — reserved slugs for websites, verbatim.
RESERVED_WEBSITE_SLUGS: frozenset[str] = frozenset(
    {
        "new",
        "verify",
        "verification",
        "scan",
        "scans",
        "findings",
        "reports",
        "overview",
        "archive",
        "restore",
        "settings",
    }
)


def domain_to_slug(normalized_domain: str) -> str:
    """Derive a slug from a domain — §7.

        blog.example.co.uk  ->  blog-example-co-uk

    A DIFFERENT DERIVATION FROM PROJECTS, deliberately. A project slug comes
    from a free-text name and needs the full normalization pipeline; a domain
    is already lowercase ASCII with a restricted character set, so replacing
    dots is the whole transformation.
    """
    return normalized_domain.replace(".", "-").strip("-")


__all__ = [
    "ALLOWED_SCHEMES",
    "CLOUD_METADATA_ADDRESSES",
    "DEFAULT_ALLOWED_PORTS",
    "DENIED_HOSTNAMES",
    "MAX_URL_LENGTH",
    "RESERVED_TLDS",
    "RESERVED_WEBSITE_SLUGS",
    "NormalizedUrl",
    "Resolver",
    "UrlRejection",
    "UrlValidationError",
    "domain_to_slug",
    "is_blocked_address",
    "normalize_url",
    "system_resolver",
    "validate_target",
]
