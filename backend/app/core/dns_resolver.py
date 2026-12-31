"""Bounded asynchronous DNS adapter using the machine-configured resolver."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal, Protocol

import dns.asyncresolver
import dns.exception
import dns.rdatatype
import dns.resolver


DNSStatus = Literal["answer", "no_answer", "nxdomain", "timeout", "resolver_error"]


@dataclass(frozen=True)
class DNSRecord:
    owner: str
    record_type: str
    value: str | None
    ttl_seconds: int
    summary: str | None = None
    value_length: int | None = None


@dataclass(frozen=True)
class DNSLookup:
    query_name: str
    query_type: str
    status: DNSStatus
    records: tuple[DNSRecord, ...] = ()
    canonical_name: str | None = None
    truncated: bool = False


class DNSResolver(Protocol):
    async def query(self, name: str, record_type: str) -> DNSLookup: ...


def _record_from_rdata(rrset, rdata) -> DNSRecord:
    record_type = dns.rdatatype.to_text(rrset.rdtype)
    owner = rrset.name.to_text().rstrip(".").lower()
    ttl = max(0, int(rrset.ttl))
    if record_type == "TXT":
        raw = b"".join(getattr(rdata, "strings", ()))
        text = raw.decode("utf-8", errors="replace")
        lowered = text.strip().lower()
        if lowered.split(maxsplit=1)[0:1] == ["v=spf1"]:
            mechanisms = [part.lower() for part in text.strip().split()]
            all_positions = [i for i, part in enumerate(mechanisms) if part in {"all", "+all", "-all", "~all", "?all"}]
            valid = len(all_positions) <= 1 and (not all_positions or all_positions[0] == len(mechanisms) - 1)
            qualifier = "no_all" if not all_positions else {
                "-all": "fail", "~all": "softfail", "?all": "neutral", "+all": "pass", "all": "pass"
            }[mechanisms[all_positions[0]]]
            summary = f"spf_policy_valid_{qualifier}" if valid else "spf_policy_invalid"
        elif lowered.startswith("v=dmarc1"):
            tags = {}
            valid = True
            for item in text.strip().split(";"):
                if not item.strip():
                    continue
                key, separator, value = item.partition("=")
                key = key.strip().lower()
                if not separator or not key or key in tags:
                    valid = False
                    continue
                tags[key] = value.strip().lower()
            policy = tags.get("p", "")
            valid = valid and tags.get("v", "").lower() == "dmarc1" and policy in {"none", "quarantine", "reject"}
            summary = f"dmarc_policy_{policy}_{'valid' if valid else 'invalid'}" if policy in {"none", "quarantine", "reject"} else f"dmarc_policy_invalid"
        elif lowered.startswith("v=dkim1") or " p=" in lowered:
            tags = {}
            valid = True
            for item in text.strip().split(";"):
                if not item.strip():
                    continue
                key, separator, value = item.partition("=")
                key = key.strip().lower()
                if not separator or not key or key in tags:
                    valid = False
                    continue
                tags[key] = value.strip()
            valid = valid and "p" in tags and bool(tags.get("p"))
            summary = "dkim_public_key_valid" if valid else "dkim_public_key_invalid"
        elif "verification" in lowered or "site-verification" in lowered:
            summary = "verification_record"
        else:
            summary = "other_txt_record"
        return DNSRecord(
            owner=owner,
            record_type=record_type,
            value=None,
            ttl_seconds=ttl,
            summary=summary,
            value_length=len(raw),
        )
    if record_type == "SOA":
        summary = (
            f"serial={rdata.serial};refresh={rdata.refresh};retry={rdata.retry};"
            f"expire={rdata.expire};minimum={rdata.minimum}"
        )
        return DNSRecord(owner, record_type, None, ttl, summary=summary)
    if record_type == "MX":
        value = f"{rdata.preference} {rdata.exchange.to_text().rstrip('.').lower()}"
        return DNSRecord(owner, record_type, value[:512], ttl)
    value = str(rdata)
    if len(value) > 512:
        value = value[:512]
    if record_type in {"CNAME", "NS", "PTR"}:
        value = value.rstrip(".").lower()
    return DNSRecord(owner, record_type, value, ttl)


class SystemDNSResolver:
    """Query only through the OS-configured recursive resolver with short timeouts."""

    def __init__(self, resolver=None, lifetime_seconds: float = 2.0) -> None:
        self._resolver = resolver
        self._configuration_failed = False
        if self._resolver is None:
            try:
                self._resolver = dns.asyncresolver.Resolver(configure=True)
            except dns.exception.DNSException:
                self._configuration_failed = True
        self._lifetime_seconds = lifetime_seconds

    async def query(self, name: str, record_type: str) -> DNSLookup:
        normalized_name = name.rstrip(".").lower()
        normalized_type = record_type.upper()
        if self._configuration_failed or self._resolver is None:
            return DNSLookup(normalized_name, normalized_type, "resolver_error")
        try:
            answer = await self._resolver.resolve(
                normalized_name,
                normalized_type,
                search=False,
                raise_on_no_answer=False,
                lifetime=self._lifetime_seconds,
            )
        except dns.resolver.NXDOMAIN:
            return DNSLookup(normalized_name, normalized_type, "nxdomain")
        except (dns.resolver.LifetimeTimeout, dns.exception.Timeout, asyncio.TimeoutError):
            return DNSLookup(normalized_name, normalized_type, "timeout")
        except (dns.resolver.NoNameservers, dns.resolver.NoResolverConfiguration):
            return DNSLookup(normalized_name, normalized_type, "resolver_error")
        except dns.exception.DNSException:
            return DNSLookup(normalized_name, normalized_type, "resolver_error")
        except OSError:
            return DNSLookup(normalized_name, normalized_type, "resolver_error")

        rrsets = list(answer.response.answer)
        if normalized_type in {"NS", "SOA"}:
            rrsets.extend(
                rrset for rrset in answer.response.authority
                if dns.rdatatype.to_text(rrset.rdtype) == normalized_type
            )
        if answer.rrset is not None and answer.rrset not in rrsets:
            rrsets.append(answer.rrset)
        total_records = sum(len(rrset) for rrset in rrsets)
        records: list[DNSRecord] = []
        for rrset in rrsets[:32]:
            for rdata in list(rrset)[:32 - len(records)]:
                records.append(_record_from_rdata(rrset, rdata))
                if len(records) >= 32:
                    break
            if len(records) >= 32:
                break
        canonical_name = answer.canonical_name.to_text().rstrip(".").lower()
        status: DNSStatus = "answer" if records else "no_answer"
        return DNSLookup(
            normalized_name,
            normalized_type,
            status,
            tuple(records),
            canonical_name if canonical_name != normalized_name else None,
            total_records > len(records),
        )
