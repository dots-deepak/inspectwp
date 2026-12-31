import unittest

import httpx

from app.main import app
from app.core.models import AuditRequest, AuditResult, ScanResult, TargetResult


class HealthApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_returns_typed_non_sensitive_data(self) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "ok", "service": "inspect-wp-backend", "api_version": "1.0"},
        )

    def test_audit_contract_models_reject_extra_request_fields(self) -> None:
        request = AuditRequest(url="https://example.com/")
        result = AuditResult(
            target=TargetResult(requested_url="https://example.com/"),
            scan=ScanResult(started_at="2026-12-30T00:00:00Z", duration_ms=0, status="failed"),
        )

        self.assertEqual(request.url, "https://example.com/")
        self.assertEqual(result.schema_version, "1.0")
        with self.assertRaises(ValueError):
            AuditRequest(url="https://example.com/", extra="nope")


if __name__ == "__main__":
    unittest.main()
