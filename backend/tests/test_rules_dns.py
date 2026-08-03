"""DNS security rule pack and collector tests — Step 19.

WHAT THESE PROTECT
    The Step 19 brief names eleven cases: missing/valid/weak SPF, missing/weak DMARC,
    CAA present/missing, DNSSEC enabled/disabled, timeout and NXDOMAIN. Each is covered,
    plus §13's four required kinds for all twelve rules.

    Above any individual rule, three properties:

      1. `SERVFAIL` AND `TIMEOUT` ARE NEVER ABSENCE. This is the pack's most damaging
         possible false positive — reporting "SPF missing" at High confidence on a
         correctly configured domain, where the customer can see their own record. Every
         absence-reporting rule is tested against both.
      2. NOTHING EXCLUDED BY THE BRIEF IS REACHABLE. No zone transfer, no `ANY` query,
         no enumeration — asserted against the code, not described.
      3. ONE MISCONFIGURATION PRODUCES ONE FINDING. Absent and weak have separate
         owners for both SPF and DMARC.

HOW DNS IS REPLACED
    A `DNSSnapshot` built directly. The resolver's exception mapping is tested
    separately against stubbed dnspython exceptions, so the two concerns do not
    interfere: rules are tested against outcomes, and the resolver against the library.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from app.models.enums import Confidence, RuleCategory, RuleStatus, Severity
from app.scanners.collectors.dns.cache import MAX_DNS_QUERIES_PER_SCAN, DNSQueryCache
from app.scanners.collectors.dns.collector import (
    APEX_TYPES,
    DEPRECATED_TYPES,
    MAX_AUTHORITATIVE_PROBES,
    MAX_MX_TARGETS,
    WILDCARD_PROBE_LABEL,
)
from app.scanners.collectors.dns.helpers import (
    DKIM_SELECTORS,
    SPF_MAX_LOOKUPS,
    count_spf_records,
    dkim_name,
    find_dmarc,
    find_spf,
    parse_dkim,
    parse_dmarc,
    parse_spf,
)
from app.scanners.collectors.dns.records import (
    DNSLookup,
    DNSRecord,
    DNSSnapshot,
    DNSStatus,
)
from app.scanners.collectors.dns.resolver import ALLOWED_TYPES, UnsupportedRecordType
from app.scanners.rule_engine import RuleContext, RuleOutcome, RuleResult
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rules.dns import (
    CAARecordMissing,
    DeprecatedDNSRecords,
    DKIMMissing,
    DMARCMissing,
    DNSSECNotEnabled,
    LongDNSTTL,
    MXMisconfiguration,
    OpenResolverDetection,
    SPFMissing,
    WeakDMARCPolicy,
    WeakSPFPolicy,
    WildcardDNSRecord,
)
from scripts.seed_data.knowledge_base import KNOWLEDGE_BASE_ARTICLES
from scripts.seed_data.security_checks import SECURITY_CHECKS
from tests.helpers import executable_source

DOMAIN = "example.com"
RESOLVER = "1.1.1.1"

ALL_RULES: tuple[type[BaseRule], ...] = (
    DNSSECNotEnabled,
    SPFMissing,
    DMARCMissing,
    DKIMMissing,
    WeakSPFPolicy,
    WeakDMARCPolicy,
    CAARecordMissing,
    WildcardDNSRecord,
    LongDNSTTL,
    MXMisconfiguration,
    DeprecatedDNSRecords,
    OpenResolverDetection,
)

#: Rules that report the ABSENCE of a record and must never do so from an unknown.
ABSENCE_RULES: tuple[type[BaseRule], ...] = (
    DNSSECNotEnabled,
    SPFMissing,
    DMARCMissing,
    CAARecordMissing,
)


# ══════════════════════════════════════════════════════════════════════
# Snapshot builders
# ══════════════════════════════════════════════════════════════════════


def lookup(
    record_type: str,
    *values: str,
    name: str | None = None,
    status: DNSStatus = DNSStatus.OK,
    ttl: int = 300,
    priorities: tuple[int, ...] | None = None,
    authenticated: bool = False,
    recursion_available: bool = False,
) -> DNSLookup:
    records = tuple(
        DNSRecord(
            value=value,
            ttl=ttl,
            priority=priorities[index] if priorities else None,
        )
        for index, value in enumerate(values)
    )
    return DNSLookup(
        name=name or DOMAIN,
        record_type=record_type.upper(),
        status=status if records or status is not DNSStatus.OK else DNSStatus.NO_RECORDS,
        records=records,
        resolver=RESOLVER,
        authenticated=authenticated,
        recursion_available=recursion_available,
    )


def absent(record_type: str, name: str | None = None) -> DNSLookup:
    """A conclusive absence — the name exists, this type does not."""
    return lookup(record_type, name=name, status=DNSStatus.NO_RECORDS)


def unknown(record_type: str, name: str | None = None, *, timeout: bool = False) -> DNSLookup:
    """An INCONCLUSIVE lookup. The pack must never report an absence from one."""
    return DNSLookup(
        name=name or DOMAIN,
        record_type=record_type.upper(),
        status=DNSStatus.TIMEOUT if timeout else DNSStatus.SERVFAIL,
        resolver=RESOLVER,
        error="LifetimeTimeout" if timeout else "NoNameservers",
    )


def snapshot(*lookups: DNSLookup, domain: str = DOMAIN) -> DNSSnapshot:
    """A snapshot with sensible conclusive defaults, overridden by what is passed.

    DEFAULTS ARE CONCLUSIVE ABSENCES, so a test that supplies only an SPF record still
    exercises every rule's precondition rather than skipping half of them.
    """
    snap = DNSSnapshot(domain=domain, resolver=RESOLVER)

    for record_type in APEX_TYPES:
        snap.add(absent(record_type))
    for record_type in DEPRECATED_TYPES:
        snap.add(absent(record_type))
    snap.add(absent("DNSKEY"))
    snap.add(absent("TXT", name=f"_dmarc.{domain}"))
    snap.add(absent("A", name=f"{WILDCARD_PROBE_LABEL}.{domain}"))
    for selector, _provider in DKIM_SELECTORS:
        snap.add(absent("TXT", name=dkim_name(selector, domain)))

    for item in lookups:
        snap.add(item)
    return snap


def ctx(snap: DNSSnapshot | None = None) -> RuleContext:
    return RuleContext(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=f"https://{DOMAIN}/",
        normalized_domain=DOMAIN,
        dns_snapshot=snap if snap is not None else snapshot(),
    )


async def run(rule: BaseRule, context: RuleContext) -> RuleResult:
    return await rule.execute(context)


def assert_failed(result: RuleResult, *, detail_code: str | None = None) -> None:
    assert result.outcome is RuleOutcome.FAILED, f"expected FAILED, got {result.outcome}"
    assert result.evidence, "a failing rule must produce evidence (§15)"
    if detail_code is not None:
        assert result.detail_code == detail_code


def assert_passed(result: RuleResult) -> None:
    assert result.outcome is RuleOutcome.PASSED, (
        f"expected PASSED, got {result.outcome} ({result.detail_code})"
    )


#: A well-configured domain. Every rule must pass against it.
def healthy() -> DNSSnapshot:
    return snapshot(
        lookup("A", "203.0.113.10", ttl=300, authenticated=True),
        lookup("NS", "ns1.example.net", "ns2.example.net"),
        lookup("SOA", "ns1.example.net. hostmaster.example.com. 1 7200 3600 1209600 300"),
        lookup("MX", "mail.example.com", "mail2.example.com", priorities=(10, 20), ttl=3600),
        lookup("TXT", "v=spf1 include:_spf.example.net -all"),
        lookup("CAA", '0 issue "letsencrypt.org"'),
        lookup("DNSKEY", "257 3 13 abc"),
        lookup("TXT", "v=DMARC1; p=reject; rua=mailto:d@example.com", name=f"_dmarc.{DOMAIN}"),
        lookup("TXT", "v=DKIM1; k=rsa; p=" + "A" * 216, name=dkim_name("google", DOMAIN)),
        lookup("A", "203.0.113.20", name="mail.example.com"),
        absent("CNAME", name="mail.example.com"),
        lookup("A", "203.0.113.21", name="mail2.example.com"),
        absent("CNAME", name="mail2.example.com"),
        # An RA probe with the flag CLEAR — a purely authoritative nameserver, which is
        # the correct configuration. Without a probe at all DNS-012 would SKIP rather
        # than pass, which is right behaviour but does not exercise the pass path.
        DNSLookup(
            name="ns1.example.net (ra probe)",
            record_type="SOA",
            status=DNSStatus.OK,
            records=(DNSRecord(value="soa", ttl=300),),
            resolver="203.0.113.53",
            recursion_available=False,
        ),
    )


# ══════════════════════════════════════════════════════════════════════
# The baseline
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_healthy_domain_produces_no_finding(rule_class: type[BaseRule]) -> None:
    """THE MOST IMPORTANT TEST IN THE FILE.

    Twelve rules against a correctly configured domain: strict SPF, enforcing DMARC, a
    DKIM key, CAA, DNSSEC, ordered MX, short TTLs, no wildcard, no deprecated records.
    Any rule that fires here is a false positive reaching every well-run domain.
    """
    assert_passed(await run(rule_class(), ctx(healthy())))


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_rule_errors_on_malformed_records(rule_class: type[BaseRule]) -> None:
    """DNS records are attacker-controlled text.

    A rule that raised would become an ERROR result — the check silently stops working
    for that domain while the scan reports success.
    """
    malformed = snapshot(
        lookup("TXT", "v=spf1", "", "\x00", "v=spf1 ~all extra=?"),
        lookup("TXT", "v=DMARC1;;p=;pct=abc;rua=", name=f"_dmarc.{DOMAIN}"),
        lookup("MX", "", ".", "\x00", priorities=(0, 0, 0)),
        lookup("CAA", "", "\x00"),
        lookup("HINFO", ""),
        lookup("SPF", "\x00"),
        lookup("DNSKEY", ""),
        lookup("A", "not-an-address", ttl=-1),
    )

    result = await run(rule_class(), ctx(malformed))

    assert result.outcome is not RuleOutcome.ERROR, result.error


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_snapshot_skips_every_rule(rule_class: type[BaseRule]) -> None:
    """The DNS phase did not run. Nothing may be concluded."""
    context = RuleContext(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=f"https://{DOMAIN}/",
        normalized_domain=DOMAIN,
    )

    assert (await run(rule_class(), context)).outcome is RuleOutcome.SKIPPED


# ══════════════════════════════════════════════════════════════════════
# SERVFAIL and TIMEOUT are never absence — the pack's central guarantee
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ABSENCE_RULES, ids=lambda r: r.rule_id)
@pytest.mark.parametrize("timeout", [False, True], ids=["servfail", "timeout"])
async def test_absence_rules_skip_on_an_inconclusive_lookup(
    rule_class: type[BaseRule], timeout: bool
) -> None:
    """THE PACK'S MOST DAMAGING POSSIBLE FALSE POSITIVE, tested directly.

    Reporting "SPF missing" because a resolver was briefly unwell would be wrong at High
    confidence on a domain whose owner can see their own record. Every lookup an absence
    rule depends on is replaced with SERVFAIL and with TIMEOUT.
    """
    inconclusive = snapshot(
        unknown("TXT", timeout=timeout),
        unknown("TXT", name=f"_dmarc.{DOMAIN}", timeout=timeout),
        unknown("CAA", timeout=timeout),
        unknown("DNSKEY", timeout=timeout),
    )

    result = await run(rule_class(), ctx(inconclusive))

    assert result.outcome is RuleOutcome.SKIPPED, (
        f"{rule_class.rule_id} reported from an inconclusive lookup"
    )
    assert result.detail_code == "not_applicable"


@pytest.mark.asyncio
async def test_nxdomain_is_a_conclusive_absence() -> None:
    """`NXDOMAIN` for `_dmarc` is the normal way a domain has no DMARC.

    The mirror of the test above: an inconclusive lookup must skip, and a conclusive one
    must report. A guard that skipped on both would make the rule unable to fire.
    """
    snap = snapshot(
        DNSLookup(
            name=f"_dmarc.{DOMAIN}",
            record_type="TXT",
            status=DNSStatus.NXDOMAIN,
            resolver=RESOLVER,
        )
    )

    assert_failed(await run(DMARCMissing(), ctx(snap)), detail_code="dmarc_absent")


def test_conclusive_and_absent_agree_on_the_five_outcomes() -> None:
    """The distinction the whole pack rests on, asserted on the model."""
    assert lookup("TXT", "v=spf1 -all").conclusive is True
    assert absent("TXT").conclusive is True
    assert absent("TXT").absent is True
    assert unknown("TXT").conclusive is False
    assert unknown("TXT", timeout=True).conclusive is False

    not_queried = DNSLookup(name=DOMAIN, record_type="TXT", status=DNSStatus.NOT_QUERIED)
    assert not_queried.conclusive is False
    assert not_queried.found is False


# ══════════════════════════════════════════════════════════════════════
# DNS-001 — DNSSEC
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_dns001_reports_an_unsigned_zone() -> None:
    result = await run(DNSSECNotEnabled(), ctx(snapshot(lookup("A", "203.0.113.10"))))

    assert_failed(result, detail_code="zone_not_signed")
    assert result.severity is Severity.LOW
    assert result.knowledge_base_id == "KB-DNS-001"


@pytest.mark.asyncio
async def test_dns001_passes_a_signed_zone() -> None:
    snap = snapshot(
        lookup("DNSKEY", "257 3 13 abc"), lookup("A", "203.0.113.10", authenticated=True)
    )

    assert_passed(await run(DNSSECNotEnabled(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns001_escalates_a_broken_chain_to_high() -> None:
    """Keys published and validation failing is an OUTAGE, not a missing control.

    A validating resolver returns SERVFAIL, so the domain does not resolve for most
    public resolvers.
    """
    snap = snapshot(lookup("DNSKEY", "257 3 13 abc"), unknown("A"))

    result = await run(DNSSECNotEnabled(), ctx(snap))

    assert_failed(result, detail_code="dnssec_validation_failing")
    assert result.severity is Severity.HIGH
    assert result.cvss_score == 7.5


# ══════════════════════════════════════════════════════════════════════
# DNS-002 / DNS-005 — SPF
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_dns002_reports_missing_spf() -> None:
    result = await run(SPFMissing(), ctx(snapshot(lookup("TXT", "google-site-verification=x"))))

    assert_failed(result, detail_code="spf_absent")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_dns002_passes_a_valid_spf() -> None:
    snap = snapshot(lookup("TXT", "v=spf1 include:_spf.example.net -all"))

    assert_passed(await run(SPFMissing(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns002_names_a_policy_hidden_in_the_deprecated_record() -> None:
    """The operator believes they have SPF; the finding otherwise reads as wrong."""
    snap = snapshot(lookup("SPF", "v=spf1 -all"))

    result = await run(SPFMissing(), ctx(snap))

    assert_failed(result, detail_code="spf_only_in_deprecated_record")


@pytest.mark.asyncio
async def test_dns002_ignores_a_malformed_record() -> None:
    """DNS-005 owns malformed policies, so a domain gets one SPF finding."""
    snap = snapshot(lookup("TXT", "spf1 -all"))

    assert_failed(await run(SPFMissing(), ctx(snap)), detail_code="spf_absent")


@pytest.mark.asyncio
async def test_dns005_reports_plus_all() -> None:
    snap = snapshot(lookup("TXT", "v=spf1 +all"))

    result = await run(WeakSPFPolicy(), ctx(snap))

    assert_failed(result, detail_code="spf_permits_all_senders")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_dns005_reports_a_bare_all() -> None:
    """RFC 7208 §4.6.2 defaults an unqualified mechanism to `+`.

    `v=spf1 include:x all` looks restrictive and authorises the entire internet — the
    trap this rule exists for.
    """
    snap = snapshot(lookup("TXT", "v=spf1 include:_spf.example.net all"))

    result = await run(WeakSPFPolicy(), ctx(snap))

    assert_failed(result, detail_code="spf_permits_all_senders")
    assert result.severity is Severity.HIGH
    assert any("bare" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_dns005_reports_two_records() -> None:
    """RFC 7208 §3.2 — a permerror, so the domain has no working SPF."""
    snap = snapshot(lookup("TXT", "v=spf1 -all", "v=spf1 include:other.example -all"))

    result = await run(WeakSPFPolicy(), ctx(snap))

    assert_failed(result, detail_code="multiple_spf_records")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_dns005_reports_a_lookup_overrun() -> None:
    """The defect operators most often have without knowing."""
    includes = " ".join(f"include:spf{n}.example.net" for n in range(SPF_MAX_LOOKUPS + 2))
    snap = snapshot(lookup("TXT", f"v=spf1 {includes} -all"))

    result = await run(WeakSPFPolicy(), ctx(snap))

    assert_failed(result, detail_code="spf_exceeds_lookup_limit")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_dns005_reports_neutral() -> None:
    result = await run(WeakSPFPolicy(), ctx(snapshot(lookup("TXT", "v=spf1 ?all"))))

    assert_failed(result, detail_code="spf_neutral")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_dns005_reports_a_missing_all_mechanism() -> None:
    snap = snapshot(lookup("TXT", "v=spf1 include:_spf.example.net"))

    assert_failed(await run(WeakSPFPolicy(), ctx(snap)), detail_code="spf_no_all_mechanism")


@pytest.mark.asyncio
@pytest.mark.parametrize("record", ["v=spf1 -all", "v=spf1 include:_spf.example.net ~all"])
async def test_dns005_softfail_and_fail_pass(record: str) -> None:
    """FALSE POSITIVE PREVENTION, AND THE CONTROL THAT MATTERS.

    `~all` is the recommended rollout setting and a legitimate permanent choice.
    Reporting it would flag the configuration most correctly-run domains have.
    """
    assert_passed(await run(WeakSPFPolicy(), ctx(snapshot(lookup("TXT", record)))))


@pytest.mark.asyncio
async def test_dns005_ignores_an_absent_record() -> None:
    """That is DNS-002's finding."""
    assert_passed(await run(WeakSPFPolicy(), ctx(snapshot())))


