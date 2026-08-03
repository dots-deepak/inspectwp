"""DNS security rule pack — Step 19.

WHAT IS HERE
    Twelve rules in `RuleCategory.DNS`, covering the twelve checks the Step 19 brief
    named.

MAPPING FROM THE STEP 19 BRIEF
    Four ids already exist in SCANNER_CATALOG.md §7 with different meanings. Documented
    ids keep documented meanings; new checks are numbered above the range. Six of the
    brief's ids map one-to-one by coincidence.

      brief DNS-006 DNSSEC          -> DNS-001  (documented, Low)
      brief DNS-001 Missing SPF     -> DNS-002  (documented, Medium)
      brief DNS-004 Missing DMARC   -> DNS-003  (documented, Medium)
      brief DNS-003 Missing DKIM    -> DNS-004  (documented, Medium)
      brief DNS-002 Weak SPF        -> DNS-005  (new)
      brief DNS-005 Weak DMARC      -> DNS-006  (new)
      brief DNS-007 CAA missing     -> DNS-007  (new, same number)
      brief DNS-008 Wildcard        -> DNS-008  (new, same number)
      brief DNS-009 Long TTL        -> DNS-009  (new, same number)
      brief DNS-010 MX config       -> DNS-010  (new, same number)
      brief DNS-011 Deprecated      -> DNS-011  (new, same number)
      brief DNS-012 Open resolver   -> DNS-012  (new, same number)

    Recorded in ROADMAP.md.

THE DISTINCTION THE WHOLE PACK RESTS ON
    A DNS lookup has FIVE outcomes and two of them mean "we do not know":

        NOERROR with answers   the record exists
        NOERROR, no answers    the name exists, this type does not   -> real absence
        NXDOMAIN               the name does not exist               -> real absence
        SERVFAIL               broken zone, or DNSSEC did not verify -> UNKNOWN
        TIMEOUT                no answer arrived                     -> UNKNOWN

    A rule that read `SERVFAIL` as absence would report "SPF missing" at High confidence
    on a correctly configured domain, and the customer can see their own record. That is
    the pack's most damaging possible false positive.

    `DNSLookup.conclusive` is the guard. `DNSRule.applies_to` turns each rule's
    `required_lookups` into a SKIP, so a rule cannot forget it, and `rules_skipped` says
    honestly that a check did not run.

WHAT IS DELIBERATELY IMPOSSIBLE
    The brief excludes zone transfers, subdomain enumeration, brute force, amplification
    testing and poisoning tests. Each is prevented by construction — see
    `collectors/dns/__init__.py`. `dns.zone` is never imported, `ALLOWED_TYPES` omits
    `ANY`, and no rule holds a resolver.

    Two probes needed arguing for, and both are argued for where they live:

      * EIGHT DKIM SELECTORS. DNS cannot be enumerated under `_domainkey`, so checking
        documented provider defaults is the only passive approach. DNS-004 therefore
        reports at MEDIUM confidence and states that a custom selector would not be
        found — claiming High would assert something the method cannot establish.
      * ONE WILDCARD PROBE, a fixed synthetic label. One query, deterministic so two
        scans ask the same question. Asking several would be enumeration.

    DNS-012's open-resolver check reads the `RA` flag from a `SOA` query for the domain's
    OWN zone with recursion not requested. It reports the flag and names what it cannot
    know, because confirming openness would require the abuse test the brief forbids.

WHY ONE MISCONFIGURATION PRODUCES ONE FINDING
      * SPF absent            DNS-002. DNS-005 returns None
      * SPF present but weak  DNS-005. DNS-002 returns None
      * DMARC absent          DNS-003. DNS-006 returns None
      * DMARC present, weak   DNS-006. DNS-003 returns None
      * a stale `SPF` RR      DNS-011 names it; DNS-002 reports the missing TXT record
      * a null MX alone       nothing. It is the correct way to say "no mail"

PERFORMANCE — SCANNER_CATALOG.md §14
    No rule issues a query. The collector makes at most 25 under a ceiling of 30,
    memoised per scan so a lookup several rules want is asked once, with a five-second
    per-query timeout and a twenty-second ceiling on the whole phase.

    The DNS ceiling is SEPARATE from the HTTP probe budget: they bound different things
    asked of different parties, and counting one against the other would mean a domain
    with many DKIM selectors got fewer file probes.
"""

from app.scanners.rules.dns.dns_001_dnssec import DNSSECNotEnabled
from app.scanners.rules.dns.dns_002_spf_missing import SPFMissing
from app.scanners.rules.dns.dns_003_dmarc_missing import DMARCMissing
from app.scanners.rules.dns.dns_004_dkim_missing import DKIMMissing
from app.scanners.rules.dns.dns_005_weak_spf import WeakSPFPolicy
from app.scanners.rules.dns.dns_006_weak_dmarc import WeakDMARCPolicy
from app.scanners.rules.dns.dns_007_caa_missing import CAARecordMissing
from app.scanners.rules.dns.dns_008_wildcard import WildcardDNSRecord
from app.scanners.rules.dns.dns_009_long_ttl import LongDNSTTL
from app.scanners.rules.dns.dns_010_mx_configuration import MXMisconfiguration
from app.scanners.rules.dns.dns_011_deprecated_records import (
    DeprecatedDNSRecords,
)
from app.scanners.rules.dns.dns_012_open_resolver import OpenResolverDetection

__all__ = [
    "CAARecordMissing",
    "DKIMMissing",
    "DMARCMissing",
    "DNSSECNotEnabled",
    "DeprecatedDNSRecords",
    "LongDNSTTL",
    "MXMisconfiguration",
    "OpenResolverDetection",
    "SPFMissing",
    "WeakDMARCPolicy",
    "WeakSPFPolicy",
    "WildcardDNSRecord",
]
