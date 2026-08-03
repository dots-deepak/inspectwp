"""`KnownFileCollector` — probes the known-file list and confirms what it finds.

PURPOSE
    Request each path in `known_files.py`, decide whether the response really is
    that file, and record the outcome as a `FetchedArtifact`.

RESPONSIBILITIES
    Fetching and confirmation. Severity, category and remediation belong to the
    rules; this decides only "is this file actually here".

ARCHITECTURE DECISIONS
    THREE GATES BEFORE AN ARTIFACT IS `confirmed`, and all three are needed.

    1. A SUCCESS STATUS. Necessary and nowhere near sufficient.
    2. NOT THE ERROR BASELINE. `SoftErrorBaseline.matches()` rejects a response
       indistinguishable from the site's 404 page. This is what stops a site that
       answers everything with 200 producing a full sweep of Critical findings.
    3. A CONTENT SIGNATURE MATCH. `.git/HEAD` must contain a ref or a SHA;
       `.env` must contain `KEY=value`; an archive must start with archive magic.

    Any one of the three alone produces false positives. Together they mean a
    confirmed artifact is something a customer can verify with one `curl`.

    NO BASELINE MEANS NO CONFIRMATION FROM STATUS ALONE.
    When the error probe failed, gate 2 cannot run. The collector still confirms
    on the content signature — because a body containing `DB_PASSWORD=` is a
    dotenv file whether or not a baseline exists — but it records
    `baseline_available=False` so the reason is visible in the scan record.

    PROBING IS SERIAL, NOT CONCURRENT.
    Fourteen concurrent requests would finish in one round trip instead of two
    seconds, and from the target's access log it would look exactly like the
    opening of an attack. `RequestBudget.pace()` between probes is the difference
    between a scanner and a scraper, and the cost is a couple of seconds on a
    scan that already takes longer than that.

SECURITY CONSIDERATIONS
    THE READ IS CAPPED AT `PROBE_MAX_BYTES`. A probe for `/backup.sql` may find a
    multi-gigabyte database dump; the scan needs a few hundred bytes to know what
    it is. Downloading the rest would transfer a customer's database across the
    internet in order to report that it is downloadable — which would make the
    scanner the largest consumer of the exposure it is reporting.

    The cap is applied by constructing the probe client with a small
    `max_response_bytes`, so it is enforced WHILE STREAMING rather than after.

    NOTHING IS WRITTEN, NOTHING IS MODIFIED. Every request is a `GET`. ADR-006's
    passive-only constraint is structural here: `HTTPMethod` has no member that
    could change server state.

FUTURE INTEGRATION
    A WordPress collector reuses this class with its own file list and the same
    shared budget.
"""

from __future__ import annotations

import structlog

from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact
from app.scanners.collectors.budget import RequestBudget
from app.scanners.collectors.error_page import SoftErrorBaseline
from app.scanners.collectors.known_files import ALL_KNOWN_FILES, KnownFile
from app.scanners.http.client import ScannerHTTPClient
from app.scanners.http.exceptions import ScannerHTTPError

logger = structlog.get_logger(__name__)


class KnownFileCollector:
    """Probes a list of known paths. See the module docstring."""

    name = "known_files"

    def __init__(self, files: tuple[KnownFile, ...] = ALL_KNOWN_FILES) -> None:
        """`files` is injectable so a test can probe two paths instead of fourteen.

        Production passes nothing and gets `ALL_KNOWN_FILES`.
        """
        self._files = files

    async def collect(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        budget: RequestBudget,
        baseline: SoftErrorBaseline,
    ) -> ArtifactSet:
        """Probe every path and return the artifacts.

        NEVER RAISES. Each path's failure is recorded on its own artifact and the
        sweep continues — one refused connection must not cost the other thirteen
        observations, for the same reason RULE_ENGINE.md §17 keeps one rule's
        failure from ending a scan.
        """
        artifacts = ArtifactSet()
        root = base_url.rstrip("/")
        probed = 0

        for entry in self._files:
            url = root + entry.path

            if not budget.try_acquire(entry.path):
                # Budget spent. Recorded as NOT PROBED, which the rules read as a
                # skip — never as an absence. See `artifacts.py`.
                artifacts.add(
                    FetchedArtifact(path=entry.path, url=url, skip_reason="budget_exhausted")
                )
                continue

            if probed:
                await budget.pace()
            probed += 1

            artifacts.add(await self._probe(client, entry, url, baseline))

        logger.info(
            "known_files_collected",
            probed=probed,
            confirmed=sum(1 for a in artifacts.items.values() if a.is_readable),
            not_probed=len(artifacts.not_probed),
            baseline_available=baseline.available,
        )
        return artifacts

    async def _probe(
        self,
        client: ScannerHTTPClient,
        entry: KnownFile,
        url: str,
        baseline: SoftErrorBaseline,
    ) -> FetchedArtifact:
        """One path. Applies the three gates from ARCHITECTURE DECISIONS."""
        try:
            response = await client.get(url)
        except ScannerHTTPError as exc:
            return FetchedArtifact(
                path=entry.path,
                url=url,
                skip_reason="request_failed",
                # The TYPE, not the message: an exception string can carry
                # response content, and this is stored on the scan.
                error=type(exc).__name__,
            )
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning("probe_unexpected_error", url=url, error=type(exc).__name__)
            return FetchedArtifact(
                path=entry.path, url=url, skip_reason="request_failed", error=type(exc).__name__
            )

        artifact = FetchedArtifact(
            path=entry.path,
            url=response.final_url,
            status_code=response.status_code,
            content_type=response.content_type,
            content_length=len(response.body),
            body_snippet=response.body[:1024],
            truncated=response.truncated,
        )

        # Gate 1 — a success status.
        if not response.is_success:
            return artifact

        # Gate 2 — not the site's error page.
        if baseline.matches(response):
            artifact.skip_reason = "matched_error_baseline"
            logger.debug("probe_soft_404", url=url, status=response.status_code)
            return artifact

        # Gate 3 — the content is actually this file.
        artifact.confirmed = entry.confirm(response.body, response.content_type)
        if not artifact.confirmed:
            artifact.skip_reason = "signature_mismatch"

        if artifact.confirmed:
            logger.info(
                "probe_confirmed",
                path=entry.path,
                status=response.status_code,
                content_type=response.content_type,
            )
        return artifact


__all__ = ["KnownFileCollector"]
