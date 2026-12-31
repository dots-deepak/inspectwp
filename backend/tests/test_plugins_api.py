import unittest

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


class PluginApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        app.dependency_overrides.clear()

    async def test_plugin_endpoint_returns_one_page_static_detection(self):
        transport = FixtureTransport({
            "/": FetchResponse(200, {"content-type": "text/html"}, b'<script src="/wp-content/plugins/woocommerce/app.js?ver=9.1"></script>'),
        })
        app.dependency_overrides[get_safe_fetcher] = lambda: SafeFetcher(resolver=FixtureResolver(), transport=transport)

        response = await self.client.post("/api/v1/audit/plugins", json={"url": "https://example.com/"})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["module"]["id"], "plugins")
        self.assertEqual(payload["observation"]["plugins"][0]["slug"], "woocommerce")
        self.assertEqual(payload["observation"]["http_request_count"], 1)
        self.assertEqual(payload["observation"]["metadata_provider_requests"], 0)
        self.assertEqual(transport.calls, ["/"])

    async def test_invalid_target_is_rejected_before_transport(self):
        transport = FixtureTransport({})
        app.dependency_overrides[get_safe_fetcher] = lambda: SafeFetcher(resolver=FixtureResolver(), transport=transport)

        response = await self.client.post("/api/v1/audit/plugins", json={"url": "https://127.0.0.1/"})

        self.assertEqual(response.status_code, 422)
        self.assertEqual(transport.calls, [])


if __name__ == "__main__":
    unittest.main()
