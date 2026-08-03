"""`DNSQueryCache` — one answer per `(name, type)` per scan, and a query ceiling.

PURPOSE
    Stop a scan asking the same DNS question twice, and bound how many it may ask at
    all.

RESPONSIBILITIES
    Counting and memoising. It queries nothing.

ARCHITECTURE DECISIONS
    THE CACHE IS PER SCAN, NOT PER PROCESS, and that is a correctness decision rather
    than a memory one.

    A process-wide cache would serve one customer's answer to another customer's scan.
    Even with a correct TTL that is wrong for this product: two scans of the same
    domain minutes apart must be able to show that a record CHANGED, because a
    verification re-scan exists precisely to confirm a fix. A shared cache would
    report the stale answer and tell the customer their fix did not work.

    So the cache lives on the collector, for the duration of one scan, and dies with
    it. `ScannerHTTPClient` makes the same choice for the same reason.

    THE QUERY CEILING IS SEPARATE FROM THE HTTP REQUEST BUDGET, and mixing them would
    have been the easy mistake. They bound different things asked of different parties:

      `RequestBudget`   HTTP requests to the CUSTOMER'S WEB SERVER
      `DNSQueryCache`   DNS queries to a RESOLVER

    A DNS query is answered from cache most of the time, costs a UDP packet, and does
    not touch the customer's infrastructure at all. Counting one against the other
    would mean a domain with many DKIM selectors got fewer file probes, which is a
    trade nobody chose.

    Both are still bounded, because unbounded is how twenty-five queries becomes two
    hundred one reasonable-looking lookup at a time.

    EXHAUSTION IS RECORDED, NOT RAISED. A refused query becomes a `NOT_QUERIED`
    lookup, which is not `conclusive`, so every rule that needed it SKIPS. A scan that
    checked less says so through `rules_skipped` rather than through silence.

FUTURE INTEGRATION
    A subdomain-takeover check would add lookups against the same ceiling and would
    have to argue for the headroom, the way `known_files.py` and `server.py` do.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from app.scanners.collectors.dns.records import DNSLookup, DNSStatus

logger = structlog.get_logger(__name__)

#: DNS queries one scan may issue.
#:
#: THIRTY-FIVE, and the arithmetic is the argument:
#:
#:      8   apex records          A, AAAA, CNAME, MX, TXT, NS, SOA, CAA
#:      1   _dmarc TXT
#:      1   DNSKEY                for DNSSEC
#:      1   wildcard probe        one fixed synthetic label
#:      8   DKIM selectors        each tied to a named provider
#:      4   MX target resolution  two targets, CNAME + A each, for DNS-010
#:      2   deprecated types      SPF (RR 99) and HINFO
#:      4   authoritative RA      two nameservers, A lookup + probe each, for DNS-012
#:      ---
#:      29  worst case, 6 spare
#:
#: RAISED FROM THIRTY AFTER A LIVE CHECK. The original figure counted 25 because it
#: omitted the two lookups per MX target and the address lookup each nameserver needs
#: before it can be probed directly. A run against `paypal.com` — several nameservers,
#: several exchangers — spent 29 of 30, one query from silently skipping DNS-012.
#:
#: The lesson is not that the number was too small; it is that a budget derived from an
#: arithmetic sketch needs checking against a real domain with a large zone. Six spare is
#: room for that error, not room for another pack's queries.
#:
#: A CONSTANT, NOT A SETTING — the same choice as the per-domain scan ceiling and the
#: HTTP probe budget. A limit a deployment can raise is a limit that will be raised.
MAX_DNS_QUERIES_PER_SCAN = 35


@dataclass(slots=True)
class DNSQueryCache:
    """Memoises lookups and enforces the ceiling. One instance per scan."""

    limit: int = MAX_DNS_QUERIES_PER_SCAN
    spent: int = 0
    _answers: dict[tuple[str, str], DNSLookup] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.spent)

    @property
    def exhausted(self) -> bool:
        return self.remaining == 0

    @staticmethod
    def _key(name: str, record_type: str) -> tuple[str, str]:
        return name.lower().rstrip("."), record_type.upper()

    def get(self, name: str, record_type: str) -> DNSLookup | None:
        """A previously observed answer, or None.

        A HIT DOES NOT COST BUDGET. That is the point: `_dmarc` TXT and the apex TXT
        are both wanted by several rules, and asking twice would spend two of thirty
        for one piece of information.
        """
        return self._answers.get(self._key(name, record_type))

    def try_acquire(self, name: str, record_type: str) -> bool:
        """Claim one query. False when the ceiling is reached.

        NEVER RAISES — see ARCHITECTURE DECISIONS. The caller records a
        `NOT_QUERIED` lookup and moves on.
        """
        if self.exhausted:
            label = f"{name} {record_type.upper()}"
            self.skipped.append(label)
            logger.debug("dns_budget_exhausted", query=label, limit=self.limit)
            return False
        self.spent += 1
        return True

    def store(self, lookup: DNSLookup) -> DNSLookup:
        """Remember an answer and return it, so a caller can `return cache.store(...)`."""
        self._answers[self._key(lookup.name, lookup.record_type)] = lookup
        return lookup

    def not_queried(self, name: str, record_type: str) -> DNSLookup:
        """A lookup that never happened. NOT `conclusive`, so rules skip."""
        return self.store(
            DNSLookup(
                name=name,
                record_type=record_type.upper(),
                status=DNSStatus.NOT_QUERIED,
                error="budget_exhausted",
            )
        )

    def to_summary(self) -> dict[str, object]:
        return {
            "limit": self.limit,
            "spent": self.spent,
            "remaining": self.remaining,
            "cached": len(self._answers),
            "skipped": list(self.skipped),
        }


__all__ = ["MAX_DNS_QUERIES_PER_SCAN", "DNSQueryCache"]
