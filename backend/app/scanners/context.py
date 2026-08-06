"""ScanContext — everything one scan execution needs to know.

PURPOSE
    Carry the immutable facts of a single scan from the orchestrator into every
    scanner module, without any of them reaching back into the database.

RESPONSIBILITIES
    Hold identity, target, configuration, and timing bounds. It is a VALUE
    OBJECT: frozen, no methods that mutate, no database session, no HTTP
    client.

ARCHITECTURE DECISIONS
    THE CONTEXT IS FROZEN, and that is the point. A scanner module receives the
    context and cannot change what a later module sees. Without that, module
    ordering becomes load-bearing in a way nobody documents — module 3 sets a
    field, module 7 depends on it, and reordering them breaks a scan in a way
    that looks like a detection bug.

    IT HOLDS NO SESSION AND NO CLIENT. A scanner module that could open a
    database transaction would be able to write findings directly, bypassing
    the Findings Engine that owns their lifecycle. A module that could
    construct its own HTTP client would bypass the SSRF re-validation in
    `app/utils/http_fetch.py`. Both are prevented by not handing them the
    means.

    OWNERSHIP IS RESOLVED BEFORE THE CONTEXT EXISTS. By the time this object is
    built, the six gates in scans.md §5.4 have passed — so a scanner module
    never re-checks authorization, and there is exactly one place where that
    decision is made.

FUTURE INTEGRATION POINTS
    Step 10's HTTP client reads `timeout_seconds` and `user_agent`. Step 11's
    technology detection reads `primary_url`. Step 15's rule engine reads
    `rule_set_version` to stamp each finding, and `scan_type` to decide whether
    to run every rule or only those named in `verifying_rule_ids`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

#: docs/02_SCANNER/SCANNER_MODULES.md §3 requires an identifiable agent.
#:
#: The scanner announces itself for the same reason the verification fetcher
#: does: a site operator who sees it in their logs can allowlist it, and
#: scans.md §8.2's `guidance` tells users to do exactly that when a WAF blocks
#: a scan. Spoofing a browser would misrepresent what InspectWP is doing to
#: someone whose server is being asked to do work.
SCANNER_USER_AGENT = "InspectWP-Scanner/1.0 (+https://inspectwp.com/bot)"

#: Overall wall-clock ceiling for one scan.
#:
#: scans.md §9.2 states "A Full Scan completes within 30 seconds", and §5.2
#: returns `estimated_duration_seconds: 30`. This ceiling is deliberately well
#: above that: it is a RUNAWAY BACKSTOP, not a performance target. A scan that
#: hits it has already gone wrong.
DEFAULT_SCAN_TIMEOUT_SECONDS = 180

#: Per-request timeout inside a scan. Bounded far more tightly than the scan,
#: because a single unresponsive endpoint must not consume the whole budget.
DEFAULT_REQUEST_TIMEOUT_SECONDS = 15


@dataclass(frozen=True, slots=True)
class ScanContext:
    """Immutable execution context for one scan.

    Constructed once by the orchestrator and passed to every module.
    """

    # ── Identity ──────────────────────────────────────────────────────
    scan_id: UUID
    scan_number: int
    scan_type: str

    # ── Target ────────────────────────────────────────────────────────
    website_id: UUID
    primary_url: str
    normalized_domain: str

    # ── Ownership ─────────────────────────────────────────────────────
    # Carried for LOGGING AND ATTRIBUTION, not for authorization. Every gate
    # has already passed; a module that re-derived permission from these would
    # be duplicating a decision made once, correctly, upstream.
    project_id: UUID
    owner_id: UUID

    # ── Versioning ────────────────────────────────────────────────────
    # scan_sessions.md §5 requires a scan to record the exact versions that
    # produced it, so a finding from July remains explicable in September even
    # after the rules change. Stamped into the context so every module reports
    # the same values — reading them per module would let two disagree.
    scanner_version: str
    rule_set_version: str
    knowledge_base_version: str
    score_algorithm_version: str

    # ── Correlation ───────────────────────────────────────────────────
    # The API request that created the scan. Carried across the Celery boundary
    # so a log line from a worker can be traced back to the HTTP request that
    # caused it — otherwise the two halves of one user action are unlinkable.
    request_id: str | None = None

    # ── Configuration ─────────────────────────────────────────────────
    timeout_seconds: int = DEFAULT_SCAN_TIMEOUT_SECONDS
    request_timeout_seconds: int = DEFAULT_REQUEST_TIMEOUT_SECONDS
    user_agent: str = SCANNER_USER_AGENT

    #: For a verification scan — the rules to re-run. ADR-012 and
    #: RULE_ENGINE.md §18: a verification scan runs only the rules associated
    #: with the findings being verified, which is what makes it fast enough to
    #: close a remediation loop in seconds.
    verifying_rule_ids: tuple[str, ...] = ()
    source_scan_id: UUID | None = None

    #: The rules the CATALOG says may execute, from `security_checks`.
    #:
    #: WHY THE DATABASE HAS A SAY AT ALL. The registry decides what a rule IS —
    #: its detector, its severity, its category — and that belongs in code. But
    #: `knowledge_base.md` §10.1 gives an administrator a switch: "Disabling a rule
    #: takes effect on subsequent scans." Without this field that sentence was
    #: false. `PATCH /admin/security-checks/{rule_id}` wrote to a column nothing
    #: read, so an administrator disabling a rule with a false-positive problem got
    #: `200 OK`, watched the catalog change, and the rule kept firing on every scan.
    #:
    #: `None` MEANS NO CATALOG FILTER, which is what a test with no database gets.
    #: An empty frozenset means the catalog enabled nothing and is honoured as such
    #: — the two must not collapse, or a failed lookup would silently run everything.
    enabled_rule_ids: frozenset[str] | None = None

    started_at: datetime | None = None

    #: Free-form values a module may pass to a LATER module in the same scan.
    #:
    #: Deliberately a plain dict rather than typed fields: technology detection
    #: (Step 11) discovers facts the rules (Step 16) consume, and enumerating
    #: them now would guess at a shape neither step has settled. It is the one
    #: mutable surface, and it is scoped to a single scan execution.
    shared: dict[str, object] = field(default_factory=dict, compare=False)

    @property
    def is_verification_scan(self) -> bool:
        return self.scan_type == "verification_scan"

    def log_fields(self) -> dict[str, object]:
        """Correlation fields for every log line in this scan.

        ARCHITECTURE.md §15 names request_id, scan_id, user_id as required
        fields. The TARGET DOMAIN is included and the full URL is not: the
        domain is what makes a log searchable during an incident, while a URL
        with a path can carry customer-identifying detail into logs that
        PRIVACY.md governs.
        """
        return {
            "scan_id": str(self.scan_id),
            "website_id": str(self.website_id),
            "domain": self.normalized_domain,
            "scan_type": self.scan_type,
            "request_id": self.request_id,
        }


__all__ = [
    "DEFAULT_REQUEST_TIMEOUT_SECONDS",
    "DEFAULT_SCAN_TIMEOUT_SECONDS",
    "SCANNER_USER_AGENT",
    "ScanContext",
]
