import unittest
from datetime import datetime, timedelta, timezone

from app.audits.security import analyze_security_response
from app.core.safe_fetch import SafeFetchResult


def result(*, headers=None, body=b"", cookies=(), tls=None, final_url="https://example.com/"):
    return SafeFetchResult(
        requested_url="https://example.com/",
        final_url=final_url,
        status_code=200,
        content_type="text/html; charset=utf-8",
        headers=headers or {},
        body=body,
        protocol="HTTP/1.1",
        response_bytes=len(body),
        elapsed_ms=10,
        redirect_chain=("https://example.com/",),
        redirect_count=0,
        fetched_at=datetime.now(timezone.utc),
        cookie_attributes=cookies,
        tls_metadata=tls,
    )


class SecurityAuditTests(unittest.TestCase):
    def test_reports_headers_tls_cookie_attributes_and_mixed_content_without_body(self):
        target_html = (
            b'<script src="http://cdn.example.net/app.js?secret=hide"></script>'
            b'<img src="http://img.example.net/a.png">'
            b'<iframe src="http://frame.example.net/"></iframe>'
        )
        audit = analyze_security_response(
            result(
                headers={
                    "content-security-policy": ("default-src 'self'; frame-ancestors 'none'",),
                    "strict-transport-security": ("max-age=3600; includeSubDomains",),
                    "x-content-type-options": ("nosniff",),
                    "access-control-allow-origin": ("https://client.example",),
                },
                body=target_html,
                cookies=({
                    "secure": True, "httponly": True, "samesite": "Lax",
                    "domain": "example.com", "path": "/", "max_age": 60, "expires": None,
                },),
                tls={"verified": True, "hostname": "example.com", "protocol": "TLSv1.3",
                     "cipher": "TLS_AES_128_GCM_SHA256", "cipher_bits": 128,
                     "subject": "example.com", "issuer": "Fixture CA", "not_before": "Jan  1 00:00:00 2026 GMT",
                     "not_after": (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%b %d %H:%M:%S %Y GMT")},
            ),
            started_at=datetime.now(timezone.utc),
        )
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(findings["SEC-02"].status, "pass")
        self.assertEqual(findings["SEC-04"].value["frame_ancestors"], True)
        self.assertEqual(findings["SEC-05"].value["max_age"], 3600)
        self.assertEqual(findings["SEC-06"].value["csp_frame_ancestors_present"], True)
        self.assertEqual(findings["SEC-10"].value["active_origins"], [
            "http://cdn.example.net", "http://frame.example.net"
        ])
        self.assertEqual(findings["SEC-10"].value["passive_origins"], ["http://img.example.net"])
        self.assertEqual(findings["SEC-11"].value["cookie_count"], 1)
        self.assertNotIn("secret=hide", audit.model_dump_json())
        self.assertNotIn("target_html", audit.model_dump_json())

    def test_http_marks_tls_and_https_only_checks_not_applicable(self):
        audit = analyze_security_response(result(final_url="http://example.com/"))
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(findings["SEC-01"].status, "unknown")
        self.assertEqual(findings["SEC-02"].status, "not_applicable")
        self.assertEqual(findings["SEC-03"].status, "not_applicable")
        self.assertEqual(findings["SEC-10"].status, "not_applicable")

    def test_absent_optional_headers_are_unknown_or_not_applicable(self):
        audit = analyze_security_response(result())
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(findings["SEC-08"].status, "unknown")
        self.assertFalse(findings["SEC-07"].value["referrer_policy_present"])
        self.assertIsNone(findings["SEC-07"].value["referrer_syntax_valid"])
        self.assertFalse(findings["SEC-07"].value["permissions_policy_present"])
        self.assertIsNone(findings["SEC-07"].value["permissions_policy_syntax_valid"])
        self.assertEqual(findings["SEC-11"].status, "unknown")
        self.assertEqual(findings["SEC-16"].status, "unknown")

    def test_unsafe_or_malformed_policy_signals_are_reported_without_echoing_values(self):
        audit = analyze_security_response(
            result(headers={
                "content-security-policy": ("default-src 'self'; script-src 'unsafe-eval'",),
                "strict-transport-security": ("max-age=0",),
                "x-frame-options": ("INVALID",),
                "x-content-type-options": ("invalid",),
                "referrer-policy": ("token=private-value",),
            })
        )
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(findings["SEC-04"].status, "warning")
        self.assertEqual(findings["SEC-05"].status, "warning")
        self.assertEqual(findings["SEC-06"].status, "warning")
        self.assertFalse(findings["SEC-06"].value["x_frame_options"])
        self.assertFalse(findings["SEC-07"].value["referrer_syntax_valid"])
        self.assertNotIn("private-value", audit.model_dump_json())

    def test_certificate_expiry_and_inconsistent_cors_are_flagged(self):
        expiry_soon = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%b %d %H:%M:%S %Y GMT")
        audit = analyze_security_response(result(
            tls={"verified": True, "hostname": "example.com", "protocol": "TLSv1.3",
                 "cipher": "TLS_AES_128_GCM_SHA256", "cipher_bits": 128,
                 "subject": "example.com", "issuer": "Fixture CA", "not_after": expiry_soon},
            headers={"access-control-allow-origin": ("*",), "access-control-allow-credentials": ("true",)},
        ))
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(findings["SEC-02"].status, "warning")
        self.assertTrue(findings["SEC-02"].value["expires_within_30_days"])
        self.assertEqual(findings["SEC-16"].status, "warning")
        self.assertTrue(findings["SEC-16"].value["inconsistency_observed"])


if __name__ == "__main__":
    unittest.main()
