import unittest

import httpx

from app.api.dns import get_dns_resolver
from app.core.dns_resolver import DNSLookup, DNSRecord
from app.main import app


class FixtureDNSResolver:
    def __init__(self):
        self.calls = []

    async def query(self, name, record_type):
        self.calls.append((name, record_type))
        if record_type == "A":
            return DNSLookup(name, record_type, "answer", (DNSRecord(name, "A", "93.184.216.34", 300),))
        return DNSLookup(name, record_type, "no_answer")


class DNSApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.resolver = FixtureDNSResolver()
        app.dependency_overrides[get_dns_resolver] = lambda: self.resolver
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        app.dependency_overrides.clear()

    async def test_dns_endpoint_returns_typed_result_using_fixture_resolver(self):
        response = await self.client.post(
            "/api/v1/audit/dns",
            json={"url": "https://example.com/path?token=secret"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["module"]["id"], "dns")
        self.assertEqual(payload["observation"]["query_scope"], "target_host_and_mail_domain")
        self.assertEqual(payload["observation"]["records"][0]["ttl_seconds"], 300)
        self.assertEqual(len(self.resolver.calls), 8)
        self.assertNotIn("token=secret", response.text)

    async def test_email_domain_must_be_target_or_parent(self):
        response = await self.client.post(
            "/api/v1/audit/dns",
            json={"url": "https://example.com/", "email_domain": "other.example"},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.resolver.calls, [])

    async def test_dkim_selector_is_validated(self):
        response = await self.client.post(
            "/api/v1/audit/dns",
            json={"url": "https://example.com/", "dkim_selector": "bad.selector"},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.resolver.calls, [])

    async def test_invalid_url_is_rejected_without_dns_queries(self):
        response = await self.client.post(
            "/api/v1/audit/dns", json={"url": "https://127.0.0.1/"}
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.resolver.calls, [])


if __name__ == "__main__":
    unittest.main()
