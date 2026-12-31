import unittest

import httpx

from app.api.server import get_safe_fetcher
from app.core.safe_fetch import FetchError, FetchResponse, SafeFetcher
from app.main import app


PUBLIC_IP = "93.184.216.34"


class FixtureResolver:
    def __init__(self):
        self.calls = []

    async def resolve(self, host):
        self.calls.append(host)
        return [PUBLIC_IP]


class FixtureTransport:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def request(self, target, address, max_body_bytes):
        self.calls.append(target.url)
        return self.response


class SecurityApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.resolver = FixtureResolver()
        self.transport = FixtureTransport(FetchResponse(
            200,
            {
                "content-type": "text/html",
                "content-security-policy": "default-src 'self'",
                "x-content-type-options": "nosniff",
            },
            b'<script src="http://cdn.example/app.js"></script>',
            cookie_attributes=({"secure": False, "httponly": True, "samesite": None,
                                "domain": None, "path": "/", "max_age": None, "expires": None},),
            tls_metadata={"verified": True, "hostname": "example.com", "protocol": "TLSv1.3"},
        ))
        fetcher = SafeFetcher(resolver=self.resolver, transport=self.transport)
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        app.dependency_overrides.clear()

    async def test_endpoint_uses_one_fixture_fetch_and_returns_security_findings(self):
        response = await self.client.post("/api/v1/audit/security", json={"url": "https://example.com/"})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["module"]["id"], "security")
        ids = {finding["check_id"] for finding in payload["module"]["findings"]}
        self.assertTrue({"SEC-01", "SEC-02", "SEC-03", "SEC-04", "SEC-10", "SEC-11", "SEC-16"}.issubset(ids))
        self.assertEqual(self.resolver.calls, ["example.com"])
        self.assertEqual(self.transport.calls, ["https://example.com/"])
        self.assertNotIn("<script", response.text)
        self.assertNotIn("cookie-value", response.text)
        self.assertEqual(payload["observation"]["cookie_attributes"][0]["httponly"], True)
        self.assertEqual(payload["observation"]["cookie_attributes"][0]["secure"], False)

    async def test_invalid_url_is_rejected_without_resolving(self):
        response = await self.client.post("/api/v1/audit/security", json={"url": "http://127.0.0.1/"})

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.resolver.calls, [])
        self.assertEqual(self.transport.calls, [])

    async def test_certificate_verification_failure_is_safe_and_explicit(self):
        class FailingTransport:
            async def request(self, target, address, max_body_bytes):
                raise FetchError("tls_verification_failed")

        fetcher = SafeFetcher(resolver=self.resolver, transport=FailingTransport())
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post("/api/v1/audit/security", json={"url": "https://example.com/"})

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"]["code"], "tls_verification_failed")
        self.assertNotIn("certificate detail", response.text)


if __name__ == "__main__":
    unittest.main()
