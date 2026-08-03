"""`DNSCollector` — the twenty-five queries a scan makes about a domain.

PURPOSE
    Collect every DNS record the twelve DNS rules judge, under one query ceiling.

RESPONSIBILITIES
    Querying and recording. It judges nothing — whether `p=none` is weak is DNS-006's
    decision.

ARCHITECTURE DECISIONS
    WHAT IS EXCLUDED IS THE MORE IMPORTANT HALF OF THIS FILE.

    No zone transfer: `dns.zone` and `dns.query.xfr` are not imported, and
    `ScannerResolver` exposes no interface that could request one.

    No subdomain enumeration: every name queried is either the apex, a fixed label
    (`_dmarc`, `_domainkey`), or a name the domain's own records pointed at (an MX
    target). No name is guessed to see whether it exists — with the single documented
    exception of the DKIM selectors and the wildcard probe, both argued for below.

    No `ANY` query: `ALLOWED_TYPES` omits it. `ANY` would collect everything in one
    response and is the amplification primitive, so its efficiency is exactly why it is
    refused.

    No amplification measurement: nothing here sends a large-response query, and
    nothing measures response size.

    THE WILDCARD PROBE IS ONE FIXED LABEL, NOT A GUESS.
    DNS-008 needs to know whether the zone has a wildcard, and the only way to observe
    that is to ask for a name that should not exist. The label is a constant and
    obviously synthetic, so:

      * two scans of one domain ask the identical question, which keeps the finding
        reproducible — a random label would make a difference in findings
        unattributable to the domain
      * a customer reading their query log can tell immediately that it came from a
        scanner and was not enumeration

    ONE label. Asking several to see which resolve IS enumeration.

    DKIM SELECTORS ARE KNOWN CONSTANTS, AND THE LIMIT OF THAT IS DECLARED.
    DNS offers no way to enumerate names under `_domainkey`, so checking documented
    provider defaults is the only passive approach. Eight selectors, each tied to a
    named provider — the same reasoning as `known_files.py`.

    What follows from it is stated in DNS-004 rather than buried here: if none
    resolves, DKIM may still exist under a custom selector, so the rule reports at
    MEDIUM confidence and lists what it checked.

    MX TARGETS ARE RESOLVED, CAPPED AT TWO.
    DNS-010 needs to know whether an MX points at a CNAME (forbidden by RFC 2181
    §10.3) or at a name that does not resolve. Those are the domain's own records
    pointing at their own hosts, so following them is not enumeration. Two is enough to
    catch a systemic error and bounded enough not to spend the ceiling on a domain with
    twelve mail exchangers.

SECURITY CONSIDERATIONS
    NEVER RAISES. Each query's failure is recorded on its own `DNSLookup` and the sweep
    continues, and the whole phase runs under a wall-clock ceiling — a domain whose
    nameservers are entirely unresponsive costs the scan twenty seconds rather than its
    whole budget.

FUTURE INTEGRATION
    An MTA-STS or BIMI check adds a fixed label to `_collect_email_auth` and argues for
    the query against the same ceiling.
"""

from __future__ import annotations

import structlog

from app.scanners.collectors.dns.cache import DNSQueryCache
from app.scanners.collectors.dns.helpers import (
    DKIM_SELECTORS,
    DMARC_PREFIX_LABEL,
    dkim_name,
)
from app.scanners.collectors.dns.records import DNSLookup, DNSSnapshot, DNSStatus
from app.scanners.collectors.dns.resolver import ScannerResolver, with_phase_timeout

logger = structlog.get_logger(__name__)

#: The label used to detect a wildcard.
#:
#: FIXED AND SELF-IDENTIFYING — see ARCHITECTURE DECISIONS. Long enough that a
#: collision with a real host is not a practical concern, and readable enough that a
#: customer grepping their query log understands what it was.
WILDCARD_PROBE_LABEL = "inspectwp-wildcard-probe-should-not-exist"

#: Records queried at the apex.
APEX_TYPES: tuple[str, ...] = ("A", "AAAA", "CNAME", "MX", "TXT", "NS", "SOA", "CAA")