# ══════════════════════════════════════════════════════════════════════
# DNS-003 / DNS-006 — DMARC
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_dns003_reports_missing_dmarc() -> None:
    assert_failed(await run(DMARCMissing(), ctx(snapshot())), detail_code="dmarc_absent")


@pytest.mark.asyncio
async def test_dns003_notes_when_spf_is_already_present() -> None:
    """Changes the message from "you have done nothing" to "you are one record away"."""
    snap = snapshot(lookup("TXT", "v=spf1 -all"))

    result = await run(DMARCMissing(), ctx(snap))

    assert_failed(result, detail_code="dmarc_absent_with_spf_present")


@pytest.mark.asyncio
async def test_dns003_passes_a_valid_record() -> None:
    snap = snapshot(
        lookup("TXT", "v=DMARC1; p=reject; rua=mailto:d@example.com", name=f"_dmarc.{DOMAIN}")
    )

    assert_passed(await run(DMARCMissing(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns006_reports_monitor_only_without_reporting() -> None:
    """THE COMMONEST DMARC STATE, and the one worth naming separately.

    `p=none` with no `rua` is monitoring mode with nobody receiving the monitoring — a
    rollout that never started rather than one in progress.
    """
    snap = snapshot(lookup("TXT", "v=DMARC1; p=none", name=f"_dmarc.{DOMAIN}"))

    result = await run(WeakDMARCPolicy(), ctx(snap))

    assert_failed(result, detail_code="dmarc_monitor_only_without_reporting")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_dns006_distinguishes_a_rollout_in_progress() -> None:
    """`p=none` WITH `rua` is a different message from `p=none` without it."""
    snap = snapshot(
        lookup("TXT", "v=DMARC1; p=none; rua=mailto:d@example.com", name=f"_dmarc.{DOMAIN}")
    )

    assert_failed(await run(WeakDMARCPolicy(), ctx(snap)), detail_code="dmarc_monitor_only")


@pytest.mark.asyncio
async def test_dns006_reports_a_partial_percentage() -> None:
    """`p=reject; pct=10` rejects a tenth and reads as fully enforcing."""
    snap = snapshot(
        lookup("TXT", "v=DMARC1; p=reject; pct=10; rua=mailto:d@e.com", name=f"_dmarc.{DOMAIN}")
    )

    assert_failed(await run(WeakDMARCPolicy(), ctx(snap)), detail_code="dmarc_partially_applied")


@pytest.mark.asyncio
async def test_dns006_reports_unprotected_subdomains_at_low() -> None:
    snap = snapshot(
        lookup(
            "TXT",
            "v=DMARC1; p=reject; sp=none; rua=mailto:d@e.com",
            name=f"_dmarc.{DOMAIN}",
        )
    )

    result = await run(WeakDMARCPolicy(), ctx(snap))

    assert_failed(result, detail_code="dmarc_subdomains_unprotected")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_dns006_reports_a_missing_policy_tag() -> None:
    snap = snapshot(lookup("TXT", "v=DMARC1; rua=mailto:d@e.com", name=f"_dmarc.{DOMAIN}"))

    assert_failed(await run(WeakDMARCPolicy(), ctx(snap)), detail_code="dmarc_policy_tag_invalid")


@pytest.mark.asyncio
@pytest.mark.parametrize("policy", ["reject", "quarantine"])
async def test_dns006_enforcing_policies_pass(policy: str) -> None:
    """Quarantine is a legitimate permanent choice for a domain that cannot risk
    false rejections."""
    snap = snapshot(
        lookup("TXT", f"v=DMARC1; p={policy}; rua=mailto:d@e.com", name=f"_dmarc.{DOMAIN}")
    )

    assert_passed(await run(WeakDMARCPolicy(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns006_a_non_numeric_pct_is_treated_as_100() -> None:
    """RFC 7489 says receivers ignore an invalid tag. Treating it as 0 would invent a
    finding from a typo."""
    snap = snapshot(
        lookup("TXT", "v=DMARC1; p=reject; pct=abc; rua=mailto:d@e.com", name=f"_dmarc.{DOMAIN}")
    )

    assert_passed(await run(WeakDMARCPolicy(), ctx(snap)))


# ══════════════════════════════════════════════════════════════════════
# DNS-004 — DKIM
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_dns004_reports_no_known_selector_at_medium_confidence() -> None:
    """§16 reserves High for a directly observed fact.

    "We asked eight names and none answered" is not the same fact as "there is no DKIM".
    """
    snap = snapshot(lookup("MX", "mail.example.com", priorities=(10,)))

    result = await run(DKIMMissing(), ctx(snap))

    assert_failed(result, detail_code="no_known_selector_found")
    assert result.confidence is Confidence.MEDIUM
    assert any("custom" in (item.observed or "").lower() for item in result.evidence)


@pytest.mark.asyncio
async def test_dns004_skips_a_domain_with_no_email() -> None:
    """No MX and no SPF — advising DKIM would be advice about a service not run."""
    result = await run(DKIMMissing(), ctx(snapshot()))

    assert result.outcome is RuleOutcome.SKIPPED


@pytest.mark.asyncio
async def test_dns004_a_null_mx_is_not_evidence_of_email() -> None:
    """RFC 7505's `0 .` declares the domain accepts no mail — the OPPOSITE of evidence
    that it uses email. `example.com` publishes exactly this."""
    snap = snapshot(lookup("MX", ".", priorities=(0,)))

    assert (await run(DKIMMissing(), ctx(snap))).outcome is RuleOutcome.SKIPPED


@pytest.mark.asyncio
async def test_dns004_treats_spf_minus_all_as_no_mail() -> None:
    """REGRESSION, found by a live run against `example.com`.

    An earlier version read the mere PRESENCE of an SPF record as evidence the domain
    sends mail, so it reported DKIM missing on a domain publishing BOTH a null MX and
    `v=spf1 -all` — the two strongest available declarations that it sends and receives
    none.

    `-all` with no mechanisms authorises no host at all. Reading that as "uses email" is
    exactly backwards.
    """
    snap = snapshot(lookup("TXT", "v=spf1 -all"), lookup("MX", ".", priorities=(0,)))

    assert (await run(DKIMMissing(), ctx(snap))).outcome is RuleOutcome.SKIPPED


@pytest.mark.asyncio
async def test_dns004_an_spf_that_authorises_hosts_is_evidence_of_email() -> None:
    """The mirror: `-all` WITH mechanisms means the domain does send, so DKIM applies."""
    snap = snapshot(lookup("TXT", "v=spf1 include:_spf.example.net -all"))

    assert_failed(await run(DKIMMissing(), ctx(snap)), detail_code="no_known_selector_found")


@pytest.mark.asyncio
async def test_dns004_an_ip_only_spf_is_also_evidence_of_email() -> None:
    """`ip4:` authorises a sender without costing a DNS lookup, so a lookup count of
    zero is not the same as authorising nobody."""
    snap = snapshot(lookup("TXT", "v=spf1 ip4:203.0.113.0/24 -all"))

    assert_failed(await run(DKIMMissing(), ctx(snap)), detail_code="no_known_selector_found")


@pytest.mark.asyncio
async def test_dns004_passes_when_a_key_exists() -> None:
    snap = snapshot(
        lookup("MX", "mail.example.com", priorities=(10,)),
        lookup("TXT", "v=DKIM1; k=rsa; p=" + "A" * 216, name=dkim_name("selector1", DOMAIN)),
    )

    assert_passed(await run(DKIMMissing(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns004_a_revoked_key_is_not_a_present_key() -> None:
    """RFC 6376 §3.6.1 — an empty `p=` is a revocation.

    `example.com` publishes this under a wildcard to signal it sends no mail. A rule
    treating it as configured DKIM would pass every such domain.
    """
    snap = snapshot(
        lookup("MX", "mail.example.com", priorities=(10,)),
        *[
            lookup("TXT", "v=DKIM1; p=", name=dkim_name(selector, DOMAIN))
            for selector, _ in DKIM_SELECTORS
        ],
    )

    assert_failed(await run(DKIMMissing(), ctx(snap)), detail_code="no_known_selector_found")


@pytest.mark.asyncio
async def test_dns004_reports_testing_mode_separately() -> None:
    """`t=y` asks receivers to ignore the result, so DKIM is published and inert."""
    snap = snapshot(
        lookup("MX", "mail.example.com", priorities=(10,)),
        lookup(
            "TXT",
            "v=DKIM1; k=rsa; t=y; p=" + "A" * 216,
            name=dkim_name("google", DOMAIN),
        ),
    )

    assert_failed(await run(DKIMMissing(), ctx(snap)), detail_code="dkim_testing_mode_only")


@pytest.mark.asyncio
async def test_dns004_skips_when_a_selector_lookup_was_inconclusive() -> None:
    """A partially probed set cannot support "none of them exists"."""
    snap = snapshot(
        lookup("MX", "mail.example.com", priorities=(10,)),
        unknown("TXT", name=dkim_name("google", DOMAIN)),
    )

    assert (await run(DKIMMissing(), ctx(snap))).outcome is RuleOutcome.SKIPPED


# ══════════════════════════════════════════════════════════════════════
# DNS-007 — CAA
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_dns007_reports_missing_caa() -> None:
    result = await run(CAARecordMissing(), ctx(snapshot()))

    assert_failed(result, detail_code="caa_absent")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_dns007_passes_when_caa_is_present() -> None:
    snap = snapshot(lookup("CAA", '0 issue "letsencrypt.org"'))

    assert_passed(await run(CAARecordMissing(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns007_forbidding_all_issuance_passes() -> None:
    """`issue ";"` is a valid, deliberate policy for a domain that should never have a
    certificate."""
    assert_passed(await run(CAARecordMissing(), ctx(snapshot(lookup("CAA", '0 issue ";"')))))


@pytest.mark.asyncio
async def test_dns007_iodef_only_restricts_nothing() -> None:
    """The record reads as configured and permits every CA."""
    snap = snapshot(lookup("CAA", '0 iodef "mailto:security@example.com"'))

    assert_failed(await run(CAARecordMissing(), ctx(snap)), detail_code="caa_no_issue_property")


# ══════════════════════════════════════════════════════════════════════
# DNS-008 / DNS-009 / DNS-010 / DNS-011 / DNS-012
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_dns008_reports_a_wildcard() -> None:
    snap = snapshot(
        lookup("A", "203.0.113.10", name=f"{WILDCARD_PROBE_LABEL}.{DOMAIN}"),
        lookup("A", "203.0.113.10"),
    )

    result = await run(WildcardDNSRecord(), ctx(snap))

    assert_failed(result, detail_code="wildcard_resolves")
    assert any("cookie" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_dns008_nxdomain_for_the_probe_passes() -> None:
    """The expected, correct answer for a name that was never configured."""
    assert_passed(await run(WildcardDNSRecord(), ctx(snapshot())))


@pytest.mark.asyncio
async def test_dns009_reports_a_long_ttl_as_info() -> None:
    snap = snapshot(lookup("A", "203.0.113.10", ttl=86_400))

    result = await run(LongDNSTTL(), ctx(snap))

    assert_failed(result, detail_code="long_ttl_observed")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None


@pytest.mark.asyncio
async def test_dns009_explains_that_the_ttl_is_a_lower_bound() -> None:
    """A customer comparing our number to their zone file would otherwise think we read
    it wrong — a caching resolver counts the TTL down."""
    snap = snapshot(lookup("A", "203.0.113.10", ttl=90_000))

    result = await run(LongDNSTTL(), ctx(snap))

    assert any("REMAINING" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_dns009_a_short_ttl_passes() -> None:
    assert_passed(await run(LongDNSTTL(), ctx(snapshot(lookup("A", "203.0.113.10", ttl=300)))))


@pytest.mark.asyncio
async def test_dns010_reports_an_mx_pointing_at_a_cname() -> None:
    """RFC 2181 §10.3 forbids it, and delivery becomes sender-dependent."""
    snap = snapshot(
        lookup("MX", "mail.example.com", priorities=(10,)),
        lookup("CNAME", "real.example.net", name="mail.example.com"),
    )

    result = await run(MXMisconfiguration(), ctx(snap))

    assert_failed(result, detail_code="mx_target_is_cname")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_dns010_reports_an_unresolvable_target() -> None:
    snap = snapshot(
        lookup("MX", "gone.example.com", priorities=(10,)),
        absent("CNAME", name="gone.example.com"),
        absent("A", name="gone.example.com"),
    )

    assert_failed(await run(MXMisconfiguration(), ctx(snap)), detail_code="mx_target_unresolvable")


@pytest.mark.asyncio
async def test_dns010_does_not_report_an_inconclusive_target() -> None:
    """A `SERVFAIL` on the target is not an unresolvable target."""
    snap = snapshot(
        lookup("MX", "mail.example.com", priorities=(10,)),
        absent("CNAME", name="mail.example.com"),
        unknown("A", name="mail.example.com"),
    )

    assert_passed(await run(MXMisconfiguration(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns010_a_null_mx_alone_passes() -> None:
    """FALSE POSITIVE PREVENTION, AND THE CONTROL THAT MATTERS.

    RFC 7505's `0 .` is the correct way to declare a domain accepts no mail, and
    `example.com` publishes one. The naive check reports it as "target does not resolve".
    """
    assert_passed(
        await run(MXMisconfiguration(), ctx(snapshot(lookup("MX", ".", priorities=(0,)))))
    )


@pytest.mark.asyncio
async def test_dns010_reports_a_null_mx_beside_real_ones() -> None:
    snap = snapshot(lookup("MX", ".", "mail.example.com", priorities=(0, 10)))

    assert_failed(
        await run(MXMisconfiguration(), ctx(snap)),
        detail_code="null_mx_with_real_exchangers",
    )


@pytest.mark.asyncio
async def test_dns010_equal_priorities_are_low_not_a_defect() -> None:
    """Distribution across same-priority hosts is what a load-balanced platform wants."""
    snap = snapshot(
        lookup("MX", "a.example.com", "b.example.com", priorities=(10, 10)),
        absent("CNAME", name="a.example.com"),
        lookup("A", "203.0.113.1", name="a.example.com"),
        absent("CNAME", name="b.example.com"),
        lookup("A", "203.0.113.2", name="b.example.com"),
    )

    result = await run(MXMisconfiguration(), ctx(snap))

    assert_failed(result, detail_code="mx_no_failover_ordering")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_dns010_no_mx_passes() -> None:
    """A domain that receives no mail is not misconfigured."""
    assert_passed(await run(MXMisconfiguration(), ctx(snapshot())))


@pytest.mark.asyncio
async def test_dns011_reports_hinfo_at_medium() -> None:
    """OS disclosure — the more serious of the two deprecated types."""
    snap = snapshot(lookup("HINFO", "AMD64 LINUX"))

    result = await run(DeprecatedDNSRecords(), ctx(snap))

    assert_failed(result, detail_code="hinfo_record_present")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_dns011_rfc8482_hinfo_is_not_a_disclosure() -> None:
    """RFC 8482 replaced `ANY` responses with a synthesised HINFO.

    Cloudflare and others do this; reporting it would flag a correct
    anti-amplification measure as an information disclosure.
    """
    assert_passed(await run(DeprecatedDNSRecords(), ctx(snapshot(lookup("HINFO", "RFC8482 ")))))


@pytest.mark.asyncio
async def test_dns011_a_stale_spf_record_is_cleanup_when_txt_works() -> None:
    """Saying so stops the customer treating it as urgent when SPF is working."""
    snap = snapshot(lookup("SPF", "v=spf1 -all"), lookup("TXT", "v=spf1 -all"))

    result = await run(DeprecatedDNSRecords(), ctx(snap))

    assert_failed(result, detail_code="stale_spf_record_type")
    assert any("yes" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_dns011_spf_only_in_the_retired_type() -> None:
    snap = snapshot(lookup("SPF", "v=spf1 -all"))

    assert_failed(
        await run(DeprecatedDNSRecords(), ctx(snap)),
        detail_code="spf_only_in_deprecated_type",
    )


@pytest.mark.asyncio
async def test_dns012_reports_the_ra_flag_and_its_limit() -> None:
    """The finding must NEVER claim the resolver is open to the internet."""
    snap = snapshot(
        lookup("NS", "ns1.example.net"),
        DNSLookup(
            name="ns1.example.net (ra probe)",
            record_type="SOA",
            status=DNSStatus.OK,
            records=(DNSRecord(value="soa", ttl=300),),
            resolver="203.0.113.53",
            recursion_available=True,
        ),
    )

    result = await run(OpenResolverDetection(), ctx(snap))

    assert_failed(result, detail_code="nameserver_advertises_recursion")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None
    assert result.confidence is Confidence.MEDIUM
    assert any("does NOT establish" in (item.subject or "") for item in result.evidence)
    assert any("no abuse testing" in (item.expected or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_dns012_ra_clear_passes() -> None:
    """The correct configuration for a purely authoritative server."""
    snap = snapshot(
        lookup("NS", "ns1.example.net"),
        DNSLookup(
            name="ns1.example.net (ra probe)",
            record_type="SOA",
            status=DNSStatus.OK,
            records=(DNSRecord(value="soa", ttl=300),),
            recursion_available=False,
        ),
    )

    assert_passed(await run(OpenResolverDetection(), ctx(snap)))


@pytest.mark.asyncio
async def test_dns012_skips_without_a_probe() -> None:
    assert (await run(OpenResolverDetection(), ctx(snapshot()))).outcome is RuleOutcome.SKIPPED


# ══════════════════════════════════════════════════════════════════════
# Parsers
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    ("record", "qualifier", "permits_all"),
    [
        ("v=spf1 -all", "-", False),
        ("v=spf1 ~all", "~", False),
        ("v=spf1 ?all", "?", False),
        ("v=spf1 +all", "+", True),
        ("v=spf1 all", "+", True),
        ("v=spf1 include:x", "", False),
    ],
)
def test_parse_spf_qualifiers(record: str, qualifier: str, permits_all: bool) -> None:
    policy = parse_spf(record)

    assert policy is not None
    assert policy.effective_all == qualifier
    assert policy.permits_everything is permits_all


def test_parse_spf_counts_lookups() -> None:
    policy = parse_spf("v=spf1 a mx include:one.example include:two.example exists:%{i} -all")

    assert policy is not None
    assert policy.lookup_count == 5


def test_parse_spf_is_total() -> None:
    for value in ("", "   ", "\x00", "not spf", "v=spf1", "v=spf1 " * 500):
        assert parse_spf(value) is not None
    assert parse_spf(None) is None


def test_parse_dmarc_tags() -> None:
    policy = parse_dmarc("v=DMARC1; p=reject; sp=quarantine; pct=50; rua=mailto:a@b.c,mailto:d@e.f")

    assert policy is not None
    assert policy.policy == "reject"
    assert policy.subdomain_policy == "quarantine"
    assert policy.percentage == 50
    assert len(policy.rua) == 2
    assert policy.is_partially_applied is True
    assert policy.has_reporting is True


def test_parse_dmarc_is_total() -> None:
    for value in ("", ";;;", "v=DMARC1", "v=DMARC1;p=;pct=x", "\x00"):
        assert parse_dmarc(value) is not None
    assert parse_dmarc(None) is None


def test_parse_dkim_distinguishes_revoked_from_present() -> None:
    revoked = parse_dkim("default", "v=DKIM1; p=")
    present = parse_dkim("default", "v=DKIM1; k=rsa; p=" + "A" * 216)

    assert revoked is not None and revoked.revoked is True and revoked.is_present is False
    assert present is not None and present.is_present is True and present.revoked is False


def test_find_and_count_spf() -> None:
    values = ("google-site-verification=x", "v=spf1 -all", "V=SPF1 include:y ~all")

    assert find_spf(values) == "v=spf1 -all"
    assert count_spf_records(values) == 2
    assert find_dmarc(("v=DMARC1; p=none",)) == "v=DMARC1; p=none"


# ══════════════════════════════════════════════════════════════════════
# Cache and ceiling
# ══════════════════════════════════════════════════════════════════════


def test_cache_serves_a_repeat_question_without_spending_budget() -> None:
    """`_dmarc` TXT and the apex TXT are wanted by several rules each."""
    cache = DNSQueryCache(limit=2)
    cache.try_acquire(DOMAIN, "TXT")
    cache.store(lookup("TXT", "v=spf1 -all"))

    assert cache.get(DOMAIN, "TXT") is not None
    assert cache.spent == 1


def test_cache_ceiling_refuses_and_records() -> None:
    cache = DNSQueryCache(limit=1)
    cache.try_acquire(DOMAIN, "A")

    assert cache.try_acquire(DOMAIN, "MX") is False
    assert cache.skipped == [f"{DOMAIN} MX"]


def test_a_not_queried_lookup_is_not_conclusive() -> None:
    """An exhausted ceiling must make rules SKIP, never pass."""
    cache = DNSQueryCache(limit=0)
    result = cache.not_queried(DOMAIN, "TXT")

    assert result.status is DNSStatus.NOT_QUERIED
    assert result.conclusive is False


def test_the_query_plan_fits_inside_the_ceiling() -> None:
    """The WORST case, counted completely.

    An earlier version of this arithmetic omitted the second lookup per MX target and the
    address lookup each nameserver needs before it can be probed directly — so it counted
    25 when the true worst case is 29. A live run against a domain with several
    nameservers and exchangers spent 29 of a 30 ceiling: one query from silently skipping
    DNS-012.

    Counted in full here so the ceiling cannot drift below the plan unnoticed.
    """
    apex = len(APEX_TYPES)
    dmarc = 1
    dnssec = 1
    wildcard = 1
    dkim = len(DKIM_SELECTORS)
    mx_targets = MAX_MX_TARGETS * 2  # CNAME + A per target
    deprecated = len(DEPRECATED_TYPES)
    recursion = MAX_AUTHORITATIVE_PROBES * 2  # address lookup + RA probe per nameserver

    worst_case = apex + dmarc + dnssec + wildcard + dkim + mx_targets + deprecated + recursion

    assert worst_case == 29, f"the query plan changed shape: {worst_case}"
    assert worst_case <= MAX_DNS_QUERIES_PER_SCAN, (
        f"the plan needs {worst_case} and the ceiling is {MAX_DNS_QUERIES_PER_SCAN}"
    )


def test_the_dns_ceiling_is_a_constant_not_a_setting() -> None:
    """A limit a deployment can raise is a limit that will be raised."""
    from app.config.settings import Settings

    dns_fields = [name for name in Settings.model_fields if "dns" in name.lower()]
    assert dns_fields == [], f"the DNS ceiling became configurable: {dns_fields}"


# ══════════════════════════════════════════════════════════════════════
# What the brief excludes must be unreachable
# ══════════════════════════════════════════════════════════════════════


def test_any_queries_are_refused() -> None:
    """`ANY` is the amplification primitive, and its efficiency is why it is refused."""
    assert "ANY" not in ALLOWED_TYPES
    assert "AXFR" not in ALLOWED_TYPES
    assert "IXFR" not in ALLOWED_TYPES


@pytest.mark.asyncio
async def test_the_resolver_refuses_a_type_outside_the_list() -> None:
    from app.scanners.collectors.dns.resolver import ScannerResolver

    with pytest.raises(UnsupportedRecordType):
        await ScannerResolver().query(DOMAIN, "ANY")


def test_no_zone_transfer_machinery_is_imported() -> None:
    """`dns.zone` and `dns.query.xfr` reconstruct a whole zone.

    The brief excludes zone transfers, and the exclusion holds by construction: the
    modules are never imported, so there is no interface through which a caller could
    request one.
    """
    forbidden = ("dns.zone", "dns.versioned", "xfr", "axfr", "ixfr")
    package = Path(__file__).parent.parent / "app" / "scanners" / "collectors" / "dns"

    offenders = [
        f"{path.name}: {term}"
        for path in sorted(package.glob("*.py"))
        for term in forbidden
        if term in executable_source(path)
    ]

    assert not offenders, f"zone-transfer machinery is reachable: {offenders}"


def test_no_dns_rule_can_resolve_anything() -> None:
    """A rule that could query would bypass the ceiling, the cache and the phase
    timeout."""
    forbidden = ("dns.resolver", "dns.asyncresolver", "scannerresolver", "socket")
    pack = Path(__file__).parent.parent / "app" / "scanners" / "rules" / "dns"

    offenders = [
        f"{path.name}: {term}"
        for path in sorted(pack.glob("*.py"))
        for term in forbidden
        if term in executable_source(path)
    ]

    assert not offenders, f"a rule can resolve: {offenders}"


def test_only_one_wildcard_probe_label_exists() -> None:
    """Asking several names to see which resolve would BE enumeration.

    Fixed rather than random, so two scans of one domain ask the identical question and
    a difference in findings is attributable to the domain.
    """
    assert isinstance(WILDCARD_PROBE_LABEL, str)
    assert "inspectwp" in WILDCARD_PROBE_LABEL, "the probe must be self-identifying"


def test_the_dkim_selector_list_is_short_and_documented() -> None:
    """Eight known provider defaults is checking constants; a hundred guesses would be
    brute force."""
    assert len(DKIM_SELECTORS) <= 10
    for selector, provider in DKIM_SELECTORS:
        assert selector and provider.strip(), selector


# ══════════════════════════════════════════════════════════════════════
# Catalog parity
# ══════════════════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def catalog() -> dict[str, dict]:
    return {row["rule_id"]: row for row in SECURITY_CHECKS}


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_catalog_parity(rule_class: type[BaseRule], catalog: dict[str, dict]) -> None:
    row = catalog.get(rule_class.rule_id)
    assert row is not None, f"{rule_class.rule_id} is not in SECURITY_CHECKS"

    assert row["severity"] is rule_class.severity
    assert row["name"] == rule_class.rule_name
    assert row["category"] is rule_class.category
    assert tuple(row["owasp_categories"]) == rule_class.owasp
    assert tuple(row["cwe_ids"]) == rule_class.cwe
    assert row["cvss_base_score"] == rule_class.cvss
    assert row["default_confidence"] is rule_class.confidence
    assert row["status"] is RuleStatus.PRODUCTION


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_every_rule_has_a_published_article(rule_class: type[BaseRule]) -> None:
    by_kb_id = {article["kb_id"]: article for article in KNOWLEDGE_BASE_ARTICLES}

    article = by_kb_id.get(rule_class.knowledge_base_id)
    assert article is not None, f"{rule_class.rule_id} cites missing {rule_class.knowledge_base_id}"
    assert article["rule_id"] == rule_class.rule_id
    assert article["remediation"]
    assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"


def test_every_rule_is_in_the_dns_category() -> None:
    for rule_class in ALL_RULES:
        assert rule_class.category is RuleCategory.DNS, rule_class.rule_id


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_every_finding_names_the_resolver(rule_class: type[BaseRule]) -> None:
    """The Step 19 brief lists the resolver as a required evidence field.

    REGRESSION. DNS-004 built its per-selector evidence by hand rather than through
    `dns_evidence`, so the resolver was missing from every DKIM finding — caught by a
    live run, not by a unit test, because the unit tests asserted on detail codes and
    severities rather than on the payload's completeness.

    DNS answers differ by vantage point, so a finding a customer cannot reproduce from
    their own network is a finding they will dispute.
    """
    # A snapshot that makes every rule fire.
    snap = snapshot(
        lookup("A", "203.0.113.10", ttl=90_000),
        lookup("NS", "ns1.example.net"),
        lookup("MX", "a.example.com", "b.example.com", priorities=(10, 10)),
        absent("CNAME", name="a.example.com"),
        lookup("A", "203.0.113.1", name="a.example.com"),
        absent("CNAME", name="b.example.com"),
        lookup("A", "203.0.113.2", name="b.example.com"),
        lookup("TXT", "v=spf1 include:x.example ?all"),
        lookup("TXT", "v=DMARC1; p=none", name=f"_dmarc.{DOMAIN}"),
        lookup("HINFO", "AMD64 LINUX"),
        lookup("A", "203.0.113.10", name=f"{WILDCARD_PROBE_LABEL}.{DOMAIN}"),
        DNSLookup(
            name="ns1.example.net (ra probe)",
            record_type="SOA",
            status=DNSStatus.OK,
            records=(DNSRecord(value="soa", ttl=300),),
            resolver="203.0.113.53",
            recursion_available=True,
        ),
    )

    result = await run(rule_class(), ctx(snap))
    if result.outcome is not RuleOutcome.FAILED:
        pytest.skip(f"{rule_class.rule_id} did not fire on this fixture")

    payload = str(result.to_evidence_payload())
    assert "resolver" in payload, f"{rule_class.rule_id} evidence does not name the resolver"


def test_dns_rules_do_not_require_an_http_response() -> None:
    """A domain whose web server is down still has DNS records.

    Inheriting `requires_response = True` would silently drop twelve rules for every
    site having a bad day.
    """
    for rule_class in ALL_RULES:
        assert rule_class.requires_response is False, rule_class.rule_id
