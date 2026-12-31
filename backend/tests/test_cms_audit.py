import unittest
from datetime import datetime, timezone

from app.audits.cms import analyze_cms
from app.core.context import ScanContext
from app.core.safe_fetch import FetchError, SafeFetchResult


def page(body: bytes, content_type: str = "text/html; charset=utf-8") -> SafeFetchResult:
    return SafeFetchResult(
        requested_url="https://example.com/",
        final_url="https://example.com/",
        status_code=200,
        content_type=content_type,
        headers={},
        body=body,
        protocol="HTTP/1.1",
        response_bytes=len(body),
        elapsed_ms=5,
        redirect_chain=("https://example.com/",),
        redirect_count=0,
        fetched_at=datetime.now(timezone.utc),
    )


class FixtureFetcher:
    def __init__(self, results=None, failures=None):
        self.results = results or {}
        self.failures = failures or {}
        self.calls = []

    async def fetch(self, url, context):
        self.calls.append(url)
        if url in self.failures:
            raise FetchError(self.failures[url])
        return self.results[url]


def response(url: str, status: int, content_type: str | None = None) -> SafeFetchResult:
    return SafeFetchResult(
        requested_url=url,
        final_url=url,
        status_code=status,
        content_type=content_type,
        headers={},
        body=b"private endpoint body must not be returned",
        protocol="HTTP/1.1",
        response_bytes=43,
        elapsed_ms=2,
        redirect_chain=(url,),
        redirect_count=0,
        fetched_at=datetime.now(timezone.utc),
    )


class CMSAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_detects_wordpress_version_features_and_public_endpoints(self):
        markup = b'''<html><head><meta name="generator" content="WordPress 6.7.2">
          <link rel="stylesheet" href="/wp-includes/css/dist/block-library/style.css?ver=6.7.2">
          <script src="/wp-content/themes/sample/theme.js"></script></head>
          <body><div class="wp-block-group">Block</div></body></html>'''
        results = {
            "https://example.com/wp-json/": response("https://example.com/wp-json/", 200, "application/json"),
            "https://example.com/xmlrpc.php": response("https://example.com/xmlrpc.php", 405, "text/html"),
            "https://example.com/feed/": response("https://example.com/feed/", 200, "application/rss+xml"),
        }
        fetcher = FixtureFetcher(results)

        audit = await analyze_cms(page(markup), fetcher, ScanContext())
        findings = {item.check_id: item for item in audit.module.findings}

        self.assertEqual(audit.module.status, "completed")
        self.assertTrue(audit.observation.wordpress_detected)
        self.assertEqual(audit.observation.wordpress_version_hints[0]["version"], "6.7.2")
        self.assertTrue(audit.observation.gutenberg_hint)
        self.assertEqual(findings["WP-03"].status, "info")
        self.assertEqual([item.status for item in audit.observation.public_endpoints], ["available", "method_limited", "available"])
        self.assertIn("/wp-includes/css/dist/block-library/style.css", audit.model_dump_json())
        self.assertNotIn("?ver=", audit.model_dump_json())
        self.assertNotIn("private endpoint body", audit.model_dump_json())
        self.assertEqual(len(fetcher.calls), 3)

    async def test_unknown_page_does_not_claim_no_cms_or_probe_wordpress_endpoints(self):
        fetcher = FixtureFetcher()

        audit = await analyze_cms(page(b"<html><body>ordinary static page</body></html>"), fetcher, ScanContext())
        findings = {item.check_id: item for item in audit.module.findings}

        self.assertIsNone(audit.observation.wordpress_detected)
        self.assertEqual(findings["CMS-01"].status, "unknown")
        self.assertEqual(findings["WP-01"].status, "unknown")
        self.assertEqual(findings["WP-03"].status, "unknown")
        self.assertEqual(fetcher.calls, [])

    async def test_identifies_alternative_cms_without_wordpress_probe(self):
        markup = b'''<meta name="generator" content="Drupal 10">
            <script src="/sites/default/files/site.js"></script>
            <script>window.drupalSettings = {};</script>'''
        fetcher = FixtureFetcher()

        audit = await analyze_cms(page(markup), fetcher, ScanContext())
        findings = {item.check_id: item for item in audit.module.findings}

        self.assertFalse(audit.observation.wordpress_detected)
        self.assertEqual(audit.observation.candidates[0].platform, "Drupal")
        self.assertEqual(findings["WP-01"].status, "not_applicable")
        self.assertEqual(findings["WP-03"].status, "not_applicable")
        self.assertEqual(fetcher.calls, [])

    async def test_reports_ambiguous_cms_signatures_without_hiding_candidates(self):
        markup = b'''<meta name="generator" content="WordPress 6.7">
            <script src="https://static.wixstatic.com/site.js"></script>'''
        results = {
            f"https://example.com{path}": response(f"https://example.com{path}", 404, "text/html")
            for path in ("/wp-json/", "/xmlrpc.php", "/feed/")
        }

        audit = await analyze_cms(page(markup), FixtureFetcher(results), ScanContext())
        cms01 = next(item for item in audit.module.findings if item.check_id == "CMS-01")

        self.assertTrue(cms01.value["ambiguous"])
        self.assertEqual({candidate.platform for candidate in audit.observation.candidates}, {"WordPress", "Wix"})

    async def test_reports_multisite_and_block_theme_hints_only_when_markers_are_seen(self):
        markup = b'''<meta name="generator" content="WordPress 6.7">
          <link rel="stylesheet" href="/wp-content/uploads/sites/2/site.css">
          <link rel="alternate" href="/wp-content/themes/sample/theme.json">
          <div class="wp-block-template-part"></div>'''

        audit = await analyze_cms(page(markup), FixtureFetcher(), ScanContext())

        self.assertTrue(audit.observation.multisite_hint)
        self.assertTrue(audit.observation.gutenberg_hint)
        self.assertTrue(audit.observation.block_theme_hint)

    async def test_resource_versions_do_not_create_false_wordpress_core_conflicts(self):
        markup = b'''<meta name="generator" content="WordPress 6.7.2">
          <script src="/wp-includes/js/wp-embed.min.js?ver=6.8.1"></script>'''

        audit = await analyze_cms(page(markup), FixtureFetcher(), ScanContext())
        wp01 = next(item for item in audit.module.findings if item.check_id == "WP-01")

        self.assertFalse(audit.observation.version_conflict)
        self.assertEqual(wp01.value["version"], "6.7.2")
        self.assertEqual(wp01.status, "info")
        self.assertEqual(audit.observation.resource_version_hints[0]["version"], "6.8.1")
        self.assertEqual(wp01.confidence, "medium")

    async def test_conflicting_wordpress_generator_versions_are_reported(self):
        markup = b'''<meta name="generator" content="WordPress 6.7.2">
          <meta name="generator" content="WordPress 6.8.1">'''

        audit = await analyze_cms(page(markup), FixtureFetcher(), ScanContext())
        wp01 = next(item for item in audit.module.findings if item.check_id == "WP-01")

        self.assertTrue(audit.observation.version_conflict)
        self.assertIsNone(wp01.value["version"])
        self.assertEqual(wp01.status, "warning")
        self.assertEqual(wp01.confidence, "low")

    async def test_secondary_failure_keeps_static_evidence_and_marks_partial(self):
        markup = b'<meta name="generator" content="WordPress 6.7">'
        fetcher = FixtureFetcher(
            results={
                "https://example.com/wp-json/": response("https://example.com/wp-json/", 200, "application/json"),
                "https://example.com/feed/": response("https://example.com/feed/", 404, "text/html"),
            },
            failures={"https://example.com/xmlrpc.php": "timeout"},
        )

        audit = await analyze_cms(page(markup), fetcher, ScanContext())

        self.assertEqual(audit.module.status, "partial")
        self.assertTrue(audit.observation.wordpress_detected)
        self.assertEqual(audit.observation.public_endpoints[1].error, "timeout")
        self.assertIn("One or more public WordPress endpoint checks failed", audit.module.errors[0])

    async def test_oversized_rest_response_is_unknown_and_makes_endpoint_finding_partial(self):
        markup = b'<meta name="generator" content="WordPress 6.7">'
        fetcher = FixtureFetcher(
            results={
                "https://example.com/xmlrpc.php": response("https://example.com/xmlrpc.php", 405, "text/plain"),
                "https://example.com/feed/": response("https://example.com/feed/", 404, "text/html"),
            },
            failures={"https://example.com/wp-json/": "response_too_large"},
        )

        audit = await analyze_cms(page(markup), fetcher, ScanContext())
        wp03 = next(item for item in audit.module.findings if item.check_id == "WP-03")

        self.assertEqual(audit.module.status, "partial")
        self.assertEqual(audit.observation.public_endpoints[0].status, "response_too_large")
        self.assertEqual(wp03.status, "warning")
        self.assertIn("treat those endpoint results as unknown", wp03.recommendation)

    async def test_non_html_page_returns_unknown_cms(self):
        audit = await analyze_cms(page(b'{"ok":true}', "application/json"), FixtureFetcher(), ScanContext())

        self.assertEqual(audit.module.findings[0].status, "unknown")
        self.assertIsNone(audit.observation.wordpress_detected)


if __name__ == "__main__":
    unittest.main()
