import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import dns.name
import dns.resolver
import dns.rrset

from app.core.dns_resolver import SystemDNSResolver


class SystemDNSResolverTests(unittest.IsolatedAsyncioTestCase):
    async def test_classifies_mail_txt_without_returning_raw_values(self):
        rrsets = [
            dns.rrset.from_text("example.com.", 60, "IN", "TXT", '"v=spf1 include:mail.example -all"'),
            dns.rrset.from_text("example.com.", 60, "IN", "TXT", '"v=spf1 -all include:late.example"'),
            dns.rrset.from_text("_dmarc.example.com.", 60, "IN", "TXT", '"v=DMARC1; p=reject; rua=mailto:private@example.com"'),
            dns.rrset.from_text("s1._domainkey.example.com.", 60, "IN", "TXT", '"v=DKIM1; k=rsa; p=publickeymaterial"'),
        ]
        summaries = []
        for rrset in rrsets:
            answer = SimpleNamespace(
                response=SimpleNamespace(answer=[rrset], authority=[]),
                rrset=rrset,
                canonical_name=rrset.name,
            )
            adapter = SystemDNSResolver(resolver=SimpleNamespace(resolve=AsyncMock(return_value=answer)))
            result = await adapter.query(rrset.name.to_text(), "TXT")
            summaries.append(result.records[0].summary)
            self.assertIsNone(result.records[0].value)

        self.assertEqual(summaries, ["spf_policy_valid_fail", "spf_policy_invalid", "dmarc_policy_reject_valid", "dkim_public_key_valid"])

    async def test_preserves_answer_ttl_and_redacts_txt_content(self):
        rrset = dns.rrset.from_text(
            "example.com.", 300, "IN", "TXT", '"google-site-verification=private-value"'
        )
        answer = SimpleNamespace(
            response=SimpleNamespace(answer=[rrset]),
            rrset=rrset,
            canonical_name=dns.name.from_text("example.com."),
        )
        resolver = SimpleNamespace(resolve=AsyncMock(return_value=answer))
        adapter = SystemDNSResolver(resolver=resolver)

        lookup = await adapter.query("EXAMPLE.COM.", "TXT")

        self.assertEqual(lookup.status, "answer")
        self.assertEqual(lookup.query_name, "example.com")
        self.assertEqual(lookup.records[0].ttl_seconds, 300)
        self.assertEqual(lookup.records[0].summary, "verification_record")
        self.assertIsNone(lookup.records[0].value)
        resolver.resolve.assert_awaited_once_with(
            "example.com", "TXT", search=False, raise_on_no_answer=False, lifetime=2.0
        )

    async def test_returns_no_answer_and_sanitized_nxdomain_statuses(self):
        empty_answer = SimpleNamespace(
            response=SimpleNamespace(answer=[]),
            rrset=None,
            canonical_name=dns.name.from_text("example.com."),
        )
        no_answer = SystemDNSResolver(
            resolver=SimpleNamespace(resolve=AsyncMock(return_value=empty_answer))
        )
        missing = SystemDNSResolver(
            resolver=SimpleNamespace(
                resolve=AsyncMock(side_effect=dns.resolver.NXDOMAIN("private diagnostic"))
            )
        )

        self.assertEqual((await no_answer.query("example.com", "AAAA")).status, "no_answer")
        result = await missing.query("example.com", "A")
        self.assertEqual(result.status, "nxdomain")
        self.assertNotIn("private diagnostic", repr(result))

    async def test_maps_timeout_to_a_stable_status(self):
        adapter = SystemDNSResolver(
            resolver=SimpleNamespace(resolve=AsyncMock(side_effect=TimeoutError("private detail")))
        )

        result = await adapter.query("example.com", "A")

        self.assertEqual(result.status, "timeout")
        self.assertNotIn("private detail", repr(result))

    async def test_caps_answer_records_and_marks_truncation(self):
        addresses = [f"8.8.8.{offset}" for offset in range(1, 41)]
        rrset = dns.rrset.from_text("example.com.", 30, "IN", "A", *addresses)
        answer = SimpleNamespace(
            response=SimpleNamespace(answer=[rrset]),
            rrset=rrset,
            canonical_name=dns.name.from_text("example.com."),
        )
        adapter = SystemDNSResolver(
            resolver=SimpleNamespace(resolve=AsyncMock(return_value=answer))
        )

        result = await adapter.query("example.com", "A")

        self.assertEqual(len(result.records), 32)
        self.assertTrue(result.truncated)


if __name__ == "__main__":
    unittest.main()
