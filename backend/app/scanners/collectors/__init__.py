"""Collectors — the only things in the scanner that fetch.

PURPOSE
    Gather the evidence rules judge, under a shared request budget.

WHY THIS LAYER EXISTS SEPARATELY FROM RULES
    `BaseRule` has no HTTP client and no session, deliberately: a rule that could
    issue its own request would bypass the shared client's per-hop SSRF
    revalidation, its rate limiting and its bounded reads, and
    `tests/test_rules_headers.py` asserts structurally that none can.

    But some checks genuinely need a second response — `.env` cannot be judged
    from the homepage. Collectors are where that fetching lives, and keeping them
    separate preserves three properties at once:

      * a rule stays pure, so it is testable against a fixture with no network
      * every request in a scan passes through one client and one budget
      * the number of requests a scan makes is countable in one place

DIVISION OF LABOUR
    A collector fetches and CONFIRMS. A rule judges.

    "Confirms" is doing real work: a 200 response is not proof a file exists,
    because many sites answer any unknown path with a styled page and status 200.
    Deciding whether a response really is a `.env` file is a content question the
    collector settles once, rather than six rules settling it six ways.

ARCHITECTURE DECISIONS
    ONE BUDGET PER SCAN, SHARED BY EVERY COLLECTOR. A per-collector budget would
    let the total grow with the number of collectors, which is the invisible
    growth `budget.py` exists to prevent.

    THE ERROR PROBE RUNS FIRST AND IS NEVER SKIPPED. Its response is both the
    error-handling observation INF-008 and INF-009 need and the soft-404 baseline
    every file probe is measured against. Without the baseline, a site that
    answers everything with 200 would produce a full sweep of Critical false
    positives.

    NO COLLECTOR RAISES. A failure becomes an unprobed artifact, and the rules
    that needed it report SKIPPED. `rules_skipped` then says honestly that a check
    did not run — where an exception would have failed the scan and a silent
    default would have claimed the file was absent.

FUTURE INTEGRATION
    An SSL collector, a DNS collector and a WordPress collector slot in beside
    these, sharing the budget and populating further `RuleContext` fields.
"""

from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact, redact
from app.scanners.collectors.budget import (
    MAX_PROBE_REQUESTS_PER_SCAN,
    PROBE_DELAY_SECONDS,
    PROBE_MAX_BYTES,
    RequestBudget,
)
from app.scanners.collectors.error_page import (
    ERROR_PROBE_PATH,
    ErrorPageCollector,
    SoftErrorBaseline,
)
from app.scanners.collectors.files import KnownFileCollector
from app.scanners.collectors.known_files import (
    ALL_KNOWN_FILES,
    BACKUP_FILES,
    COMPOSER_FILES,
    CONFIG_FILES,
    ENV_FILES,
    GIT_FILES,
    PACKAGE_FILES,
    KnownFile,
    paths_of,
)

__all__ = [
    "ALL_KNOWN_FILES",
    "BACKUP_FILES",
    "COMPOSER_FILES",
    "CONFIG_FILES",
    "ENV_FILES",
    "ERROR_PROBE_PATH",
    "GIT_FILES",
    "MAX_PROBE_REQUESTS_PER_SCAN",
    "PACKAGE_FILES",
    "PROBE_DELAY_SECONDS",
    "PROBE_MAX_BYTES",
    "ArtifactSet",
    "ErrorPageCollector",
    "FetchedArtifact",
    "KnownFile",
    "KnownFileCollector",
    "RequestBudget",
    "SoftErrorBaseline",
    "paths_of",
    "redact",
]
