"""`ScannerResolver` — the only thing in the scanner that makes DNS queries.

PURPOSE
    Issue one DNS query and turn every possible outcome into a `DNSLookup`.

RESPONSIBILITIES
    Querying and outcome classification. It decides nothing about what a record means.

ARCHITECTURE DECISIONS
    IT NEVER RAISES. Every dnspython exception is mapped to a `DNSStatus`, because a
    DNS failure is an OBSERVATION rather than an error in this context — and one
    unresolvable name must not cost the other twenty lookups, for the same reason
    RULE_ENGINE.md §17 keeps one rule's failure from ending a scan.

    The mapping is the substance of this module:

      NoAnswer          -> NO_RECORDS   the name exists, this type does not
      NXDOMAIN          -> NXDOMAIN     the name does not exist
      NoNameservers     -> SERVFAIL     the zone is broken, or DNSSEC failed to verify
      LifetimeTimeout   -> TIMEOUT      no answer arrived in time
      anything else     -> SERVFAIL     unknown, and treated as unknown

    `SERVFAIL` IS NOT A SYNONYM FOR "ABSENT", and keeping them apart is why
    `DNSLookup.conclusive` exists. A validating resolver returns SERVFAIL for a zone
    whose DNSSEC signatures do not verify, so the status carries real information as
    well as uncertainty.

    ONE QUERY PER CALL, WITH A HARD LIFETIME. `lifetime` bounds the whole attempt
    including retries, so a nameserver that accepts a query and never answers cannot
    hold a scan open. A DNS query that takes longer than a few seconds is not going to
    succeed, and waiting longer only delays the scan.

    THE SYSTEM RESOLVER IS USED, NOT A PUBLIC ONE.
    dnspython's default reads the host's configuration. That is deliberate: querying
    `8.8.8.8` directly would give more consistent answers and would send every scanned
    customer's domain list to a third party. The deployment's own resolver is the right
    vantage point, and `DNSLookup.resolver` records which one answered so a finding is
    reproducible.

SECURITY CONSIDERATIONS
    THIS MODULE PERFORMS NO ZONE TRANSFER, NO SUBDOMAIN ENUMERATION, AND NO ANY
    QUERY. `query()` takes an exact name and an exact type. There is no interface here
    through which a caller could ask for a zone, and `dns.zone` is not imported — so
    the Step 19 brief's exclusions hold structurally rather than by review.

    An `ANY` query is the amplification primitive, and it is not reachable: the type is
    a string the caller supplies, and `collector.py` supplies only concrete types from
    a fixed list.

FUTURE INTEGRATION
    `query_authoritative` exists for DNS-012, which reads the `RA` flag from the
    domain's own nameservers. Nothing else needs it.
"""

from __future__ import annotations

import asyncio

import dns.asyncquery
import dns.asyncresolver
import dns.exception
import dns.flags
import dns.message
import dns.rdatatype
import dns.resolver
import structlog

from app.scanners.collectors.dns.records import DNSLookup, DNSRecord, DNSStatus

logger = structlog.get_logger(__name__)

#: Seconds for one query, including dnspython's own retries.
#:
#: FIVE. A DNS answer arrives in tens of milliseconds when it is going to arrive at
#: all; five seconds is generous for a slow authoritative server on another continent
#: and short enough that a black-holed nameserver costs the scan five seconds rather
#: than a minute.
DNS_TIMEOUT_SECONDS = 5.0

#: Seconds for the whole DNS phase of one scan.
#:
#: A BACKSTOP ABOVE THE PER-QUERY TIMEOUT. Twenty-five queries each taking the full
#: five seconds would be two minutes, which exceeds the scan ceiling on its own. This
#: bounds the phase so a domain whose nameservers are entirely unresponsive costs the
#: scan twenty seconds and then stops, with the remaining lookups recorded as
#: NOT_QUERIED rather than the scan timing out.
DNS_PHASE_TIMEOUT_SECONDS = 20.0