#: Deprecated types queried, each because its presence is itself a finding.
#:
#: `SPF` is RR type 99, retired by RFC 7208 §3.1 — a domain still publishing it has an
#: SPF policy in a record no receiver reads. `HINFO` publishes the host's CPU and
#: operating system, which is an information disclosure nobody intends in 2026.
DEPRECATED_TYPES: tuple[str, ...] = ("SPF", "HINFO")

#: MX targets resolved, for DNS-010. See ARCHITECTURE DECISIONS.
MAX_MX_TARGETS = 2

#: Nameservers asked directly for the RA flag, for DNS-012.
MAX_AUTHORITATIVE_PROBES = 2


class DNSCollector:
    """Collects the DNS evidence. See the module docstring."""

    name = "dns"

    def __init__(
        self,
        resolver: ScannerResolver | None = None,
        *,
        selectors: tuple[tuple[str, str], ...] = DKIM_SELECTORS,
    ) -> None:
        """`resolver` and `selectors` are injectable for tests.

        Production passes nothing: the system resolver and the full selector list.
        """
        self._resolver = resolver or ScannerResolver()
        self._selectors = selectors

    async def collect(self, domain: str, cache: DNSQueryCache | None = None) -> DNSSnapshot:
        """Collect everything, under the query ceiling and a phase timeout.

        NEVER RAISES. A phase timeout returns whatever was collected, with the rest
        recorded as `NOT_QUERIED` — which is not `conclusive`, so the rules that needed
        them skip rather than reporting absences.
        """
        domain = domain.lower().rstrip(".")
        cache = cache or DNSQueryCache()
        snapshot = DNSSnapshot(domain=domain, resolver=self._resolver.name)

        await with_phase_timeout(self._collect_all(domain, cache, snapshot))

        snapshot.skipped = list(cache.skipped)
        # The cache summary is NESTED rather than splatted: both summaries have a
        # `skipped` key, and splatting both raised a duplicate-keyword TypeError inside
        # the logger — a failure in the reporting path, after the collection had
        # succeeded.
        logger.info("dns_collected", **snapshot.to_summary(), budget=cache.to_summary())
        return snapshot

    async def _collect_all(self, domain: str, cache: DNSQueryCache, snapshot: DNSSnapshot) -> None:
        """The query plan, in priority order.

        ORDERED BY IMPORTANCE, which is what makes ceiling exhaustion safe: if the
        budget or the phase timeout cuts the sweep short, what was dropped is the least
        consequential. The apex records and email authentication come first; the
        open-resolver observation, which is informational, comes last.
        """
        for record_type in APEX_TYPES:
            snapshot.add(await self._query(domain, record_type, cache))

        await self._collect_email_auth(domain, cache, snapshot)
        await self._collect_dnssec(domain, cache, snapshot)
        await self._collect_wildcard(domain, cache, snapshot)
        await self._collect_mx_targets(cache, snapshot)
        await self._collect_deprecated(domain, cache, snapshot)
        await self._collect_recursion(cache, snapshot)

    # ── Query plan ────────────────────────────────────────────────────

    async def _collect_email_auth(
        self, domain: str, cache: DNSQueryCache, snapshot: DNSSnapshot
    ) -> None:
        """DMARC at `_dmarc`, and DKIM at each known selector.

        SPF needs no query of its own — it lives in the apex TXT records already
        collected, which is why `find_spf` reads from there.
        """
        snapshot.add(await self._query(f"{DMARC_PREFIX_LABEL}.{domain}", "TXT", cache))

        for selector, _provider in self._selectors:
            snapshot.add(await self._query(dkim_name(selector, domain), "TXT", cache))

    async def _collect_dnssec(
        self, domain: str, cache: DNSQueryCache, snapshot: DNSSnapshot
    ) -> None:
        """`DNSKEY` at the apex.

        DNSKEY RATHER THAN DS, because DS lives in the PARENT zone and a query for it
        answers a question about the parent's delegation rather than about this zone's
        signing. DNSKEY plus the resolver's AD flag — recorded on every lookup — is
        what DNS-001 needs: keys published, and a validating resolver confirming the
        chain verifies.
        """
        snapshot.add(await self._query(domain, "DNSKEY", cache))

    async def _collect_wildcard(
        self, domain: str, cache: DNSQueryCache, snapshot: DNSSnapshot
    ) -> None:
        """One fixed synthetic label. See ARCHITECTURE DECISIONS."""
        snapshot.add(await self._query(f"{WILDCARD_PROBE_LABEL}.{domain}", "A", cache))

    async def _collect_mx_targets(self, cache: DNSQueryCache, snapshot: DNSSnapshot) -> None:
        """Resolve up to two MX targets, for DNS-010.

        `CNAME` first: an MX pointing at a CNAME violates RFC 2181 §10.3 and breaks
        mail delivery for some senders. `A` second, to establish whether the target
        resolves at all.
        """
        mx = snapshot.get("MX")
        if mx is None or not mx.found:
            return

        targets = sorted(mx.records, key=lambda record: record.priority or 0)
        for record in targets[:MAX_MX_TARGETS]:
            target = record.value.rstrip(".")
            if not target or target == ".":
                # A null MX (RFC 7505) — the domain declares it accepts no mail. Not a
                # target to resolve, and DNS-010 reads it from the MX record itself.
                continue
            snapshot.add(await self._query(target, "CNAME", cache))
            snapshot.add(await self._query(target, "A", cache))

    async def _collect_deprecated(
        self, domain: str, cache: DNSQueryCache, snapshot: DNSSnapshot
    ) -> None:
        """Types whose presence is itself the finding. See `DEPRECATED_TYPES`."""
        for record_type in DEPRECATED_TYPES:
            snapshot.add(await self._query(domain, record_type, cache))

    async def _collect_recursion(self, cache: DNSQueryCache, snapshot: DNSSnapshot) -> None:
        """Ask up to two of the domain's own nameservers for the domain's own SOA.

        THE PASSIVE FORM OF AN OPEN-RESOLVER CHECK, and the design is the point.

        An open resolver is a property of a nameserver, so observing it requires
        talking to that nameserver. What makes this passive rather than abusive:

          * the query is for a record the server is AUTHORITATIVE for — the single most
            ordinary DNS transaction there is
          * recursion is not requested; `RD` is cleared. We read whether the server
            VOLUNTEERS recursion via the `RA` flag
          * nothing about an unrelated domain is asked, which is what an actual
            open-resolver abuse test does
          * no `ANY` query, no EDNS buffer stuffing, no response-size measurement

        Capped at two nameservers. A third would say nothing the first two did not.
        """
        ns = snapshot.get("NS")
        if ns is None or not ns.found:
            return

        for record in ns.records[:MAX_AUTHORITATIVE_PROBES]:
            nameserver = record.value.rstrip(".")
            if not nameserver:
                continue

            # The nameserver's own address, from the resolver — not a direct query yet.
            address_lookup = await self._query(nameserver, "A", cache)
            if not address_lookup.found:
                continue

            if not cache.try_acquire(f"{nameserver} RA", "SOA"):
                snapshot.add(cache.not_queried(f"{nameserver} (RA probe)", "SOA"))
                continue

            probe = await self._resolver.query_authoritative(
                address_lookup.records[0].value, snapshot.domain, "SOA"
            )
            # Stored under the nameserver's name so DNS-012 can attribute the flag.
            snapshot.add(
                DNSLookup(
                    name=f"{nameserver} (RA probe)",
                    record_type="SOA",
                    status=probe.status,
                    records=probe.records,
                    resolver=probe.resolver,
                    error=probe.error,
                    recursion_available=probe.recursion_available,
                )
            )

    # ── One query ─────────────────────────────────────────────────────

    async def _query(self, name: str, record_type: str, cache: DNSQueryCache) -> DNSLookup:
        """Cached, budgeted, and never raising."""
        cached = cache.get(name, record_type)
        if cached is not None:
            return cached

        if not cache.try_acquire(name, record_type):
            return cache.not_queried(name, record_type)

        lookup = await self._resolver.query(name, record_type)
        if lookup.status is DNSStatus.OK:
            logger.debug(
                "dns_record_found",
                name=name,
                type=record_type,
                count=len(lookup.records),
                authenticated=lookup.authenticated,
            )
        return cache.store(lookup)


__all__ = [
    "APEX_TYPES",
    "DEPRECATED_TYPES",
    "MAX_AUTHORITATIVE_PROBES",
    "MAX_MX_TARGETS",
    "WILDCARD_PROBE_LABEL",
    "DNSCollector",
]
