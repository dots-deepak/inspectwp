import unittest
from datetime import datetime, timezone

from app.audits.seo import analyze_seo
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
        elapsed_ms=3,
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
        if url in self.failures:
            raise FetchError(self.failures[url])
        return self.responses[url]


class SEOAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_page_metadata_robots_sitemap_and_schema_with_three_request_limit(self):
        html = b'''<!doctype html><html lang="en-GB"><head>
          <title>Example <b>services</b></title><title>Second title</title>
          <meta name="description" content="Public description with owner@example.com">
          <meta name="robots" content="index, follow">
          <link rel="canonical" href="/current?token=private#section">
          <link rel="alternate" hreflang="fr" href="/fr/">
          <link rel="alternate" type="application/rss+xml" href="/feed.xml">
          <meta property="og:title" content="Example Site">
          <meta property="og:url" content="https://example.com/?access_token=private">
          <meta name="twitter:card" content="summary">
          <script type="application/ld+json">{"@type":"Organization","name":"Example"}</script>
          </head><body></body></html>'''
        robots = b"User-agent: *\nDisallow: /private\nAllow: /public\nSitemap: https://example.com/sitemap.xml\n"
        sitemap = b'''<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/</loc></url><url><loc>https://example.com/about</loc></url></urlset>'''
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", robots, content_type="text/plain"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", sitemap, content_type="application/xml"),
        })

        audit = await analyze_seo(
            result("https://example.com/", html, headers={"x-robots-tag": ("noindex, nofollow",)}),
            fetcher, ScanContext(),
        )
        findings = {item.check_id: item for item in audit.module.findings}

        self.assertEqual(audit.module.status, "completed")
        self.assertTrue(findings["SEO-01"].value["title"]["duplicate"])
        self.assertEqual(audit.observation.canonical_urls, ["https://example.com/current"])
        self.assertIn("noindex", audit.observation.x_robots_tag)
        self.assertEqual(audit.observation.language, "en-GB")
        self.assertEqual(audit.observation.hreflang[0]["hreflang"], "fr")
        self.assertEqual(audit.observation.open_graph[0].key, "og:title")
        self.assertEqual(audit.observation.twitter_cards[0].key, "twitter:card")
        self.assertEqual(audit.observation.feed_links, ["https://example.com/feed.xml"])
        self.assertTrue(findings["SEO-07"].value["noindex_observed"])
        self.assertEqual(audit.observation.robots_directive_counts["disallow"], 1)
        self.assertEqual(audit.observation.sitemap_kind, "urlset")
        self.assertEqual(audit.observation.sitemap_entry_count, 2)
        self.assertEqual(audit.observation.jsonld_types, ["Organization"])
        self.assertEqual(audit.observation.http_request_count, 3)
        self.assertNotIn("token=private", audit.model_dump_json())
        self.assertNotIn("access_token=private", audit.model_dump_json())
        self.assertNotIn("owner@example.com", audit.model_dump_json())
        self.assertNotIn("https://example.com/</loc>", audit.model_dump_json())
        self.assertEqual(len(fetcher.calls), 2)

    async def test_external_sitemap_is_not_fetched_and_same_origin_default_is_checked(self):
        robots = b"User-agent: *\nSitemap: https://other.example/sitemap.xml\n"
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", robots, content_type="text/plain"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", b"<urlset/>", content_type="application/xml"),
        })

        audit = await analyze_seo(result("https://example.com/", b"<html></html>"), fetcher, ScanContext())

        self.assertNotIn("https://other.example/sitemap.xml", fetcher.calls)
        self.assertIn("https://example.com/sitemap.xml", fetcher.calls)
        self.assertEqual(audit.observation.sitemap_kind, "urlset")

    async def test_sitemap_index_is_classified_without_fetching_children(self):
        robots = b"Sitemap: https://example.com/sitemap_index.xml\n"
        sitemap_index = b'''<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <sitemap><loc>https://example.com/sitemap-pages.xml</loc></sitemap></sitemapindex>'''
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", robots, content_type="text/plain"),
            "https://example.com/sitemap_index.xml": result("https://example.com/sitemap_index.xml", sitemap_index, content_type="application/xml"),
        })

        audit = await analyze_seo(result("https://example.com/", b"<html/>"), fetcher, ScanContext())

        self.assertEqual(audit.observation.sitemap_kind, "sitemapindex")
        self.assertEqual(audit.observation.sitemap_entry_count, 1)
        self.assertTrue(audit.observation.sitemap_children_not_fetched)
        self.assertEqual(len(fetcher.calls), 2)

    async def test_fetch_failure_marks_partial_but_keeps_page_metadata(self):
        fetcher = FixtureFetcher(failures={"https://example.com/robots.txt": "timeout"}, responses={
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", status=404, content_type="text/html"),
        })

        audit = await analyze_seo(result("https://example.com/", b"<title>Still visible</title>"), fetcher, ScanContext())

        self.assertEqual(audit.module.status, "partial")
        self.assertEqual(audit.observation.title.values, ["Still visible"])
        self.assertEqual(audit.observation.robots_txt.error, "timeout")

    async def test_empty_title_and_description_are_present_with_zero_lengths(self):
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", status=404, content_type="text/html"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", status=404, content_type="text/html"),
        })

        audit = await analyze_seo(
            result("https://example.com/", b'<title></title><meta name="description" content="">'),
            fetcher, ScanContext(),
        )
        seo01 = next(item for item in audit.module.findings if item.check_id == "SEO-01")

        self.assertEqual(audit.observation.title.count, 1)
        self.assertEqual(audit.observation.title.values, [""])
        self.assertEqual(audit.observation.description.count, 1)
        self.assertEqual(seo01.value["title_length"], [0])

    async def test_missing_metadata_is_unknown_with_unknown_confidence(self):
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", status=404, content_type="text/html"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", status=404, content_type="text/html"),
        })

        audit = await analyze_seo(result("https://example.com/", b"<html></html>"), fetcher, ScanContext())
        seo01 = next(item for item in audit.module.findings if item.check_id == "SEO-01")
        seo05 = next(item for item in audit.module.findings if item.check_id == "SEO-05")

        self.assertEqual(seo01.status, "warning")
        self.assertEqual(seo01.severity, "low")
        self.assertIn("Add a concise meta description", seo01.recommendation)
        self.assertEqual(seo05.confidence, "unknown")

    async def test_non_html_page_keeps_unavailable_metadata_unknown(self):
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", status=404, content_type="text/html"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", status=404, content_type="text/html"),
        })

        audit = await analyze_seo(result("https://example.com/file.pdf", b"binary", content_type="application/pdf"), fetcher, ScanContext())
        seo01 = next(item for item in audit.module.findings if item.check_id == "SEO-01")

        self.assertEqual(seo01.status, "unknown")
        self.assertEqual(seo01.severity, "none")
        self.assertEqual(seo01.confidence, "unknown")

    async def test_sitemap_candidate_limit_is_explicit(self):
        robots = "\n".join(f"Sitemap: https://example.com/sitemap{index}.xml" for index in range(21)).encode()
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", robots, content_type="text/plain"),
            "https://example.com/sitemap0.xml": result("https://example.com/sitemap0.xml", b"<urlset/>", content_type="application/xml"),
        })

        audit = await analyze_seo(result("https://example.com/", b"<html/>"), fetcher, ScanContext())

        self.assertEqual(audit.observation.sitemap_declaration_count, 21)
        self.assertEqual(len(audit.observation.sitemap_candidates), 16)
        self.assertTrue(audit.observation.sitemap_candidates_truncated)

    async def test_unsafe_xml_declaration_is_rejected_without_returning_sitemap_values(self):
        unsafe_xml = b"<!DOCTYPE urlset [<!ENTITY x SYSTEM 'file:///private'>]><urlset>&x;</urlset>"
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", status=404, content_type="text/html"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", unsafe_xml, content_type="application/xml"),
        })

        audit = await analyze_seo(result("https://example.com/", b"<html/>"), fetcher, ScanContext())

        self.assertEqual(audit.observation.sitemap.status, "unsafe_xml_declaration")
        self.assertIsNone(audit.observation.sitemap_entry_count)
        self.assertNotIn("file:///private", audit.model_dump_json())

    async def test_malformed_jsonld_and_oversized_jsonld_are_bounded(self):
        html = b'<script type="application/ld+json">{bad}</script><script type="application/ld+json">' + b" " * 33_000 + b"</script>"
        fetcher = FixtureFetcher({
            "https://example.com/robots.txt": result("https://example.com/robots.txt", status=404, content_type="text/html"),
            "https://example.com/sitemap.xml": result("https://example.com/sitemap.xml", status=404, content_type="text/html"),
        })

        audit = await analyze_seo(result("https://example.com/", html), fetcher, ScanContext())

        self.assertEqual(audit.observation.jsonld_script_count, 2)
        self.assertEqual(audit.observation.jsonld_parse_errors, 2)
        self.assertEqual(audit.observation.jsonld_oversized_count, 1)


if __name__ == "__main__":
    unittest.main()