#: Types this scanner will ask for. `ANY` is deliberately absent.
#:
#: An `ANY` query returns every record at a name in one response, which is the
#: amplification primitive DNS reflection attacks use. It is also the efficient way to
#: collect everything — and that efficiency is exactly why it is refused here. The
#: Step 19 brief excludes amplification testing; issuing the query at all, even once
#: and benignly, is the shape of the thing being excluded.
ALLOWED_TYPES: frozenset[str] = frozenset(
    {
        "A",
        "AAAA",
        "CNAME",
        "MX",
        "TXT",
        "NS",
        "SOA",
        "CAA",
        "DNSKEY",
        "DS",
        "SPF",
        "HINFO",
    }
)


class UnsupportedRecordType(ValueError):
    """A caller asked for a type this scanner refuses.

    Raised rather than returned, because it is a PROGRAMMING error and not an
    observation about a domain. A rule cannot reach this — only `collector.py` chooses
    types, and it chooses from a fixed list.
    """


class ScannerResolver:
    """Issues DNS queries. See the module docstring."""

    __slots__ = ("_resolver", "_timeout")

    def __init__(
        self, *, timeout: float = DNS_TIMEOUT_SECONDS, nameservers: list[str] | None = None
    ) -> None:
        """`nameservers` overrides the system configuration. FOR TESTS ONLY.

        Production passes nothing and uses the deployment's own resolver — see
        ARCHITECTURE DECISIONS for why a public resolver is not used.
        """
        self._resolver = dns.asyncresolver.Resolver()
        self._resolver.lifetime = timeout
        self._resolver.timeout = timeout
        # Ask the resolver to report DNSSEC validation status. Harmless when the
        # resolver does not validate: the AD flag simply stays clear.
        self._resolver.use_edns(0, dns.flags.DO, 1232)
        if nameservers:
            self._resolver.nameservers = nameservers
        self._timeout = timeout

    @property
    def name(self) -> str:
        """Which resolver is in use, for the evidence field."""
        servers = self._resolver.nameservers
        return ", ".join(str(server) for server in servers) if servers else "system"

    async def query(self, name: str, record_type: str) -> DNSLookup:
        """One query. NEVER RAISES for a DNS-level failure.

        Raises `UnsupportedRecordType` for a type outside `ALLOWED_TYPES`, which is a
        programming error rather than something a domain can cause.
        """
        record_type = record_type.upper()
        if record_type not in ALLOWED_TYPES:
            raise UnsupportedRecordType(
                f"{record_type} is not queried by this scanner; ALLOWED_TYPES is a fixed list"
            )

        try:
            answer = await self._resolver.resolve(name, record_type, raise_on_no_answer=False)
        except dns.resolver.NXDOMAIN:
            return self._lookup(name, record_type, DNSStatus.NXDOMAIN)
        except dns.resolver.NoAnswer:
            return self._lookup(name, record_type, DNSStatus.NO_RECORDS)
        except dns.resolver.NoNameservers as exc:
            # The zone is broken, OR a validating resolver refused to return data
            # whose DNSSEC signatures did not verify. Both are SERVFAIL, and DNS-001
            # reads the distinction from whether DNSKEY records exist.
            return self._lookup(name, record_type, DNSStatus.SERVFAIL, error=type(exc).__name__)
        except dns.exception.Timeout as exc:
            return self._lookup(name, record_type, DNSStatus.TIMEOUT, error=type(exc).__name__)
        except dns.exception.DNSException as exc:
            # Unknown, and treated as unknown rather than as absence.
            logger.info("dns_query_failed", name=name, type=record_type, error=type(exc).__name__)
            return self._lookup(name, record_type, DNSStatus.SERVFAIL, error=type(exc).__name__)
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning("dns_query_unexpected", name=name, error=type(exc).__name__)
            return self._lookup(name, record_type, DNSStatus.SERVFAIL, error=type(exc).__name__)

        if answer.rrset is None or len(answer.rrset) == 0:
            return self._lookup(name, record_type, DNSStatus.NO_RECORDS)

        return self._lookup(
            name,
            record_type,
            DNSStatus.OK,
            records=tuple(self._records(answer)),
            authenticated=bool(
                answer.response is not None and answer.response.flags & dns.flags.AD
            ),
        )

    async def query_authoritative(
        self, nameserver_ip: str, name: str, record_type: str
    ) -> DNSLookup:
        """Ask ONE nameserver directly, and report whether it advertised recursion.

        USED ONLY BY DNS-012, and only for a record the server is authoritative for.
        See that rule for why this is the passive form of an open-resolver check: the
        query is `SOA` for the domain itself — the single most ordinary DNS transaction
        there is — and the `RA` flag comes free in the response header.

        RD IS EXPLICITLY CLEARED. The query does not ASK for recursion; it reads
        whether the server volunteers it. Asking would still not be abuse, but not
        asking makes the distinction unarguable.
        """
        record_type = record_type.upper()
        if record_type not in ALLOWED_TYPES:
            raise UnsupportedRecordType(record_type)

        request = dns.message.make_query(name, dns.rdatatype.from_text(record_type))
        # Recursion NOT desired — see the docstring.
        request.flags &= ~dns.flags.RD

        try:
            response = await dns.asyncquery.udp(request, nameserver_ip, timeout=self._timeout)
        except dns.exception.Timeout as exc:
            return self._lookup(
                name,
                record_type,
                DNSStatus.TIMEOUT,
                error=type(exc).__name__,
                resolver=nameserver_ip,
            )
        except Exception as exc:
            return self._lookup(
                name,
                record_type,
                DNSStatus.SERVFAIL,
                error=type(exc).__name__,
                resolver=nameserver_ip,
            )

        return self._lookup(
            name,
            record_type,
            DNSStatus.OK if response.answer else DNSStatus.NO_RECORDS,
            resolver=nameserver_ip,
            recursion_available=bool(response.flags & dns.flags.RA),
        )

    # ── Construction ──────────────────────────────────────────────────

    def _lookup(
        self,
        name: str,
        record_type: str,
        status: DNSStatus,
        *,
        records: tuple[DNSRecord, ...] = (),
        error: str | None = None,
        authenticated: bool = False,
        recursion_available: bool = False,
        resolver: str | None = None,
    ) -> DNSLookup:
        return DNSLookup(
            name=name,
            record_type=record_type,
            status=status,
            records=records,
            resolver=resolver or self.name,
            error=error,
            authenticated=authenticated,
            recursion_available=recursion_available,
        )

    @staticmethod
    def _records(answer) -> list[DNSRecord]:
        """Flatten an answer into `DNSRecord` values.

        TXT strings are joined without a separator, which is what RFC 7208 §3.3
        requires: a long SPF record is split into multiple character-strings and a
        consumer must concatenate them. Joining with a space would corrupt the policy
        and could turn a valid `-all` into an unparseable one.
        """
        ttl = answer.rrset.ttl
        results: list[DNSRecord] = []

        for item in answer:
            if hasattr(item, "strings"):
                value = b"".join(item.strings).decode("utf-8", errors="replace")
            elif hasattr(item, "preference") and hasattr(item, "exchange"):
                exchange = str(item.exchange)
                # A NULL MX (RFC 7505) is the root label, and it means "this domain
                # accepts no mail" — a deliberate, correct configuration that
                # `example.com` itself publishes. Stripping the dot would leave an
                # empty string, which is indistinguishable from a parse failure, so the
                # root is preserved verbatim and DNS-010 reads it as the null MX.
                results.append(
                    DNSRecord(
                        value="." if exchange == "." else exchange.rstrip("."),
                        ttl=ttl,
                        priority=int(item.preference),
                    )
                )
                continue
            else:
                value = item.to_text().strip('"')
            results.append(DNSRecord(value=value, ttl=ttl))

        return results


async def with_phase_timeout(coro, *, seconds: float = DNS_PHASE_TIMEOUT_SECONDS):
    """Run the DNS phase under a wall-clock ceiling.

    Returns `None` on timeout rather than raising, so the collector records the
    lookups it managed and the rules skip the rest — a domain whose nameservers are
    entirely unresponsive costs the scan twenty seconds, not the whole scan budget.
    """
    try:
        async with asyncio.timeout(seconds):
            return await coro
    except TimeoutError:
        logger.warning("dns_phase_timeout", seconds=seconds)
        return None


__all__ = [
    "ALLOWED_TYPES",
    "DNS_PHASE_TIMEOUT_SECONDS",
    "DNS_TIMEOUT_SECONDS",
    "ScannerResolver",
    "UnsupportedRecordType",
    "with_phase_timeout",
]
