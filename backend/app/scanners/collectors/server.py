"""`ServerProbeCollector` — six requests that reveal how a server is configured.

PURPOSE
    Observe what the homepage response cannot show: which HTTP methods the server
    advertises, whether the other scheme also serves content, what the site
    declares in `robots.txt`, and whether a real directory returns an index.

RESPONSIBILITIES
    Fetching and recording. It judges nothing — whether an advertised `TRACE`
    method is High is SRV-002's decision.

ARCHITECTURE DECISIONS
    SIX REQUESTS, EACH ARGUED FOR INDIVIDUALLY.

      1. `OPTIONS /`            what the server ADVERTISES in `Allow`
      2. the OPPOSITE SCHEME    whether http:// also serves content
      3. `/robots.txt`          real paths, declared by the site itself
      4-6. THREE DIRECTORIES    derived from the page's own asset URLs

    DIRECTORIES ARE DERIVED, NEVER GUESSED, and this is the decision that made the
    directory-listing rule possible at all.

    Step 17 deliberately left INF-004 unimplemented because detecting a directory
    index needs a directory to request, and requesting candidate directory names
    — `/backup/`, `/old/`, `/admin/` — is brute force, which ADR-006 and every one
    of these briefs exclude.

    The way out is that a page's own markup contains real directory paths. An
    `<img src="/wp-content/uploads/2024/03/hero.jpg">` tells us
    `/wp-content/uploads/2024/03/` exists, because the site just served a file from
    it. Requesting that directory is not a guess; it is following a reference the
    site published. `robots.txt` supplies paths the same way, more explicitly still
    — the site is naming them.

    A path the site never mentioned is never requested.

    `TRACE` IS DETECTED BY READING `Allow`, NEVER BY SENDING `TRACE`.
    `HTTPMethod` has only GET, HEAD and OPTIONS, so this is structural rather than
    a policy: there is no member that could issue one. Detecting a dangerous method
    must not require using it — and a `TRACE` request against a customer's server is
    exactly the "intrusive testing" the Step 18 brief excludes.

    The cost is a known false negative: a server that supports `TRACE` and does not
    advertise it is missed. That is the correct trade, and SRV-002 says so in its
    evidence rather than implying completeness.

    THE OPPOSITE SCHEME, NOT "HTTP".
    A target registered as `https://` is probed over `http://` and vice versa. One
    request answers both "is the plaintext version redirecting?" and "do both
    schemes serve content independently?", and it works whichever way the site was
    registered.

SECURITY CONSIDERATIONS
    NOTHING HERE MODIFIES STATE. Every request is GET or OPTIONS.

    A DIRECTORY PROBE READS AT MOST `PROBE_MAX_BYTES`. An autoindex of a large
    uploads directory can be megabytes of file names; a few kilobytes is enough to
    confirm it is an index.

    THE OPPOSITE-SCHEME PROBE IS SSRF-REVALIDATED like any other, by the client.
    Switching scheme does not switch host, but the check is per-request and that is
    what makes it reliable rather than assumed.

FUTURE INTEGRATION
    A WordPress collector will want `/wp-content/uploads/` specifically. It can ask
    for it by name because WordPress publishes that path — it is a documented
    constant of the platform, not a guess — but it should still prefer a path the
    page actually referenced when one exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import structlog

from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact
from app.scanners.collectors.budget import RequestBudget
from app.scanners.http.client import ScannerHTTPClient
from app.scanners.http.exceptions import ScannerHTTPError
from app.scanners.http.response import HTTPResponse

logger = structlog.get_logger(__name__)

#: How many directories derived from the page are probed.
#:
#: THREE, because the marginal value falls away fast. A site that leaves one
#: directory indexable almost always leaves the rest of that tree indexable too,
#: so the third probe rarely says anything the first two did not — and each one
#: costs a request to someone else's server.
MAX_DIRECTORY_PROBES = 3

#: `src` and `href` values in the page.
#:
#: Deliberately naive: this needs to find asset paths, not to parse HTML
#: correctly. A missed attribute costs one probe; a mis-parsed one is rejected by
#: `_directory_of` because it will not look like a path.
_ASSET_REF = re.compile(r"""(?:src|href)\s*=\s*["']([^"'>\s]+)["']""", re.IGNORECASE)

#: A `Disallow:` or `Allow:` line in robots.txt.
#:
#: THE SITE NAMING ITS OWN PATHS. A `Disallow: /private/` is an explicit statement
#: that `/private/` exists, published by the site for anyone to read.
_ROBOTS_PATH = re.compile(r"^\s*(?:dis)?allow\s*:\s*(/\S*)", re.IGNORECASE | re.MULTILINE)

#: Paths never probed even when the page references them.
#:
#: `/wp-admin/` and `/wp-login.php` are authentication surfaces. Requesting them
#: is harmless in itself, but it puts scanner traffic in a customer's auth logs and
#: can trip a login-protection plugin's lockout — which would be the scan causing
#: an operational problem, not detecting one.
_NEVER_PROBE = ("/wp-admin", "/wp-login", "/admin", "/login", "/xmlrpc.php", "/wp-cron")

#: Markers of a generated directory index.
#:
#: Each is text a SERVER's autoindex produces, not text a page might contain.
#: "Index of" alone would match an article titled "Index of terms", so the Apache
#: form is anchored to its `<title>` or `<h1>`.
#:
#: PUBLIC, because SRV-004 quotes the matched marker as evidence and needs the same
#: list the collector matched with. Two copies would eventually disagree, and the
#: rule would report a marker the collector had not actually matched on.
AUTOINDEX_MARKERS: tuple[str, ...] = (
    "<title>index of /",
    "<h1>index of /",
    '<a href="?c=n;o=a">',  # Apache column sort links
    "[to parent directory]",  # IIS
    "<h1>index of ",  # nginx autoindex
)


@dataclass(slots=True)
class ServerProbe:
    """What the server-configuration probes observed.

    Every field distinguishes "observed and absent" from "not probed". A rule that
    read `options_response is None` as "the server allows nothing" would report a
    finding about a request that never completed.
    """

    #: `OPTIONS /`. None when the request failed or the budget refused it.
    options_response: HTTPResponse | None = None
    options_error: str | None = None

    #: The same host over the OTHER scheme.
    opposite_scheme_url: str | None = None
    opposite_response: HTTPResponse | None = None
    opposite_error: str | None = None

    robots_txt: str | None = None
    robots_error: str | None = None

    #: Directory indexes, keyed by path, in the shared artifact shape.
    directories: ArtifactSet = field(default_factory=ArtifactSet)

    #: Paths derived from the page and from robots.txt, before probing. Recorded so
    #: a scan that probed none can show whether that was because none was found or
    #: because the budget ran out.
    derived_paths: tuple[str, ...] = ()

    @property
    def allowed_methods(self) -> tuple[str, ...]:
        """Methods from the `Allow` header, uppercased.

        Empty when OPTIONS was not probed OR when the server sent no `Allow`. A
        rule must check `options_probed` to tell those apart — the first means we
        do not know, the second means the server declined to say.
        """
        if self.options_response is None:
            return ()
        raw = self.options_response.headers.get("allow") or ""
        return tuple(token.strip().upper() for token in raw.split(",") if token.strip())

    @property
    def options_probed(self) -> bool:
        return self.options_response is not None

    @property
    def opposite_probed(self) -> bool:
        return self.opposite_response is not None

    def to_summary(self) -> dict[str, object]:
        return {
            "options_probed": self.options_probed,
            "allowed_methods": list(self.allowed_methods),
            "opposite_scheme_url": self.opposite_scheme_url,
            "opposite_status": (
                self.opposite_response.status_code if self.opposite_response else None
            ),
            "robots_txt_present": self.robots_txt is not None,
            "derived_paths": list(self.derived_paths),
            "directories_probed": len(self.directories),
        }


# ══════════════════════════════════════════════════════════════════════
# Path derivation — pure, and the reason this pack is not brute force
# ══════════════════════════════════════════════════════════════════════


def _directory_of(reference: str, base_url: str) -> str | None:
    """The directory a referenced asset lives in, as an absolute path.

    `/wp-content/uploads/2024/03/hero.jpg` -> `/wp-content/uploads/2024/03/`

    Returns None for anything that is not a same-origin path with a directory:
    external URLs, data URIs, fragments, query-only links, and the root itself.
    Rejecting the root matters — every page links to `/`, and probing it would
    just re-fetch the homepage.
    """
    reference = reference.strip()
    if not reference or reference.startswith(("#", "data:", "javascript:", "mailto:", "tel:")):
        return None

    absolute = urljoin(base_url, reference)
    base = urlsplit(base_url)
    parts = urlsplit(absolute)

    # Same origin only. A CDN's directory is not this site's configuration, and
    # probing it would be scanning a third party the customer did not register.
    if parts.scheme != base.scheme or parts.netloc != base.netloc:
        return None

    path = parts.path
    if "/" not in path:
        return None

    directory = path.rsplit("/", 1)[0] + "/"
    if directory == "/":
        return None
    if any(directory.lower().startswith(skip) for skip in _NEVER_PROBE):
        return None
    return directory


def derive_directories(html: str, base_url: str, robots_txt: str | None = None) -> tuple[str, ...]:
    """Real directory paths the site itself referenced.

    ORDERED DEEPEST-FIRST, which is a judgement worth stating: a deep asset
    directory like `/wp-content/uploads/2024/03/` is far more likely to be an
    unconfigured autoindex than a shallow one like `/assets/`, because shallow
    directories are the ones people remember to configure.

    Deduplicated, and capped by the caller. Returns paths only — never a guess.
    """
    candidates: dict[str, None] = {}

    for match in _ASSET_REF.finditer(html or ""):
        directory = _directory_of(match.group(1), base_url)
        if directory:
            candidates[directory] = None

    # robots.txt is the site naming its own paths explicitly, so those entries are
    # at least as trustworthy as an asset reference.
    for match in _ROBOTS_PATH.finditer(robots_txt or ""):
        raw = match.group(1)
        if not raw.endswith("/"):
            continue
        if any(raw.lower().startswith(skip) for skip in _NEVER_PROBE):
            continue
        candidates[raw] = None

    return tuple(sorted(candidates, key=lambda path: (-path.count("/"), path)))


def autoindex_marker_in(body: str) -> str | None:
    """The autoindex text that identified this body, or None.

    Returns the EXCERPT rather than a boolean so SRV-004 can quote what matched.
    "matched `<title>Index of /wp-content/uploads/`" is verifiable in a way
    "matched a directory-index signature" is not.
    """
    if not body:
        return None
    lowered = body[:4096].lower()
    for marker in AUTOINDEX_MARKERS:
        index = lowered.find(marker)
        if index >= 0:
            return " ".join(body[index : index + 120].split())
    return None


def looks_like_directory_index(body: str) -> bool:
    """Whether the body is a server-generated directory index.

    ANCHORED TO SERVER OUTPUT, not to the words. "Index of" on its own appears in
    documentation and in article titles; `<title>Index of /` is produced by
    Apache's autoindex and by very little else.
    """
    return autoindex_marker_in(body) is not None


# ══════════════════════════════════════════════════════════════════════
# The collector
# ══════════════════════════════════════════════════════════════════════


def opposite_scheme_url(url: str) -> str | None:
    """The same URL over the other scheme, or None if it has no scheme."""
    parts = urlsplit(url)
    if parts.scheme == "https":
        return url.replace("https://", "http://", 1)
    if parts.scheme == "http":
        return url.replace("http://", "https://", 1)
    return None


class ServerProbeCollector:
    """Issues the six server-configuration probes. See the module docstring."""

    name = "server_probe"

    def __init__(self, max_directories: int = MAX_DIRECTORY_PROBES) -> None:
        self._max_directories = max_directories

    async def collect(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        html: str,
        budget: RequestBudget,
    ) -> ServerProbe:
        """Probe and return the observations.

        NEVER RAISES. Each probe's failure is recorded on its own field and the
        rest continue — one refused request must not cost the other five
        observations, for the same reason RULE_ENGINE.md §17 keeps one rule's
        failure from ending a scan.
        """
        probe = ServerProbe()

        await self._probe_options(client, base_url, budget, probe)
        await self._probe_opposite_scheme(client, base_url, budget, probe)
        await self._probe_robots(client, base_url, budget, probe)

        probe.derived_paths = derive_directories(html, base_url, probe.robots_txt)
        await self._probe_directories(client, base_url, budget, probe)

        logger.info("server_probe_complete", **probe.to_summary())
        return probe

    async def _probe_options(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        budget: RequestBudget,
        probe: ServerProbe,
    ) -> None:
        """`OPTIONS /` — what the server advertises."""
        if not budget.try_acquire("OPTIONS /"):
            probe.options_error = "budget_exhausted"
            return
        try:
            probe.options_response = await client.options(base_url)
        except ScannerHTTPError as exc:
            probe.options_error = type(exc).__name__
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning("options_probe_unexpected", error=type(exc).__name__)
            probe.options_error = type(exc).__name__

    async def _probe_opposite_scheme(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        budget: RequestBudget,
        probe: ServerProbe,
    ) -> None:
        """The same host over the other scheme."""
        url = opposite_scheme_url(base_url)
        if url is None:
            return
        probe.opposite_scheme_url = url

        if not budget.try_acquire(url):
            probe.opposite_error = "budget_exhausted"
            return
        await budget.pace()
        try:
            probe.opposite_response = await client.get(url)
        except ScannerHTTPError as exc:
            # EXPECTED FOR A GREAT MANY SITES, and not a problem: a host that
            # refuses plaintext entirely is correctly configured. Recorded as an
            # observation, not a failure.
            probe.opposite_error = type(exc).__name__
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning("opposite_scheme_unexpected", error=type(exc).__name__)
            probe.opposite_error = type(exc).__name__

    async def _probe_robots(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        budget: RequestBudget,
        probe: ServerProbe,
    ) -> None:
        """`/robots.txt` — real paths, declared by the site."""
        url = base_url.rstrip("/") + "/robots.txt"
        if not budget.try_acquire("/robots.txt"):
            probe.robots_error = "budget_exhausted"
            return
        await budget.pace()
        try:
            response = await client.get(url)
        except ScannerHTTPError as exc:
            probe.robots_error = type(exc).__name__
            return
        except Exception as exc:  # pragma: no cover - defence in depth
            probe.robots_error = type(exc).__name__
            return

        # A 404 for robots.txt is entirely normal. Only a successful text response
        # is recorded, so a rule reading `robots_txt` sees content or nothing.
        if response.is_success and not _looks_like_html(response.body):
            probe.robots_txt = response.body

    async def _probe_directories(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        budget: RequestBudget,
        probe: ServerProbe,
    ) -> None:
        """Up to `max_directories` paths the site referenced."""
        root = base_url.rstrip("/")

        for path in probe.derived_paths[: self._max_directories]:
            url = root + path
            if not budget.try_acquire(path):
                probe.directories.add(
                    FetchedArtifact(path=path, url=url, skip_reason="budget_exhausted")
                )
                continue

            await budget.pace()
            try:
                response = await client.get(url)
            except ScannerHTTPError as exc:
                probe.directories.add(
                    FetchedArtifact(
                        path=path, url=url, skip_reason="request_failed", error=type(exc).__name__
                    )
                )
                continue
            except Exception as exc:  # pragma: no cover - defence in depth
                probe.directories.add(
                    FetchedArtifact(
                        path=path, url=url, skip_reason="request_failed", error=type(exc).__name__
                    )
                )
                continue

            artifact = FetchedArtifact(
                path=path,
                url=response.final_url,
                status_code=response.status_code,
                content_type=response.content_type,
                content_length=len(response.body),
                body_snippet=response.body[:1024],
                truncated=response.truncated,
            )
            # `confirmed` means "this is a directory index", which is the only thing
            # a rule asks of these artifacts.
            artifact.confirmed = response.is_success and looks_like_directory_index(response.body)
            if not artifact.confirmed:
                artifact.skip_reason = "not_an_index"
            probe.directories.add(artifact)


def _looks_like_html(body: str) -> bool:
    """Whether a body is an HTML document.

    Used to reject a soft-404 page served for `/robots.txt` — a great many sites
    answer it with their styled error page, and treating that as robots content
    would feed markup into the path derivation.
    """
    head = body[:512].lower()
    return any(marker in head for marker in ("<!doctype html", "<html", "<head", "<body"))


__all__ = [
    "AUTOINDEX_MARKERS",
    "MAX_DIRECTORY_PROBES",
    "ServerProbe",
    "ServerProbeCollector",
    "autoindex_marker_in",
    "derive_directories",
    "looks_like_directory_index",
    "opposite_scheme_url",
]
