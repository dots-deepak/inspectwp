"""Server configuration rule pack — Step 18.

WHAT IS HERE
    Thirteen rules in `RuleCategory.SERVER_CONFIGURATION`, covering the fifteen
    checks the Step 18 brief named.

MAPPING FROM THE STEP 18 BRIEF
    The brief numbered fifteen checks `SRV-001` – `SRV-015`. Four of those ids already
    exist in SCANNER_CATALOG.md §7 with different meanings, one duplicates another
    within the brief itself, and one duplicates a rule already shipped in Step 17.
    Documented ids keep documented meanings; new checks are numbered above the range.

      brief SRV-006 TRACE / TRACK / DEBUG  -> SRV-002  (documented, High)
      brief SRV-007 OPTIONS disclosure     -> SRV-003  (documented, Low)
      brief SRV-001 Directory listing   ─┐
      brief SRV-012 Open directory index ─┴-> SRV-004  (documented, Medium)
      brief SRV-003 Default Apache page    -> SRV-005  (new)
      brief SRV-004 Default nginx page     -> SRV-006  (new)
      brief SRV-005 Default IIS page       -> SRV-007  (new)
      brief SRV-002 Default error pages    -> SRV-008  (new)
      brief SRV-008 Missing HTTPS redirect -> SRV-009  (new)
      brief SRV-009 Mixed availability     -> SRV-010  (new)
      brief SRV-011 Improper redirects     -> SRV-011  (new)
      brief SRV-013 Cache-Control          -> SRV-012  (new)
      brief SRV-014 Compression            -> SRV-013  (new)
      brief SRV-015 MIME type              -> SRV-014  (new)

    TWO REQUESTED CHECKS PRODUCE NO NEW RULE, deliberately:

      * brief SRV-001 and SRV-012 are the same check under two names — a directory
        returning a generated listing. One rule, SRV-004.
      * brief SRV-010 "Server Banner Exposure" is **already implemented as INF-001**
        in Step 17, and documented SRV-001 "Server Information Disclosure" is the
        same check again. A third rule for one `Server` header would give a customer
        three findings, three severities and three articles for one directive.

    `SRV-001` therefore stays DRAFT in the catalog with that reason recorded in the
    seed, rather than being implemented as a duplicate.

    Recorded in ROADMAP.md.

WHAT THIS PACK NEEDED THAT DID NOT EXIST
    Six of the thirteen rules cannot be answered from the homepage response, so Step
    18 added `collectors/server.py`: an `OPTIONS /` probe, a probe of the OPPOSITE
    scheme, `robots.txt`, and up to three directory probes.

    THE DIRECTORY PATHS ARE DERIVED FROM THE SITE'S OWN OUTPUT, NEVER GUESSED. Step
    17 left INF-004 unimplemented precisely because requesting candidate directory
    names is brute force. A page's markup contains real paths — an
    `<img src="/wp-content/uploads/2024/03/hero.jpg">` proves that directory exists —
    and `robots.txt` names them explicitly. Following a published reference is not
    guessing, and a path the site never mentioned is never requested.

    `TRACE` IS DETECTED BY READING `Allow`, NEVER BY SENDING IT. `HTTPMethod` has only
    GET, HEAD and OPTIONS, so this is structural. The cost is a known false negative
    — a server supporting `TRACE` without advertising it is missed — and SRV-002's
    evidence says so rather than implying completeness.

THE PACK'S CHARACTERISTIC FALSE POSITIVE
    A reverse proxy or CDN can produce nine of the fifteen requested findings on its
    own: it answers `OPTIONS`, normalises `Cache-Control`, adds compression, and
    serves its own error pages.

    `ServerRule.edge_evidence()` annotates every such finding with the detected edge.
    It does NOT suppress anything — a header rewritten at the edge is still what a
    visitor receives, and telling a customer "this is fine because you use Cloudflare"
    would be guessing about an origin configuration the scan cannot see.

WHY ONE MISCONFIGURATION PRODUCES ONE FINDING
    The boundaries are deliberate and each is tested:

      * `Server` header            INF-001 only. No SRV rule reads it
      * `TRACE`/`TRACK`/`DEBUG`    SRV-002 only; SRV-003 excludes them
      * diagnostic error output    INF-008/INF-009. SRV-008 defers when they match
      * plaintext serving content  SRV-009 (enforcement) vs SRV-010 (a parallel copy)
      * no HTTPS at all            SSL-001's finding. SRV-009 and SRV-010 skip

PERFORMANCE — SCANNER_CATALOG.md §14
    Seven rules cost string inspection only. The other six share six requests made
    once by the collector, under the scan-wide budget of 40 — 21 spent in total across
    Steps 17 and 18, paced at 150 ms, each read capped at 8 KB.
"""

from app.scanners.rules.server.srv_002_trace_method import TraceMethodEnabled
from app.scanners.rules.server.srv_003_options_exposure import (
    OptionsMethodExposure,
)
from app.scanners.rules.server.srv_004_directory_browsing import (
    DirectoryBrowsingEnabled,
)
from app.scanners.rules.server.srv_005_default_apache_page import (
    DefaultApachePage,
)
from app.scanners.rules.server.srv_006_default_nginx_page import (
    DefaultNginxPage,
)
from app.scanners.rules.server.srv_007_default_iis_page import DefaultIISPage
from app.scanners.rules.server.srv_008_default_error_page import DefaultErrorPage
from app.scanners.rules.server.srv_009_missing_https_redirect import (
    MissingHTTPSRedirect,
)
from app.scanners.rules.server.srv_010_mixed_scheme_availability import (
    MixedSchemeAvailability,
)
from app.scanners.rules.server.srv_011_redirect_configuration import (
    ImproperRedirectConfiguration,
)
from app.scanners.rules.server.srv_012_cache_control import ImproperCacheControl
from app.scanners.rules.server.srv_013_compression import (
    WeakCompressionConfiguration,
)
from app.scanners.rules.server.srv_014_mime_configuration import (
    ImproperMimeConfiguration,
)

__all__ = [
    "DefaultApachePage",
    "DefaultErrorPage",
    "DefaultIISPage",
    "DefaultNginxPage",
    "DirectoryBrowsingEnabled",
    "ImproperCacheControl",
    "ImproperMimeConfiguration",
    "ImproperRedirectConfiguration",
    "MissingHTTPSRedirect",
    "MixedSchemeAvailability",
    "OptionsMethodExposure",
    "TraceMethodEnabled",
    "WeakCompressionConfiguration",
]
