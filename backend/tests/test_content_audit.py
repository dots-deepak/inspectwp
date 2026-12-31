import unittest
from datetime import datetime, timezone

from app.audits.content import analyze_content
from app.core.context import ScanContext
from app.core.safe_fetch import FetchError, SafeFetchResult


def result(url, body=b"", status=200, content_type="text/html; charset=utf-8", headers=None):
    return SafeFetchResult(
        requested_url=url,
        final_url=url,
        status_code=status,
        content_type=content_type,
        headers=headers or {},
        body=body,
        protocol="HTTP/1.1",
        response_bytes=len(body),
        elapsed_ms=2,
        redirect_chain=(url,),
        redirect_count=0,
        fetched_at=datetime.now(timezone.utc),
    )


class FixtureFetcher:
    def __init__(self, responses=None, failures=None):
        self.responses = responses or {}
        self.failures = failures or {}
        self.calls = []

    async def fetch(self, url, context):
        self.calls.append(url)
        await context.consume_request()
        if url in self.failures:
            raise FetchError(self.failures[url])
        return self.responses[url]


async def analyze_with_primary_request(page, fetcher, context):
    await context.consume_request()
    return await analyze_content(page, fetcher, context)


class ContentAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_parses_content_and_checks_only_selected_same_origin_resources(self):
        html = b'''<!doctype html><html lang="en-GB"><head>
        <meta charset="utf-8"><meta name="viewport" content="width=device-width">
        <meta name="google-site-verification" content="secret-verify-value">
        <link rel="icon" href="/favicon.png?token=private">
        <link rel="alternate" type="application/rss+xml" href="/feed.xml">
        <link rel="stylesheet" href="/site.css"><link rel="stylesheet" href="http://cdn.example/site.css">
        <script src="https://www.googletagmanager.com/gtm.js?id=private"></script>
        <title>Not body copy</title></head><body><h1>Welcome world</h1><h3>Details</h3>
        <iframe src="http://video.example/embed"></iframe>
        <img src="https://example.com/photo.webp" alt="A photo" width="640" height="480">
        <img src="/decorative.png" alt=""><img src="/missing.png"><script>hidden text</script>
        <div id="same"></div><div id="same"></div></body></html>'''
        favicon = result("https://example.com/favicon.png", b"png", content_type="image/png")
        feed = result("https://example.com/feed.xml", b"<rss version='2.0'><channel/></rss>", content_type="application/rss+xml")
        fetcher = FixtureFetcher({"https://example.com/favicon.png": favicon, "https://example.com/feed.xml": feed})

        audit = await analyze_with_primary_request(result("https://example.com/", html), fetcher, ScanContext(max_requests=3))
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(audit.module.status, "completed")
        self.assertEqual(fetcher.calls, ["https://example.com/favicon.png", "https://example.com/feed.xml"])
        self.assertEqual(audit.observation.http_request_count, 3)
        self.assertEqual(audit.observation.language, "en-GB")
        self.assertEqual(audit.observation.charset, "utf-8")
        self.assertEqual(audit.observation.heading_counts["h1"], 1)
        self.assertEqual(audit.observation.heading_counts["h3"], 1)
        self.assertEqual(audit.observation.word_count_estimate, 3)
        self.assertEqual(audit.observation.images_missing_alt, 1)
        self.assertEqual(audit.observation.images_empty_alt, 1)
        self.assertEqual(audit.observation.images_with_dimensions, 1)
        self.assertEqual(audit.observation.feed_root_type, "rss")
        self.assertEqual(audit.observation.webmaster_markers, ["google_search_console"])
        self.assertEqual(audit.observation.analytics_markers, ["google_tag_manager"])
        self.assertEqual(findings["HTML-04"].value["mixed_active_count"], 2)
        self.assertEqual(audit.observation.duplicate_id_count, 1)
        self.assertEqual(findings["HTML-04"].value["runtime_checks"], "not_run")
        self.assertEqual(findings["CONT-01"].status, "info")
        self.assertEqual(findings["SEO-08"].status, "warning")
        payload = audit.model_dump_json()
        self.assertNotIn("secret-verify-value", payload)
        self.assertNotIn("token=private", payload)
        self.assertNotIn("googletagmanager.com", payload)
        self.assertNotIn("Welcome world", payload)

    async def test_external_icon_and_feed_are_not_fetched(self):
        html = b'''<html><head><link rel="icon" href="https://other.example/icon.png">
        <link rel="alternate" type="application/rss+xml" href="https://other.example/feed"></head></html>'''
        fetcher = FixtureFetcher()

        audit = await analyze_with_primary_request(result("https://example.com/", html), fetcher, ScanContext(max_requests=3))

        self.assertEqual(fetcher.calls, [])
        self.assertEqual(audit.observation.favicon.status, "not_checked")
        self.assertEqual(audit.observation.feed.status, "not_checked")
        self.assertEqual(audit.observation.http_request_count, 1)
        findings = {finding.check_id: finding for finding in audit.module.findings}
        self.assertEqual(findings["CONT-01"].status, "warning")
        self.assertEqual(findings["CONT-01"].recommendation, "Review whether this page should have a clear primary H1 heading.")
        self.assertEqual(findings["SEO-08"].status, "warning")

    async def test_secondary_failures_preserve_static_results(self):
        html = b"<!doctype html><html><body><h1>Still parsed</h1><img src='/x'></body></html>"
        fetcher = FixtureFetcher(failures={"https://example.com/favicon.ico": "timeout"})

        audit = await analyze_with_primary_request(result("https://example.com/", html), fetcher, ScanContext(max_requests=3))

        self.assertEqual(audit.module.status, "partial")
        self.assertEqual(audit.observation.heading_counts["h1"], 1)
        self.assertEqual(audit.observation.favicon.status, "fetch_failed")
        self.assertEqual(audit.observation.http_request_count, 2)

    async def test_non_html_response_has_explicit_unknown_content_checks(self):
        audit = await analyze_with_primary_request(result("https://example.com/file", b"text", content_type="text/plain"), FixtureFetcher(), ScanContext())

        self.assertFalse(audit.observation.is_html)
        self.assertEqual(audit.observation.parse_status, "not_applicable")
        self.assertIsNone(audit.observation.word_count_estimate)
        self.assertEqual(audit.observation.browser_runtime_checks, "not_run")


if __name__ == "__main__":
    unittest.main()
