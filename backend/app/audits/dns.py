"""Bounded DNS observations for one normalized host name."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import time
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.core.dns_resolver import DNSLookup, DNSRecord, DNSResolver
from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.target import normalize_target


MAX_ANSWERS = 64
MAX_RECORDS_PER_QUERY = 8
MAX_PTR_ADDRESSES = 8
QUERY_TIMEOUT_SECONDS = 2.5
QUERY_TYPES = ("A", "AAAA", "NS", "SOA", "MX", "TXT")
MAX_QUERY_COUNT = len(QUERY_TYPES) + 4 + MAX_PTR_ADDRESSES


class DNSRecordObservation(BaseModel):
    owner: str
    record_type: str
    value: str | None = None
    ttl_seconds: int = Field(ge=0)
    summary: str | None = None
    value_length: int | None = Field(default=None, ge=0)


class DNSQueryObservation(BaseModel):
    query_name: str
    query_type: str
    status: Literal["answer", "no_answer", "nxdomain", "timeout", "resolver_error"]


class DNSObservation(BaseModel):
    query_scope: Literal["exact_host", "target_host_and_mail_domain", "ip_reverse_only"] = "target_host_and_mail_domain"
    is_ip_literal: bool
    records: list[DNSRecordObservation] = Field(default_factory=list)
    queries: list[DNSQueryObservation] = Field(default_factory=list)
    cname_chain: list[str] = Field(default_factory=list)
    ptr_results: list[dict[str, object]] = Field(default_factory=list)
    query_count: int = Field(ge=0)
    query_limit: int = Field(ge=0)
    records_truncated: bool = False
    ptr_queries_skipped: int = Field(ge=0)
    cname_chain_truncated: bool = False
    non_public_address_count: int = Field(ge=0)
    cname_loop_observed: bool = False
    cname_address_conflict: bool = False
    email_domain: str | None = None
    email_domain_source: str | None = None
    dkim_selector_checked: bool = False


class DNSAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: DNSObservation


async def _query_bounded(resolver: DNSResolver, name: str, record_type: str) -> DNSLookup:
    try:
        return await asyncio.wait_for(
            resolver.query(name, record_type), timeout=QUERY_TIMEOUT_SECONDS
        )
    except (TimeoutError, asyncio.TimeoutError):
        return DNSLookup(name, record_type, "timeout")
    except Exception:
        return DNSLookup(name, record_type, "resolver_error")


def _is_public_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return address.is_global and getattr(address, "ipv4_mapped", None) is None


def _safe_dns_name(value: str) -> bool:
    normalized = value.rstrip(".").lower()
    return bool(
        len(normalized) <= 253
        and "." in normalized
        and re.fullmatch(r"[a-z0-9.-]+", normalized)
        and not normalized.endswith((".local", ".internal", ".localhost"))
    )


def _safe_dns_owner(value: str) -> bool:
    normalized = value.rstrip(".").lower()
    return bool(
        len(normalized) <= 253
        and "." in normalized
        and re.fullmatch(r"[a-z0-9_-]+(?:\.[a-z0-9-]+)+", normalized)
        and not normalized.endswith((".local", ".internal", ".localhost"))
    )


def _safe_records(records: list[DNSRecord]) -> tuple[list[DNSRecordObservation], list[str], int]:
    safe: list[DNSRecordObservation] = []
    public_addresses: list[str] = []
    non_public_count = 0
    for record in records[:MAX_ANSWERS]:
        value = record.value
        summary = record.summary
        if record.record_type in {"A", "AAAA"} and value is not None:
            if _is_public_address(value):
                public_addresses.append(value)
            else:
                non_public_count += 1
                value = None
                summary = "non_public_address_redacted"
        if record.record_type == "CNAME" and value:
            if not _safe_dns_name(value):
                value = None
                summary = "non_public_name_redacted"
        if record.record_type in {"NS", "PTR"} and value and not _safe_dns_name(value):
            value = None
            summary = "non_public_name_redacted"
        if record.record_type == "MX" and value:
            preference, _, exchange = value.partition(" ")
            if not _safe_dns_name(exchange):
                value = f"{preference} [redacted]"
                summary = "non_public_name_redacted"
        safe.append(
            DNSRecordObservation(
                owner=record.owner[:253] if (
                    _safe_dns_owner(record.owner) if record.record_type == "TXT"
                    else _safe_dns_name(record.owner)
                ) else "[redacted]",
                record_type=record.record_type,
                value=value,
                ttl_seconds=record.ttl_seconds,
                summary=summary,
                value_length=record.value_length,
            )
        )
    return safe, list(dict.fromkeys(public_addresses)), non_public_count


def _cname_details(host: str, records: list[DNSRecord]) -> tuple[list[str], bool, bool, bool]:
    links: dict[str, list[str]] = {}
    for record in records:
        if record.record_type == "CNAME" and record.value:
            links.setdefault(record.owner.rstrip(".").lower(), []).append(
                record.value.rstrip(".").lower()
            )
    chain: list[str] = []
    current = host
    seen = {current}
    loop = False
    truncated = False
    while current in links and len(chain) < 8:
        targets = list(dict.fromkeys(links[current]))
        if len(targets) != 1:
            return chain, loop, True, truncated
        current = targets[0]
        if not _safe_dns_name(current):
            chain.append("[redacted]")
            break
        if current in seen:
            loop = True
            break
        seen.add(current)
        chain.append(current)
    if len(chain) >= 8 and current in links:
        truncated = True
    address_owners = {
        record.owner.rstrip(".").lower()
        for record in records
        if record.record_type in {"A", "AAAA"}
    }
    conflict = any(owner in address_owners for owner in links)
    return chain, loop, conflict, truncated


def _finding(
    check_id: str,
    title: str,
    status: str,
    severity: str,
    value: dict[str, object],
    observed: str,
    limitations: list[str] | None = None,
    confidence: str = "high",
    recommendation: str | None = None,
) -> FindingResult:
    return FindingResult(
        check_id=check_id,
        title=title,
        status=status,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        confidence=confidence,  # type: ignore[arg-type]
        value=value,
        evidence=[{"source": "dns_response", "observed": observed}],
        recommendation=recommendation,
        limitations=limitations or ["Only records for the exact normalized target host were queried."],
    )


async def analyze_dns(
    hostname: str,
    resolver: DNSResolver,
    requested_url: str,
    email_domain: str | None = None,
    email_domain_source: str = "exact_target_host",
    dkim_selector: str | None = None,
    started_at: datetime | None = None,
) -> DNSAuditResponse:
    started = started_at or datetime.now(timezone.utc)
    scan_started = time.perf_counter()
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None
    query_semaphore = asyncio.Semaphore(4)

    async def run_query(name: str, record_type: str) -> DNSLookup:
        async with query_semaphore:
            return await _query_bounded(resolver, name, record_type)

    if literal_ip is None:
        initial = await asyncio.gather(
            *(run_query(hostname, record_type) for record_type in QUERY_TYPES)
        )
    else:
        initial = []

    selected_email_domain = email_domain or hostname
    mail_lookups: list[DNSLookup] = []
    if literal_ip is None:
        mail_names: list[tuple[str, str]] = []
        if selected_email_domain != hostname:
            mail_names.extend([(selected_email_domain, "MX"), (selected_email_domain, "TXT")])
        mail_names.append((f"_dmarc.{selected_email_domain}", "TXT"))
        if dkim_selector:
            mail_names.append((f"{dkim_selector}._domainkey.{selected_email_domain}", "TXT"))
        mail_lookups = await asyncio.gather(*(
            run_query(name, record_type) for name, record_type in mail_names
        ))

    all_records = [record for lookup in initial + mail_lookups for record in lookup.records]
    selected_records = [
        record for lookup in initial + mail_lookups for record in lookup.records[:MAX_RECORDS_PER_QUERY]
    ]
    selected_records = list(dict.fromkeys(selected_records))
    unique_records: list[DNSRecord] = []
    record_keys: set[tuple[str, str, str | None, int]] = set()
    for record in all_records:
        key = (record.owner, record.record_type, record.value, record.ttl_seconds)
        if key not in record_keys:
            record_keys.add(key)
            unique_records.append(record)
    cname_chain, cname_loop, cname_conflict, cname_chain_truncated = _cname_details(
        hostname, unique_records
    )
    safe_records, _, _ = _safe_records(selected_records)
    address_records = [record for record in unique_records if record.record_type in {"A", "AAAA"}]
    public_addresses = list(dict.fromkeys(
        record.value for record in address_records
        if record.value and _is_public_address(record.value)
    ))
    non_public_count = sum(
        not _is_public_address(record.value or "") for record in address_records
    )

    ptr_results: list[dict[str, object]] = []
    ptr_lookups: list[DNSLookup] = []
    if literal_ip is not None and literal_ip.is_global:
        public_addresses = [literal_ip.compressed]
    ptr_addresses = public_addresses[:MAX_PTR_ADDRESSES]
    ptr_queries_skipped = max(0, len(public_addresses) - len(ptr_addresses))
    if ptr_addresses:
        ptr_lookups = await asyncio.gather(*(
            run_query(ipaddress.ip_address(address).reverse_pointer, "PTR")
            for address in ptr_addresses
        ))
    for address, ptr_lookup in zip(ptr_addresses, ptr_lookups):
        ptr_values = [
            record.value for record in ptr_lookup.records
            if record.record_type == "PTR" and record.value and _safe_dns_name(record.value)
        ]
        redacted_ptr_count = sum(
            record.record_type == "PTR" and bool(record.value) and not _safe_dns_name(record.value)
            for record in ptr_lookup.records
        )
        ptr_results.append({
            "address": address,
            "status": ptr_lookup.status,
            "hostnames": list(dict.fromkeys(ptr_values))[:16],
            "redacted_name_count": redacted_ptr_count,
            "ttl_seconds": [
                record.ttl_seconds
                for record in ptr_lookup.records
                if record.record_type == "PTR"
            ][:16],
        })

    lookups = initial + mail_lookups + ptr_lookups
    query_results = [
        DNSQueryObservation(
            query_name=lookup.query_name[:253],
            query_type=lookup.query_type,
            status=lookup.status,
        )
        for lookup in lookups[:MAX_ANSWERS]
    ]
    ptr_records = [record for lookup in ptr_lookups for record in lookup.records]
    safe_ptr, _, _ = _safe_records(ptr_records)
    initial_record_count = len(safe_records)
    records_truncated = any(
        lookup.truncated or len(lookup.records) > MAX_RECORDS_PER_QUERY
        for lookup in initial
    ) or any(
        lookup.truncated or len(lookup.records) > MAX_RECORDS_PER_QUERY
        for lookup in ptr_lookups
    )
    records_truncated = records_truncated or len(safe_ptr) > MAX_ANSWERS - initial_record_count
    safe_records.extend(
        safe_ptr[:MAX_ANSWERS - len(safe_records)]
    )
    query_failures = sum(lookup.status in {"timeout", "resolver_error"} for lookup in lookups)
    module_status = (
        "failed" if lookups and query_failures == len(lookups)
        else "partial" if query_failures
        else "completed"
    )
    duration = max(0, int((time.perf_counter() - scan_started) * 1000))

    if literal_ip is not None:
        dns01_status = "not_applicable"
        dns02_status = "not_applicable"
    else:
        address_statuses = [lookup.status for lookup in initial[:2]]
        have_addresses = any(
            record.record_type in {"A", "AAAA"} and record.value is not None
            for record in safe_records
        )
        address_query_failed = any(
            status in {"timeout", "resolver_error"} for status in address_statuses
        )
        dns01_status = (
            "info" if have_addresses or cname_chain or non_public_count
            else "error" if address_query_failed
            else "unknown"
        )
        dns02_status = (
            "info"
            if any(record.record_type in {"NS", "SOA", "MX", "TXT"} for record in safe_records)
            else "unknown"
        )

    a_values = [
        record.value for record in safe_records
        if record.record_type == "A" and record.value
    ]
    aaaa_values = [
        record.value for record in safe_records
        if record.record_type == "AAAA" and record.value
    ]
    selected_dns_records = [
        record for record in safe_records
        if record.record_type in {"NS", "SOA", "MX", "TXT"}
    ]
    dns02_values = {
        "ns": [
            record.value for record in selected_dns_records
            if record.record_type == "NS" and record.value
        ],
        "soa": [record.summary or record.value for record in selected_dns_records if record.record_type == "SOA"],
        "mx": [
            record.value for record in selected_dns_records
            if record.record_type == "MX" and record.value
        ],
        "txt": [
            {
                "summary": record.summary,
                "value_length": record.value_length,
                "ttl_seconds": record.ttl_seconds,
            }
            for record in selected_dns_records
            if record.record_type == "TXT"
        ],
    }
    dns_consistency_issue = bool(non_public_count or cname_loop or cname_conflict)
    scan_status = (
        "failed" if module_status == "failed"
        else "partial" if module_status == "partial"
        else "completed"
    )

    findings = [
        _finding(
            "DNS-01", "A, AAAA and CNAME observations", dns01_status,
            "info" if dns01_status == "info" else "none" if dns01_status == "not_applicable" else "low",
            {"a": a_values,
             "aaaa": aaaa_values,
             "address_record_count": len(address_records),
             "cname_chain": cname_chain,
             "cname_chain_truncated": cname_chain_truncated,
             "ttls_seconds": [
                 record.ttl_seconds for record in safe_records
                 if record.record_type in {"A", "AAAA", "CNAME"}
             ]},
            f"Observed {len(address_records)} address records and {len(cname_chain)} CNAME hops.",
            ["Only exact-host answers are included; no registrable-domain inference was performed."],
        ),
        _finding(
            "DNS-02", "Zone and mail-domain DNS observations", dns02_status,
            "info" if dns02_status == "info" else "none",
            dns02_values,
            f"Observed {len(selected_dns_records)} selected records for the exact target host.",
            ["TXT content is summarized and redacted. The mail-domain query scope is reported separately; no registrable-domain inference is performed."],
        ),
        _finding(
            "DNS-03", "Reverse DNS for observed public addresses", "info" if ptr_results else "unknown",
            "info" if ptr_results else "none",
            {"ptr_results": ptr_results, "queries_skipped_by_limit": ptr_queries_skipped},
            f"Queried PTR only for {len(ptr_results)} observed globally routable address(es); skipped {ptr_queries_skipped} due to the query limit.",
            ["PTR results are hints and do not establish site hosting or ownership."],
        ),
        _finding(
            "DNS-04", "Address and alias consistency",
            "warning" if dns_consistency_issue else "info" if safe_records else "unknown",
            "medium" if dns_consistency_issue else "info" if safe_records else "none",
            {"non_public_address_count": non_public_count, "cname_loop_observed": cname_loop,
             "cname_address_conflict": cname_conflict,
             "has_ipv4": any(record.record_type == "A" and record.value for record in safe_records),
             "has_ipv6": any(record.record_type == "AAAA" and record.value for record in safe_records)},
            (
                f"Found {non_public_count} non-public address answer(s), "
                f"CNAME loop={cname_loop}, and alias/address conflict={cname_conflict}."
            ),
        ),
    ]

    mail_records = [
        record for lookup in initial + mail_lookups for record in lookup.records
        if record.record_type == "TXT" and record.owner.rstrip(".").lower() == selected_email_domain
    ]
    spf = [record for record in mail_records if record.summary and record.summary.startswith("spf_policy")]
    dmarc_lookup = next((lookup for lookup in mail_lookups if lookup.query_name == f"_dmarc.{selected_email_domain}"), None)
    dmarc = [record for lookup in ([dmarc_lookup] if dmarc_lookup else []) for record in lookup.records if record.record_type == "TXT" and record.summary and record.summary.startswith("dmarc_policy")]
    mx_records = [
        record for record in unique_records + [record for lookup in mail_lookups for record in lookup.records]
        if record.record_type == "MX" and record.owner.rstrip(".").lower() == selected_email_domain
    ]
    mx_valid = bool(mx_records) and all(
        record.value and record.value.split(" ", 1)[0].isdigit() and _safe_dns_name(record.value.split(" ", 1)[-1])
        for record in mx_records
    )
    findings.extend([
        _finding("MAIL-01", "SPF sender policy", "unknown" if any(x.status in {"timeout", "resolver_error"} for x in initial + mail_lookups if x.query_type == "TXT" and x.query_name == selected_email_domain) else "fail" if not spf else "warning" if len(spf) > 1 or any(r.summary == "spf_policy_invalid" or r.summary == "spf_policy_valid_no_all" or r.summary == "spf_policy_valid_softfail" or r.summary == "spf_policy_valid_neutral" or r.summary == "spf_policy_valid_pass" for r in spf) else "pass",
                 "medium" if len(spf) > 1 or any(r.summary == "spf_policy_invalid" for r in spf) else "low" if not spf else "info",
                 {"record_count": len(spf), "present": bool(spf), "validity": [r.summary for r in spf], "all_qualifier": [r.summary.removeprefix("spf_policy_valid_") for r in spf if r.summary and r.summary.startswith("spf_policy_valid_")], "domain": selected_email_domain},
                 f"Found {len(spf)} SPF record(s) at the selected mail domain.",
                 ["SPF syntax checks are basic and do not evaluate DNS-lookup limits or policy authorization."],
                 recommendation="Review the SPF all mechanism; `-all` is strictest, while `~all`, `?all`, `+all`, or no all mechanism are weaker." if any(r.summary in {"spf_policy_valid_no_all", "spf_policy_valid_softfail", "spf_policy_valid_neutral", "spf_policy_valid_pass"} for r in spf) else None),
        _finding("MAIL-02", "DMARC policy", "unknown" if dmarc_lookup and dmarc_lookup.status in {"timeout", "resolver_error"} else "fail" if not dmarc else "warning" if len(dmarc) > 1 or any(r.summary and "invalid" in r.summary for r in dmarc) or any(r.summary == "dmarc_policy_none_valid" for r in dmarc) else "pass",
                 "medium" if not dmarc or len(dmarc) > 1 or any(r.summary and "invalid" in r.summary for r in dmarc) else "low" if any(r.summary == "dmarc_policy_none_valid" for r in dmarc) else "info",
                 {"record_count": len(dmarc), "present": bool(dmarc), "policy": [r.summary for r in dmarc], "policy_mode": [r.summary.removeprefix("dmarc_policy_").removesuffix("_valid") for r in dmarc if r.summary and r.summary.startswith("dmarc_policy_")], "domain": selected_email_domain},
                 f"Found {len(dmarc)} DMARC record(s) at _dmarc.{selected_email_domain}.",
                 ["Reporting destinations and raw TXT content are redacted."],
                 recommendation="DMARC p=none monitors mail but does not ask receivers to quarantine or reject failures. Consider moving to quarantine/reject after reviewing reports." if any(r.summary == "dmarc_policy_none_valid" for r in dmarc) else None),
        _finding("MAIL-03", "DKIM selector record", "unknown" if not dkim_selector else "unknown" if not mail_lookups or mail_lookups[-1].status in {"timeout", "resolver_error"} else "pass" if mail_lookups[-1].records and any(r.summary == "dkim_public_key_valid" for r in mail_lookups[-1].records) else "warning" if mail_lookups[-1].records else "fail",
                 "none" if not dkim_selector else "info" if mail_lookups and any(r.summary == "dkim_public_key_valid" for r in mail_lookups[-1].records) else "low",
                 {"selector_supplied": bool(dkim_selector), "selector": dkim_selector, "record_present": bool(dkim_selector and mail_lookups and mail_lookups[-1].records), "basic_key_tags_valid": bool(dkim_selector and mail_lookups and any(r.summary == "dkim_public_key_valid" for r in mail_lookups[-1].records))},
                 "DKIM is unknown because no selector was supplied." if not dkim_selector else f"Checked the supplied selector under {selected_email_domain}.",
                 ["No selector guessing or enumeration is performed; this does not validate signature operation."]),
        _finding("MAIL-04", "Mail exchanger records", "unknown" if any(x.status in {"timeout", "resolver_error"} for x in initial + mail_lookups if x.query_type == "MX" and x.query_name == selected_email_domain) else "fail" if not mx_records else "pass" if mx_valid else "warning",
                 "medium" if not mx_records or not mx_valid else "info",
                 {"record_count": len(mx_records), "present": bool(mx_records), "format_valid": mx_valid, "domain": selected_email_domain},
                 f"Found {len(mx_records)} MX record(s) for the selected mail domain.",
                 ["MX presence does not confirm mail delivery; no SMTP connection is attempted."]),
    ])
    hosting_names = list(dict.fromkeys(
        [*cname_chain]
        + [record.value for record in unique_records if record.record_type == "NS" and record.value and _safe_dns_name(record.value)]
        + [name for result in ptr_results for name in result["hostnames"] if isinstance(name, str)]
    ))
    findings.append(_finding(
        "HOST-01", "DNS-derived hosting and network hints",
        "info" if hosting_names else "unknown",
        "info" if hosting_names else "none",
        {"names": hosting_names[:24], "evidence_types": list(dict.fromkeys(
            (["cname"] if cname_chain else [])
            + (["nameserver"] if any(r.record_type == "NS" for r in unique_records) else [])
            + (["ptr"] if ptr_results else [])
        )), "confidence": "low" if hosting_names else "unknown", "region": None},
        f"Observed {len(hosting_names)} DNS-derived hosting/network name hint(s).",
        ["Names may identify a CDN, DNS provider or reverse-DNS operator, not the origin host; no provider database or geolocation source is used."],
        confidence="low" if hosting_names else "unknown",
    ))

    safe_requested_url = normalize_target(requested_url).redacted_url
    return DNSAuditResponse(
        target=TargetResult(requested_url=safe_requested_url, final_url=None),
        scan=ScanResult(
            started_at=started,
            duration_ms=duration,
            status=scan_status,
        ),
        module=ModuleResult(
            id="dns",
            status=module_status,
            duration_ms=duration,
            findings=findings,
            errors=["One or more DNS queries timed out or failed safely."] if query_failures else [],
        ),
        observation=DNSObservation(
            query_scope="ip_reverse_only" if literal_ip is not None else "target_host_and_mail_domain",
            is_ip_literal=literal_ip is not None,
            records=safe_records,
            queries=query_results,
            cname_chain=cname_chain,
            ptr_results=ptr_results,
            query_count=len(lookups),
            query_limit=MAX_QUERY_COUNT,
            records_truncated=records_truncated,
            ptr_queries_skipped=ptr_queries_skipped,
            cname_chain_truncated=cname_chain_truncated,
            non_public_address_count=non_public_count,
            cname_loop_observed=cname_loop,
            cname_address_conflict=cname_conflict,
            email_domain=selected_email_domain if literal_ip is None else None,
            email_domain_source=email_domain_source if literal_ip is None else None,
            dkim_selector_checked=bool(dkim_selector),
        ),
    )
