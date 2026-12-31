import unittest
from datetime import datetime, timezone

import httpx

from app.api.server import get_safe_fetcher
from app.core.safe_fetch import FetchResponse, SafeFetcher
from app.main import app


class FixtureResolver:
    async def resolve(self, host):
        return ["93.184.216.34"]


class FixtureTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    async def request(self, target, address, max_body_bytes):
        self.calls.append(target.path)
        return self.responses[target.path]


class CMSApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        app.dependency_overrides.clear()

    async def test_cms_endpoint_returns_wordpress_findings_with_bounded_fetches(self):
        transport = FixtureTransport({
            "/": FetchResponse(200, {"content-type": "text/html"}, b'<meta name="generator" content="WordPress 6.7">'),
            "/wp-json/": FetchResponse(200, {"content-type": "application/json"}, b'{"routes":{}}'),
            "/xmlrpc.php": FetchResponse(405, {"content-type": "text/html"}, b"not exposed"),
            "/feed/": FetchResponse(200, {"content-type": "application/rss+xml"}, b"private feed body"),
        })
        fetcher = SafeFetcher(resolver=FixtureResolver(), transport=transport)
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post("/api/v1/audit/cms", json={"url": "https://example.com/"})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["module"]["id"], "cms")
        self.assertTrue(payload["observation"]["wordpress_detected"])
        self.assertEqual(payload["observation"]["http_request_count"], 4)
        self.assertIn("WP-03", [item["check_id"] for item in payload["module"]["findings"]])
        self.assertEqual(len(transport.calls), 4)
        self.assertNotIn("private feed body", response.text)

    async def test_invalid_target_is_rejected_before_transport(self):
        transport = FixtureTransport({})
        app.dependency_overrides[get_safe_fetcher] = lambda: SafeFetcher(
            resolver=FixtureResolver(), transport=transport
        )

        response = await self.client.post("/api/v1/audit/cms", json={"url": "https://127.0.0.1/"})

        self.assertEqual(response.status_code, 422)
        self.assertEqual(transport.calls, [])


if __name__ == "__main__":
    unittest.main()
