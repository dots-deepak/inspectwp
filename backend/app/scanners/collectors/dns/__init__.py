"""DNS collection — the only part of the scanner that makes DNS queries.

PURPOSE
    Gather the DNS evidence the twelve `DNS-*` rules judge.

WHY IT IS A COLLECTOR
    `BaseRule` has no resolver, exactly as it has no HTTP client. A rule that could
    query DNS itself would bypass the query ceiling, the per-scan cache and the phase
    timeout — and `tests/test_rules_dns.py` asserts structurally that none can.

WHAT IS DELIBERATELY IMPOSSIBLE HERE
    The Step 19 brief excludes zone transfers, subdomain enumeration, brute force,
    amplification testing and poisoning tests. Each is prevented by construction rather
    than by review:

      * `dns.zone` and `dns.query.xfr` are never imported. There is no interface
        through which a caller could request a transfer.
      * `ALLOWED_TYPES` omits `ANY`. It would collect everything in one response and is
        the amplification primitive — its efficiency is precisely why it is refused.
      * Every name queried is the apex, a fixed label (`_dmarc`, `_domainkey`), or a
        name the domain's own records pointed at. Two documented exceptions are argued
        for in `collector.py`: eight DKIM selectors that providers publish as defaults,
        and one fixed wildcard-probe label.
      * Nothing measures response size, and nothing sends a query designed to produce a
        large answer.

    The one query made directly to a customer's nameserver — DNS-012's `RA` flag read —
    asks that server for a record it is authoritative for, with recursion NOT requested.
    See `_collect_recursion` for why that is the passive form of the check.

FIVE FILES, AS THE BRIEF SPECIFIES
    `records.py`    the models, and the five DNS outcomes that must not be collapsed
    `resolver.py`   one query, and every failure mapped to an outcome
    `cache.py`      one answer per question per scan, and the query ceiling
    `helpers.py`    SPF, DMARC and DKIM parsing, and the selector list
    `collector.py`  the query plan

THE DISTINCTION THAT MATTERS MOST
    A DNS lookup has five outcomes, not two, and two of them mean "we do not know":

        NOERROR with answers   the record exists
        NOERROR, no answers    the name exists, this type does not   -> real absence
        NXDOMAIN               the name does not exist               -> real absence
        SERVFAIL               broken zone, or DNSSEC did not verify -> UNKNOWN
        TIMEOUT                no answer arrived                     -> UNKNOWN

    A rule that read `SERVFAIL` as absence would report "SPF missing" because a
    resolver was briefly unwell. `DNSLookup.conclusive` is the guard, and every rule in
    the pack checks it before reporting an absence.

BUDGETS ARE SEPARATE FROM THE HTTP ONE
    `RequestBudget` bounds HTTP requests to the customer's WEB SERVER.
    `DNSQueryCache` bounds DNS queries to a RESOLVER. They ask different things of
    different parties, and counting one against the other would mean a domain with many
    DKIM selectors got fewer file probes — a trade nobody chose.
"""

from app.scanners.collectors.dns.cache import MAX_DNS_QUERIES_PER_SCAN, DNSQueryCache
from app.scanners.collectors.dns.collector import (
    APEX_TYPES,
    DEPRECATED_TYPES,
    WILDCARD_PROBE_LABEL,
    DNSCollector,
)
from app.scanners.collectors.dns.helpers import (
    DKIM_MIN_KEY_BITS,
    DKIM_SELECTORS,
    SPF_MAX_LOOKUPS,
    DKIMKey,
    DMARCPolicy,
    SPFPolicy,
    count_spf_records,
    dkim_name,
    find_dmarc,
    find_spf,
    parse_dkim,
    parse_dmarc,
    parse_spf,
)
from app.scanners.collectors.dns.records import DNSLookup, DNSRecord, DNSSnapshot, DNSStatus
from app.scanners.collectors.dns.resolver import (
    ALLOWED_TYPES,
    DNS_PHASE_TIMEOUT_SECONDS,
    DNS_TIMEOUT_SECONDS,
    ScannerResolver,
    UnsupportedRecordType,
)

__all__ = [
    "ALLOWED_TYPES",
    "APEX_TYPES",
    "DEPRECATED_TYPES",
    "DKIM_MIN_KEY_BITS",
    "DKIM_SELECTORS",
    "DNS_PHASE_TIMEOUT_SECONDS",
    "DNS_TIMEOUT_SECONDS",
    "MAX_DNS_QUERIES_PER_SCAN",
    "SPF_MAX_LOOKUPS",
    "WILDCARD_PROBE_LABEL",
    "DKIMKey",
    "DMARCPolicy",
    "DNSCollector",
    "DNSLookup",
    "DNSQueryCache",
    "DNSRecord",
    "DNSSnapshot",
    "DNSStatus",
    "SPFPolicy",
    "ScannerResolver",
    "UnsupportedRecordType",
    "count_spf_records",
    "dkim_name",
    "find_dmarc",
    "find_spf",
    "parse_dkim",
    "parse_dmarc",
    "parse_spf",
]
