import unittest
import ipaddress
from datetime import datetime, timezone

from app.audits.dns import analyze_dns
from app.core.dns_resolver import DNSLookup, DNSRecord


HOST = "example.com"
IPV4 = "93.184.216.34"
IPV6 = "2001:4860:4860::8888"


class FixtureDNSResolver:
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    async def query(self, name, record_type):
        self.calls.append((name, record_type))
        return self.answers.get(
            (name, record_type), DNSLookup(name, record_type, "no_answer")
        )


def lookup(name, record_type, *records, status="answer"):
    return DNSLookup(name, record_type, status, tuple(records))


class DNSAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_collects_bounded_dns_records_cname_ttls_and_public_ptrs(self):
        answers = {
            (HOST, "A"): lookup(
                HOST,
                "A",
                DNSRecord(HOST, "CNAME", "edge.example.net", 60),
                DNSRecord("edge.example.net", "A", IPV4, 180),
            ),
            (HOST, "AAAA"): lookup(
                HOST,
                "AAAA",
                DNSRecord(HOST, "CNAME", "edge.example.net", 60),
                DNSRecord("edge.example.net", "AAAA", IPV6, 180),
            ),
            (HOST, "NS"): lookup(HOST, "NS", DNSRecord(HOST, "NS", "ns1.example.net", 3600)),
            (HOST, "SOA"): lookup(HOST, "SOA", DNSRecord(HOST, "SOA", None, 3600, "serial=42;refresh=3600")),
            (HOST, "MX"): lookup(HOST, "MX", DNSRecord(HOST, "MX", "10 mail.example.net", 600)),
            (HOST, "TXT"): lookup(
                HOST, "TXT", DNSRecord(HOST, "TXT", None, 300, "spf_policy", 44)
            ),
            ("34.216.184.93.in-addr.arpa", "PTR"): lookup(
                "34.216.184.93.in-addr.arpa", "PTR",
                DNSRecord("34.216.184.93.in-addr.arpa", "PTR", "edge.example.net", 120),
            ),
            (ipaddress.ip_address(IPV6).reverse_pointer, "PTR"): lookup(
                ipaddress.ip_address(IPV6).reverse_pointer, "PTR",
                DNSRecord("ptr.example", "PTR", "v6.example.net", 120),
            ),
        }
        resolver = FixtureDNSResolver(answers)

        audit = await analyze_dns(
            HOST,
            resolver,
            "https://example.com/page?token=secret",
            started_at=datetime.now(timezone.utc),
        )
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(audit.module.status, "completed")
        self.assertEqual(findings["DNS-01"].value["cname_chain"], ["edge.example.net"])
        self.assertEqual(findings["DNS-01"].value["ttls_seconds"], [60, 180, 180])
        self.assertEqual(findings["DNS-02"].value["soa"], ["serial=42;refresh=3600"])
        self.assertEqual(findings["DNS-02"].value["txt"][0]["summary"], "spf_policy")
        self.assertTrue(findings["DNS-04"].value["has_ipv4"])
        self.assertTrue(findings["DNS-04"].value["has_ipv6"])
        self.assertEqual(len(findings["DNS-03"].value["ptr_results"]), 2)
        self.assertIn("edge.example.net", findings["HOST-01"].value["names"])
        self.assertEqual(findings["HOST-01"].value["confidence"], "low")
        self.assertNotIn("private-value", audit.model_dump_json())
        self.assertNotIn("token=secret", audit.model_dump_json())
        self.assertEqual(len(resolver.calls), 9)

    async def test_redacts_non_public_addresses_and_does_not_query_ptr_for_them(self):
        resolver = FixtureDNSResolver({
            (HOST, "A"): lookup(HOST, "A", DNSRecord(HOST, "A", "10.2.3.4", 60)),
            (HOST, "AAAA"): lookup(HOST, "AAAA", status="no_answer"),
        })

        audit = await analyze_dns(HOST, resolver, "https://example.com/")
        findings = {finding.check_id: finding for finding in audit.module.findings}
        address_record = next(record for record in audit.observation.records if record.record_type == "A")

        self.assertIsNone(address_record.value)
        self.assertEqual(address_record.summary, "non_public_address_redacted")
        self.assertEqual(findings["DNS-04"].status, "warning")
        self.assertEqual(findings["DNS-04"].value["non_public_address_count"], 1)
        self.assertFalse(any(record_type == "PTR" for _, record_type in resolver.calls))
        self.assertNotIn("10.2.3.4", audit.model_dump_json())

    async def test_reports_all_query_timeouts_as_a_failed_module(self):
        class TimeoutResolver:
            async def query(self, name, record_type):
                return DNSLookup(name, record_type, "timeout")

        audit = await analyze_dns(HOST, TimeoutResolver(), "https://example.com/")

        self.assertEqual(audit.module.status, "failed")
        self.assertEqual(audit.scan.status, "failed")
        self.assertEqual(audit.module.errors, ["One or more DNS queries timed out or failed safely."])

    async def test_public_ip_target_only_queries_its_ptr(self):
        resolver = FixtureDNSResolver({
            ("34.216.184.93.in-addr.arpa", "PTR"): lookup(
                "34.216.184.93.in-addr.arpa", "PTR",
                DNSRecord("34.216.184.93.in-addr.arpa", "PTR", "host.example.net", 900),
            )
        })

        audit = await analyze_dns(
            IPV4, resolver, f"https://{IPV4}/path", started_at=datetime.now(timezone.utc)
        )
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertTrue(audit.observation.is_ip_literal)
        self.assertEqual(findings["DNS-01"].status, "not_applicable")
        self.assertEqual(findings["DNS-02"].status, "not_applicable")
        self.assertEqual(resolver.calls, [("34.216.184.93.in-addr.arpa", "PTR")])

    async def test_flags_cname_loop_without_following_it_or_querying_ptr(self):
        resolver = FixtureDNSResolver({
            (HOST, "A"): lookup(
                HOST, "A", DNSRecord(HOST, "CNAME", "alias.example.net", 60),
                DNSRecord("alias.example.net", "CNAME", HOST, 60),
            ),
            (HOST, "AAAA"): lookup(HOST, "AAAA", status="no_answer"),
        })

        audit = await analyze_dns(HOST, resolver, "https://example.com/")
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertTrue(findings["DNS-04"].value["cname_loop_observed"])
        self.assertEqual(findings["DNS-04"].status, "warning")
        self.assertFalse(any(record_type == "PTR" for _, record_type in resolver.calls))

    async def test_reports_ptr_and_answer_caps(self):
        addresses = [str(ipaddress.ip_address("8.8.8.8") + offset) for offset in range(10)]
        resolver = FixtureDNSResolver({
            (HOST, "A"): lookup(
                HOST, "A", *(
                    DNSRecord(HOST, "A", address, 60) for address in addresses
                ),
            ),
            (HOST, "AAAA"): lookup(HOST, "AAAA", status="no_answer"),
        })

        audit = await analyze_dns(HOST, resolver, "https://example.com/")
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(audit.observation.query_limit, 18)
        self.assertEqual(audit.observation.query_count, 15)
        self.assertEqual(audit.observation.ptr_queries_skipped, 2)
        self.assertTrue(audit.observation.records_truncated)
        self.assertEqual(findings["DNS-03"].value["queries_skipped_by_limit"], 2)

    async def test_mail_findings_flag_missing_spf_and_dmarc_and_unknown_dkim(self):
        resolver = FixtureDNSResolver({
            (HOST, "TXT"): lookup(HOST, "TXT", DNSRecord(HOST, "TXT", None, 60, "spf_policy_valid_fail", 22)),
            ("_dmarc.example.com", "TXT"): lookup("_dmarc.example.com", "TXT", status="no_answer"),
        })

        audit = await analyze_dns(HOST, resolver, "https://example.com/")
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(findings["MAIL-01"].status, "pass")
        self.assertEqual(findings["MAIL-02"].status, "fail")
        self.assertEqual(findings["MAIL-03"].status, "unknown")
        self.assertEqual(findings["MAIL-04"].status, "fail")

    async def test_dmarc_monitor_only_is_warning_and_safe_txt_owner_is_visible(self):
        resolver = FixtureDNSResolver({
            (HOST, "TXT"): lookup(HOST, "TXT", DNSRecord(HOST, "TXT", None, 60, "spf_policy_valid_softfail", 25)),
            ("_dmarc.example.com", "TXT"): lookup("_dmarc.example.com", "TXT", DNSRecord("_dmarc.example.com", "TXT", None, 60, "dmarc_policy_none_valid", 40)),
            (HOST, "NS"): lookup(HOST, "NS", DNSRecord(HOST, "NS", "ns1.example.net", 60)),
        })

        audit = await analyze_dns(HOST, resolver, "https://example.com/")
        findings = {finding.check_id: finding for finding in audit.module.findings}
        dmarc_record = next(record for record in audit.observation.records if record.record_type == "TXT" and record.summary == "dmarc_policy_none_valid")

        self.assertEqual(findings["MAIL-01"].status, "warning")
        self.assertEqual(findings["MAIL-02"].status, "warning")
        self.assertEqual(findings["MAIL-02"].value["policy_mode"], ["none"])
        self.assertIn("p=none", findings["MAIL-02"].recommendation)
        self.assertEqual(dmarc_record.owner, "_dmarc.example.com")
        self.assertEqual(findings["HOST-01"].confidence, "low")

    async def test_mail_domain_override_checks_dmarc_and_selector_without_leaking_txt(self):
        domain = "example.com"
        resolver = FixtureDNSResolver({
            (domain, "TXT"): lookup(domain, "TXT", DNSRecord(domain, "TXT", None, 60, "spf_policy_valid_fail", 32)),
            ("_dmarc.example.com", "TXT"): lookup("_dmarc.example.com", "TXT", DNSRecord("_dmarc.example.com", "TXT", None, 60, "dmarc_policy_reject_valid", 44)),
            ("selector1._domainkey.example.com", "TXT"): lookup("selector1._domainkey.example.com", "TXT", DNSRecord("selector1._domainkey.example.com", "TXT", None, 60, "dkim_public_key_valid", 240)),
            (domain, "MX"): lookup(domain, "MX", DNSRecord(domain, "MX", "10 mail.example.com", 300)),
        })

        audit = await analyze_dns("www.example.com", resolver, "https://www.example.com/", email_domain=domain, email_domain_source="caller_supplied", dkim_selector="selector1")
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(audit.observation.email_domain, domain)
        self.assertEqual(findings["MAIL-02"].status, "pass")
        self.assertEqual(findings["MAIL-03"].status, "pass")
        self.assertEqual(findings["MAIL-04"].status, "pass")
        self.assertNotIn("public-key-secret", audit.model_dump_json())

    async def test_reports_cname_hop_limit(self):
        chain = [f"alias{index}.example.net" for index in range(10)]
        records = [DNSRecord(HOST, "CNAME", chain[0], 60)]
        records.extend(
            DNSRecord(chain[index], "CNAME", chain[index + 1], 60)
            for index in range(len(chain) - 1)
        )
        resolver = FixtureDNSResolver({
            (HOST, "A"): lookup(HOST, "A", *records),
            (HOST, "AAAA"): lookup(HOST, "AAAA", status="no_answer"),
        })

        audit = await analyze_dns(HOST, resolver, "https://example.com/")

        self.assertTrue(audit.observation.cname_chain_truncated)
        self.assertEqual(len(audit.observation.cname_chain), 8)


if __name__ == "__main__":
    unittest.main()
