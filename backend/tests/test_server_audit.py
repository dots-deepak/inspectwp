import unittest
from datetime import datetime, timezone

from app.audits.server import analyze_server_response
from app.core.safe_fetch import SafeFetchResult


class ServerAuditTests(unittest.TestCase):
    def result(self, headers: dict[str, tuple[str, ...]]):
        return SafeFetchResult(
            requested_url="https://example.com/page",
            final_url="https://example.com/final",
            status_code=200,
            content_type="text/html",
            headers=headers,
            body=b"synthetic body must not be returned",
            protocol="HTTP/1.1",
            response_bytes=37,
            elapsed_ms=12,
            redirect_chain=("https://example.com/page", "https://example.com/final"),
            redirect_count=1,
            fetched_at=datetime.now(timezone.utc),
        )

    def test_maps_status_headers_redirects_protocol_and_cache_hints(self) -> None:
        result = self.result(
            {
                "cache-control": ("public", "max-age=60"),
                "server": ("FixtureServer/1.0",),
                "x-powered-by": ("PHP/8.4",),
                "cf-ray": ("fixture-marker",),
            }
        )

        audit = analyze_server_response(result, started_at=datetime(2026, 12, 31, tzinfo=timezone.utc))

        self.assertEqual(audit.observation.http_status, 200)
        self.assertEqual(audit.observation.redirect_count, 1)
        self.assertEqual(audit.observation.protocol, "HTTP/1.1")
        self.assertEqual(audit.observation.response_bytes, 37)
        self.assertEqual(audit.observation.response_headers["cache-control"], ["public", "max-age=60"])
        self.assertEqual(audit.observation.cache_headers["cache-control"], ["public", "max-age=60"])
        self.assertTrue(any(hint.source_header == "x-powered-by" for hint in audit.observation.technology_hints))
        self.assertEqual([finding.check_id for finding in audit.module.findings], [
            "SRV-01", "SRV-02", "SRV-03", "SRV-04", "HOST-02", "SRV-06"
        ])
        host = next(finding for finding in audit.module.findings if finding.check_id == "HOST-02")
        self.assertEqual(host.value["php_version_hint"], "8.4")
        self.assertEqual(host.value["php_hint_confidence"], "low")
        self.assertEqual(host.value["server_banner_confidence"], "low")
        self.assertEqual(host.value["protocol"], "HTTP/1.1")
        self.assertEqual(host.value["compression_state"], "not_advertised")
        self.assertNotIn("synthetic body", audit.model_dump_json())

    def test_missing_optional_headers_are_unknown_not_failures(self) -> None:
        audit = analyze_server_response(self.result({}), started_at=datetime.now(timezone.utc))

        by_id = {finding.check_id: finding for finding in audit.module.findings}
        self.assertEqual(by_id["SRV-04"].status, "unknown")
        self.assertEqual(by_id["SRV-06"].status, "unknown")
        self.assertEqual(by_id["SRV-04"].severity, "none")
        self.assertIsNone(by_id["HOST-02"].value["php_version_hint"])
        self.assertIsNone(by_id["HOST-02"].value["server_banner"])
        self.assertEqual(by_id["HOST-02"].value["php_hint_confidence"], "unknown")
        self.assertEqual(by_id["HOST-02"].value["compression_state"], "not_advertised")

    def test_host02_reports_identity_content_encoding(self) -> None:
        audit = analyze_server_response(
            self.result({"content-encoding": ("identity",)}),
            started_at=datetime.now(timezone.utc),
        )

        host02 = next(finding for finding in audit.module.findings if finding.check_id == "HOST-02")
        self.assertEqual(host02.value["content_encoding"], ["identity"])
        self.assertEqual(host02.value["compression_state"], "identity")


if __name__ == "__main__":
    unittest.main()
