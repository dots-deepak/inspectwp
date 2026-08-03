"""Default-page and default-error-page signatures.

PURPOSE
    Recognise a stock web-server page, and recognise a stock error page, without
    mistaking a real site for either.

RESPONSIBILITIES
    Pattern data and matching. Nothing here decides severity.

ARCHITECTURE DECISIONS
    A SIGNATURE MUST BE TEXT ONLY A DEFAULT PAGE CONTAINS.
    The naive version of a default-page rule matches "Welcome to nginx" and fires
    on a blog post explaining nginx configuration. Every string below is either
    shipped verbatim in a distribution's default document root or emitted by the
    server's own error handler.

    That is why the Apache marker is `"It works!"` together with a title check, and
    not the word "Apache" — which appears in a `Server` header on millions of
    correctly configured sites and in the body of any page discussing it.

    A DEFAULT PAGE IS CONFIRMED BY TWO INDEPENDENT SIGNALS WHERE POSSIBLE.
    `_DefaultPage` carries `title_markers` and `body_markers`, and a match needs
    one of each unless the body marker is unambiguous on its own. A site whose
    `<title>` is "Welcome to nginx!" AND whose body contains the stock paragraph is
    a default page; one with only the title is more likely a page about nginx.

    DEFAULT ERROR PAGES ARE A SEPARATE CATEGORY FROM VERBOSE ERRORS.
    INF-008 reports diagnostic output — warnings, stack traces, paths. A default
    error page contains none of that; it is three lines of stock text. The finding
    is different: it says the server has no custom error handling, which
    fingerprints the server and tells an attacker the site is unmanaged.

    So `ERROR_PAGE_SIGNATURES` and `patterns.ERROR_SIGNATURES` in the disclosure
    pack are deliberately disjoint, and SRV-008 defers to INF-008 when both match.

SECURITY CONSIDERATIONS
    Nothing here excerpts a body into evidence. A default page has no secrets in
    it, so the rules quote the matched marker rather than a snippet.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class _DefaultPage:
    """A server's stock default document.

    `body_markers` are the strings that appear in the shipped file.
    `title_markers` are what the `<title>` contains.
    `standalone` body markers are unambiguous enough to match without a title.
    """

    product: str
    title_markers: tuple[str, ...]
    body_markers: tuple[str, ...]
    standalone: tuple[str, ...] = ()


#: Apache's default page. Debian and Ubuntu ship the "It works!" variant; RHEL ships
#: a "Testing 123.." page.
APACHE_DEFAULT = _DefaultPage(
    product="Apache HTTP Server",
    title_markers=("apache2 ubuntu default page", "apache2 debian default page", "test page for"),
    body_markers=(
        "it works!",
        "this is the default welcome page",
        "/var/www/html/index.html",
        "apache2.conf",
    ),
    standalone=(
        "apache2 ubuntu default page: it works",
        "this is the default welcome page used to test the correct operation",
        "test page for the apache http server",
    ),
)

#: nginx's default page — a four-line document shipped in every distribution.
NGINX_DEFAULT = _DefaultPage(
    product="nginx",
    title_markers=("welcome to nginx",),
    body_markers=(
        "if you see this page, the nginx web server is successfully installed",
        "thank you for using nginx",
        "further configuration is required",
    ),
    standalone=("if you see this page, the nginx web server is successfully installed",),
)

#: IIS's default page.
IIS_DEFAULT = _DefaultPage(
    product="Microsoft IIS",
    title_markers=("iis windows server", "iis7", "microsoft internet information services"),
    body_markers=("iisstart.png", "welcome  ", "internet information services"),
    standalone=("iisstart.png", "iis windows server"),
)


def matches_default_page(page: _DefaultPage, html: str) -> str | None:
    """The marker that identified this default page, or None.

    Returns the MARKER rather than a boolean so a rule can quote it as evidence —
    "matched `if you see this page, the nginx web server is successfully
    installed`" is verifiable in a way "matched a default-page signature" is not.
    """
    if not html:
        return None
    lowered = html[:8192].lower()

    for marker in page.standalone:
        if marker in lowered:
            return marker

    title_hit = any(marker in lowered for marker in page.title_markers)
    if not title_hit:
        return None
    for marker in page.body_markers:
        if marker in lowered:
            return marker
    return None


# ══════════════════════════════════════════════════════════════════════
# Default error pages
# ══════════════════════════════════════════════════════════════════════

#: Stock error-page text, by server. `(label, marker, product)`.
#:
#: DISJOINT FROM THE DISCLOSURE PACK'S DIAGNOSTIC SIGNATURES — see ARCHITECTURE
#: DECISIONS. None of these contains a path, a version, or a stack frame; they are
#: the three lines a server emits when nobody configured an error document.
ERROR_PAGE_SIGNATURES: tuple[tuple[str, str, str], ...] = (
    ("apache_404", "<address>apache/", "Apache HTTP Server"),
    ("apache_404_body", "the requested url was not found on this server", "Apache HTTP Server"),
    (
        "apache_signature",
        "additionally, a 404 not found error was encountered",
        "Apache HTTP Server",
    ),
    ("nginx_404", "<center>nginx", "nginx"),
    ("nginx_404_body", "<hr><center>nginx</center>", "nginx"),
    ("iis_404", "http error 404. the requested resource is not found", "Microsoft IIS"),
    ("iis_error", "<h2>http error 404", "Microsoft IIS"),
    ("tomcat_error", "<h1>http status 404", "Apache Tomcat"),
    ("jetty_error", "powered by jetty://", "Eclipse Jetty"),
)


def matched_error_page(body: str) -> tuple[str, str, str] | None:
    """The first default-error-page signature present, or None.

    Returns `(label, marker, product)`. The product is what makes the finding
    actionable: "your server is announcing itself as nginx in its 404 page" is a
    specific thing to fix.
    """
    if not body:
        return None
    lowered = body[:8192].lower()
    for label, marker, product in ERROR_PAGE_SIGNATURES:
        if marker in lowered:
            return label, marker, product
    return None


__all__ = [
    "APACHE_DEFAULT",
    "ERROR_PAGE_SIGNATURES",
    "IIS_DEFAULT",
    "NGINX_DEFAULT",
    "matched_error_page",
    "matches_default_page",
]
