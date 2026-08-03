"""DNS record and lookup models — what a query observed.

PURPOSE
    Represent the outcome of one DNS query, and the whole set a scan collected, in a
    form a rule can judge without knowing dnspython exists.

RESPONSIBILITIES
    Representation. It queries nothing and judges nothing.

ARCHITECTURE DECISIONS
    A FAILED LOOKUP IS A RESULT, NOT AN ABSENCE — and for DNS this matters more than
    anywhere else in the scanner, because the failure modes are numerous and they mean
    different things:

      NOERROR with answers   the record exists          -> judge it
      NOERROR, no answers    the NAME exists, the TYPE does not  -> a real absence
      NXDOMAIN               the NAME does not exist    -> a different absence
      SERVFAIL               the resolver or the zone is broken  -> WE DO NOT KNOW
      TIMEOUT                the query never completed  -> WE DO NOT KNOW

    The last two are the dangerous ones. A `SERVFAIL` for `_dmarc.example.com` looks
    exactly like "no DMARC record" if a rule only checks whether the answer list is
    empty — and reporting "DMARC missing" because a resolver hiccuped is a false
    positive on a domain that is correctly configured.

    So `DNSLookup.conclusive` exists, and every rule in the pack checks it before
    reporting an absence. `rules_skipped` then says honestly that a check did not run.

    SERVFAIL IS ALSO A DNSSEC SIGNAL, which is why it is recorded rather than
    discarded. A validating resolver returns SERVFAIL for a zone whose signatures do
    not verify — so a SERVFAIL on a domain that also has DNSKEY records means
    something quite specific, and DNS-001 says so.

    THE RESOLVER IS RECORDED ON EVERY LOOKUP. The Step 19 brief asks for it in
    evidence, and the reason is reproducibility: DNS answers differ by vantage point,
    so a finding a customer cannot reproduce from their own network is a finding they
    will dispute. Naming the resolver lets them repeat the query we made.

SECURITY CONSIDERATIONS
    TXT records carry SPF and DKIM material, not secrets, so values are recorded
    verbatim. A DKIM public key is public by design — that is the whole point of
    publishing it in DNS — so there is nothing to redact here.

FUTURE INTEGRATION
    A subdomain-takeover check would add a `CNAME` chain field. Nothing else about
    this model would change.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class DNSStatus(StrEnum):
    """Why a lookup ended as it did.

    FIVE MEMBERS, NOT A BOOLEAN. See ARCHITECTURE DECISIONS — collapsing these is how
    a resolver failure becomes a security finding.
    """

    #: The record exists and has answers.
    OK = "ok"
    #: The name exists; this record type does not. A genuine absence.
    NO_RECORDS = "no_records"
    #: The name does not exist at all. A different genuine absence.
    NXDOMAIN = "nxdomain"
    #: The resolver or the zone is broken. WE DO NOT KNOW.
    SERVFAIL = "servfail"
    #: The query never completed. WE DO NOT KNOW.
    TIMEOUT = "timeout"
    #: The query was never made — the budget refused it.
    NOT_QUERIED = "not_queried"


#: Statuses from which a rule may conclude a record is genuinely absent.
#:
#: `SERVFAIL` and `TIMEOUT` are deliberately excluded. A rule that treated them as
#: absence would report a missing SPF record because a resolver was briefly unwell.
_CONCLUSIVE_ABSENCE = frozenset({DNSStatus.NO_RECORDS, DNSStatus.NXDOMAIN})


@dataclass(frozen=True, slots=True)
class DNSRecord:
    """One record from an answer set."""

    #: The record's value as text — an address, a hostname, a TXT string.
    value: str
    ttl: int
    #: Set for MX. `None` for every other type.
    priority: int | None = None

    def __str__(self) -> str:  # pragma: no cover - display only
        return f"{self.priority} {self.value}" if self.priority is not None else self.value


@dataclass(slots=True)
class DNSLookup:
    """The outcome of one query.

    `name` and `record_type` together identify what was asked, which is what the
    brief's "Queried Record" evidence field means.
    """

    name: str
    record_type: str
    status: DNSStatus
    records: tuple[DNSRecord, ...] = ()
    #: The resolver that answered, for reproducibility. See ARCHITECTURE DECISIONS.
    resolver: str = ""
    #: The exception TYPE when one occurred. Never the message — a resolver error can
    #: carry internal addresses.
    error: str | None = None
    #: Whether the answer carried the AD (Authenticated Data) flag, meaning a
    #: validating resolver verified the DNSSEC chain. Read by DNS-001.
    authenticated: bool = False
    #: Whether the responding server advertised recursion. Read by DNS-012.
    recursion_available: bool = False
    queried_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def found(self) -> bool:
        """Whether the record exists with at least one answer."""
        return self.status is DNSStatus.OK and bool(self.records)

    @property
    def conclusive(self) -> bool:
        """Whether this lookup can support a finding — of presence OR of absence.

        THE GUARD EVERY RULE IN THE PACK CHECKS. A `SERVFAIL` or a timeout means the
        answer is unknown, and reporting "record missing" from an unknown is the
        pack's most likely false positive.
        """
        return self.status is DNSStatus.OK or self.status in _CONCLUSIVE_ABSENCE

    @property
    def absent(self) -> bool:
        """Whether the record is genuinely, verifiably absent."""
        return self.status in _CONCLUSIVE_ABSENCE or (
            self.status is DNSStatus.OK and not self.records
        )

    @property
    def values(self) -> tuple[str, ...]:
        return tuple(record.value for record in self.records)

    @property
    def min_ttl(self) -> int | None:
        """The shortest TTL in the answer set. Read by DNS-009."""
        return min((record.ttl for record in self.records), default=None)

    @property
    def max_ttl(self) -> int | None:
        return max((record.ttl for record in self.records), default=None)

    def to_evidence(self) -> dict[str, object]:
        """The evidence payload — the brief's five required fields.

        Queried record, returned value, resolver, TTL, timestamp.
        """
        return {
            "queried": f"{self.name} {self.record_type}",
            "status": self.status.value,
            "values": list(self.values),
            "resolver": self.resolver,
            "ttl": self.min_ttl,
            "authenticated": self.authenticated,
            "queried_at": self.queried_at.isoformat(),
        }


@dataclass(slots=True)
class DNSSnapshot:
    """Every lookup a scan performed, keyed by `(name, type)`.

    A MAPPING, because rules look records up by name and type. A list would make
    every rule write its own search, and the one that searched wrong would silently
    find nothing and report an absence.
    """

    domain: str
    lookups: dict[tuple[str, str], DNSLookup] = field(default_factory=dict)
    resolver: str = ""
    #: Queries the budget refused, so a scan that checked less can say which.
    skipped: list[str] = field(default_factory=list)

    def add(self, lookup: DNSLookup) -> None:
        self.lookups[(lookup.name.lower().rstrip("."), lookup.record_type.upper())] = lookup

    def get(self, record_type: str, name: str | None = None) -> DNSLookup | None:
        """One lookup. `name` defaults to the scanned domain."""
        key = ((name or self.domain).lower().rstrip("."), record_type.upper())
        return self.lookups.get(key)

    def found(self, record_type: str, name: str | None = None) -> bool:
        lookup = self.get(record_type, name)
        return lookup is not None and lookup.found

    def matching(self, prefix: str) -> list[DNSLookup]:
        """Every lookup whose name starts with `prefix` — used for DKIM selectors."""
        lowered = prefix.lower()
        return [lookup for (name, _), lookup in self.lookups.items() if name.startswith(lowered)]

    @property
    def queries_made(self) -> int:
        return sum(
            1 for lookup in self.lookups.values() if lookup.status is not DNSStatus.NOT_QUERIED
        )

    def to_summary(self) -> dict[str, object]:
        """What was asked and what came back, for the scan record."""
        return {
            "domain": self.domain,
            "resolver": self.resolver,
            "queries": self.queries_made,
            "skipped": list(self.skipped),
            "by_status": {
                status.value: sum(1 for lk in self.lookups.values() if lk.status is status)
                for status in DNSStatus
                if any(lk.status is status for lk in self.lookups.values())
            },
        }


__all__ = ["DNSLookup", "DNSRecord", "DNSSnapshot", "DNSStatus"]
