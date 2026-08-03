"""`RequestBudget` — the hard ceiling on how much a scan asks of a target.

PURPOSE
    Bound the number of HTTP requests one scan may issue beyond the pages it
    must fetch, and pace them.

RESPONSIBILITIES
    Counting and pacing. It fetches nothing and decides nothing about what to
    fetch — a collector asks for permission, and this says yes or no.

WHY THIS EXISTS BEFORE ANY COLLECTOR DOES
    Every rule pack up to now read the homepage response and nothing else, so a
    scan cost exactly one request. File-probe rules break that: the naive
    implementation issues one request per interesting path, and "interesting
    paths" is a list that only ever grows. Six rules today, a WordPress pack
    with fourteen endpoints later, a DNS pack after that.

    Without a ceiling the growth is invisible. Nobody adds forty requests to a
    scan deliberately; it happens one path at a time, each addition obviously
    reasonable, and the total is discovered by a customer's host complaining.

    PROJECT_VISION.md commits InspectWP to respecting website availability, and
    ADR-006 confines it to passive observation. Forty unannounced requests to a
    stranger's shared hosting is not an exploit, but it is not respectful
    either, and the difference between a scanner and a scraper is largely this
    number.

ARCHITECTURE DECISIONS
    THE CEILING IS A CONSTANT, NOT A SETTING.
    `MAX_PROBE_REQUESTS_PER_SCAN` is not readable from the environment and no
    plan tier can raise it — the same choice made for the per-domain scan
    ceiling in `app/services/scan.py`. A limit that a configuration file can
    lift is a limit that will be lifted during an incident and never lowered,
    and the party it protects is not the one who would be editing the file.

    EXHAUSTION IS NOT AN ERROR.
    `try_acquire` returns False. A collector that has run out of budget records
    what it did fetch and stops; the rules that depended on the unfetched paths
    report SKIPPED, which `rules_skipped` surfaces honestly.

    The alternative — raising — would turn a deliberate limit into a scan
    failure, and a scan that fails because it was being careful is worse than
    one that admits it checked less.

    WHAT WAS DROPPED IS RECORDED.
    `skipped` names every path the budget refused. A scan that silently checked
    twelve of twenty paths reads exactly like one that checked all twenty and
    found nothing — which is the difference between "you are clean" and "we did
    not look", and a security product must never confuse the two.

SECURITY CONSIDERATIONS
    The pacing delay is per scan, not global. Two concurrent scans of the same
    domain are already capped at two by `MAX_CONCURRENT_SCANS_PER_DOMAIN`, so
    the worst case peak rate against one host is bounded by that gate times
    this one.

FUTURE INTEGRATION
    A WordPress collector and a DNS collector share ONE budget per scan, passed
    in by the scanner module. That sharing is the point: a per-collector budget
    would let the total grow with the number of collectors, which is exactly the
    invisible growth this file exists to stop.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import structlog

logger = structlog.get_logger(__name__)

#: Requests one scan may issue BEYOND the pages the scan must fetch.
#:
#: FORTY, RAISED FROM TWENTY-FIVE IN STEP 18, and the arithmetic is the argument:
#:
#:      Step 17  information disclosure   15   error probe + 14 known files
#:      Step 18  server configuration      6   OPTIONS, opposite scheme,
#:                                             robots.txt, 3 derived directories
#:      ---------------------------------------
#:      spent                             21
#:      remaining                         19   for the SSL and WordPress packs
#:
#: The ceiling was raised because the mechanism it exists for WORKED rather than
#: because a pack overran it. Step 18 came to the number with six individually
#: justified requests and the remaining budget could not also carry a WordPress
#: pack's fourteen endpoints — so the choice was to raise it deliberately or to
#: let a later pack quietly find its tail unprobed.
#:
#: What is NOT acceptable is raising it again to accommodate a list nobody argued
#: for. A pack that wants more requests must state what each one buys, the way
#: `known_files.py` and `server.py` both do.
#:
#: For scale: a single page load in a browser fetches fifty to a hundred
#: resources. Forty requests paced over six seconds is a modest visitor, not a
#: burden. The ceiling exists to stop the number reaching two hundred one
#: reasonable-looking path at a time.
#:
#: A CONSTANT, NOT A SETTING. See ARCHITECTURE DECISIONS.
MAX_PROBE_REQUESTS_PER_SCAN = 40

#: Seconds between consecutive probes from one scan.
#:
#: Serialised probing at 150 ms holds one scan under about seven requests a
#: second. Combined with the per-domain concurrency ceiling of two, a single
#: host sees at most roughly fourteen a second in the worst case — comfortably
#: inside what shared hosting tolerates without a rate-limit response.
#:
#: Deliberately NOT parallel. Twenty concurrent probes would finish faster and
#: would look, from the target's access log, exactly like the opening of an
#: attack.
PROBE_DELAY_SECONDS = 0.15

#: Bytes read from a probe response before the read is cut short.
#:
#: EIGHT KILOBYTES, AND THIS IS A CORRECTNESS CONTROL, NOT AN OPTIMISATION.
#: A probe for `/backup.sql` may find a two-gigabyte database dump. The scan
#: needs the first few hundred bytes to confirm it is a SQL dump; downloading
#: the rest would transfer a customer's entire database across the internet in
#: order to report that it is downloadable.
#:
#: Eight kilobytes is enough to validate every signature in `known_files.py` and
#: to quote a short evidence snippet.
PROBE_MAX_BYTES = 8192


@dataclass(slots=True)
class RequestBudget:
    """How many additional requests remain for one scan.

    One instance per scan, shared by every collector. See FUTURE INTEGRATION.
    """

    limit: int = MAX_PROBE_REQUESTS_PER_SCAN
    delay_seconds: float = PROBE_DELAY_SECONDS
    spent: int = 0

    #: Paths the budget refused, in the order they were requested.
    #:
    #: A LIST RATHER THAN A COUNT. "Four probes skipped" tells an operator the
    #: budget was tight; "`.env`, `.git/config`, `wp-config.php.bak` skipped"
    #: tells them which checks did not run, which is what determines whether the
    #: scan means anything.
    skipped: list[str] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.spent)

    @property
    def exhausted(self) -> bool:
        return self.remaining == 0

    def try_acquire(self, label: str) -> bool:
        """Claim one request. Returns False when the budget is spent.

        NEVER RAISES — see ARCHITECTURE DECISIONS. A collector treats False as
        "stop here and report what you have".
        """
        if self.exhausted:
            self.skipped.append(label)
            logger.debug("probe_budget_exhausted", label=label, limit=self.limit)
            return False
        self.spent += 1
        return True

    async def pace(self) -> None:
        """Wait before the next probe.

        Called by a collector between requests. Separate from `try_acquire` so a
        collector can claim its budget, discover the path is irrelevant, and skip
        the wait — pacing should cost time only when a request is actually made.
        """
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)

    def to_summary(self) -> dict[str, object]:
        """What was spent and what was dropped, for the scan record."""
        return {
            "limit": self.limit,
            "spent": self.spent,
            "remaining": self.remaining,
            "skipped": list(self.skipped),
        }


__all__ = [
    "MAX_PROBE_REQUESTS_PER_SCAN",
    "PROBE_DELAY_SECONDS",
    "PROBE_MAX_BYTES",
    "RequestBudget",
]
