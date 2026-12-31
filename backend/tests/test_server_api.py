import unittest

import httpx

from app.core.context import ScanContext
from app.core.safe_fetch import FetchError, FetchResponse, SafeFetcher
from app.main import app
from app.api.server import get_safe_fetcher


PUBLIC_IP = "93.184.216.34"


class FixtureResolver:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def resolve(self, host: str) -> list[str]:
        self.calls.append(host)
        return [PUBLIC_IP]


class FixtureTransport:
    def __init__(self, responses: list[FetchResponse]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    async def request(self, target, address: str, max_body_bytes: int) -> FetchResponse:
        self.calls.append(target.url)
        return self.responses.pop(0)


class FailingResolver:
    async def resolve(self, host: str) -> list[str]:
        raise OSError("sensitive resolver detail")


def make_fetcher(responses: list[FetchResponse]):
    resolver = FixtureResolver()
    transport = FixtureTransport(responses)
    fetcher = SafeFetcher(resolver=resolver, transport=transport)
    return fetcher, resolver, transport


class ServerApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.transport = httpx.ASGITransport(app=app)
        self.client = httpx.AsyncClient(transport=self.transport, base_url="http://test")

    async def asyncTearDown(self) -> None:
        await self.client.aclose()
        app.dependency_overrides.clear()

    async def test_server_endpoint_returns_typed_observations_and_omits_secrets(self) -> None:
        fetcher, _, transport = make_fetcher(
            [
                FetchResponse(
                    status_code=200,
                    headers={
                        "content-type": "text/html; charset=utf-8",
                        "cache-control": ("public", "max-age=60"),
                        "server": "FixtureServer/1.0 Authorization=secret-server-value",
                        "set-cookie": "session=secret-cookie",
                        "location": "https://example.com/private?token=secret-token",
                    },
                    body=b"Private content should not be returned",
                )
            ]
        )
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post(
            "/api/v1/audit/server", json={"url": "https://example.com/page?token=secret-token"}
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["module"]["status"], "completed")
        self.assertIn("HOST-02", [finding["check_id"] for finding in payload["module"]["findings"]])
        self.assertEqual(payload["observation"]["http_status"], 200)
        self.assertEqual(payload["observation"]["protocol"], "HTTP/1.1")
        self.assertEqual(
            payload["observation"]["response_bytes"], len(b"Private content should not be returned")
        )
        self.assertGreaterEqual(payload["observation"]["elapsed_ms"], 0)
        self.assertEqual(payload["observation"]["redirect_count"], 0)
        self.assertEqual(payload["observation"]["response_headers"]["cache-control"], ["public", "max-age=60"])
        self.assertNotIn("set-cookie", payload["observation"]["response_headers"])
        self.assertNotIn("secret-token", response.text)
        self.assertNotIn("secret-cookie", response.text)
        self.assertNotIn("secret-server-value", response.text)
        self.assertNotIn("Private content", response.text)
        self.assertEqual(transport.calls, ["https://example.com/page?token=secret-token"])

    async def test_redirect_chain_is_redacted_and_bounded(self) -> None:
        fetcher, _, transport = make_fetcher(
            [
                FetchResponse(302, {"location": "/final?secret=hidden"}, b""),
                FetchResponse(404, {"server": "fixture"}, b"not found"),
            ]
        )
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post("/api/v1/audit/server", json={"url": "https://example.com/start"})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["observation"]["http_status"], 404)
        self.assertEqual(payload["observation"]["redirect_count"], 1)
        self.assertEqual(
            payload["observation"]["redirect_chain"],
            ["https://example.com/start", "https://example.com/final"],
        )
        self.assertNotIn("hidden", response.text)
        self.assertEqual(len(transport.calls), 2)

    async def test_reports_same_host_https_upgrade(self) -> None:
        fetcher, _, _ = make_fetcher(
            [
                FetchResponse(301, {"location": "https://example.com/secure"}, b""),
                FetchResponse(200, {"server": "fixture"}, b"ok"),
            ]
        )
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post(
            "/api/v1/audit/server", json={"url": "http://example.com/start"}
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["observation"]["https_upgrade"])
        self.assertEqual(payload["observation"]["redirect_count"], 1)

    async def test_invalid_target_is_rejected_before_resolving(self) -> None:
        fetcher, resolver, transport = make_fetcher([])
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post(
            "/api/v1/audit/server", json={"url": "https://user:secret@example.com/?key=secret"}
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "invalid_target")
        self.assertNotIn("secret", response.text)
        self.assertEqual(resolver.calls, [])
        self.assertEqual(transport.calls, [])

    async def test_request_validation_error_does_not_echo_input(self) -> None:
        fetcher, resolver, transport = make_fetcher([])
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post(
            "/api/v1/audit/server", json={"url": "https://example.com/?token=secret", "extra": "secret"}
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "invalid_request")
        self.assertNotIn("secret", response.text)
        self.assertEqual(resolver.calls, [])
        self.assertEqual(transport.calls, [])

    async def test_fetch_failure_is_a_safe_gateway_error(self) -> None:
        fetcher = SafeFetcher(resolver=FailingResolver(), transport=FixtureTransport([]))
        app.dependency_overrides[get_safe_fetcher] = lambda: fetcher

        response = await self.client.post("/api/v1/audit/server", json={"url": "https://example.com/"})

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"]["code"], "fetch_failed")
        self.assertNotIn("sensitive resolver detail", response.text)


if __name__ == "__main__":
    unittest.main()
