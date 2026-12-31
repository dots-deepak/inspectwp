import unittest
from datetime import datetime, timezone

from app.audits.plugins import analyze_plugins
from app.core.context import ScanContext
from app.core.safe_fetch import SafeFetchResult


def page(body=b"", url="https://example.com/", content_type="text/html; charset=utf-8"):
    return SafeFetchResult(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type=content_type,
        headers={},
        body=body,
        protocol="HTTP/1.1",
        response_bytes=len(body),
        elapsed_ms=3,
        redirect_chain=(url,),
        redirect_count=0,
        fetched_at=datetime.now(timezone.utc),
    )


class PluginAuditTests(unittest.IsolatedAsyncioTestCase):
    async def context(self):
        context = ScanContext(max_requests=6)
        await context.consume_request()
        return context

    async def test_deduplicates_plugin_paths_and_keeps_low_confidence_version_hints(self):
        html = b'''<html><head>
        <link rel="stylesheet" href="/wp-content/plugins/woocommerce/assets/css/store.css?ver=8.4.1">
        <script src="https://cdn.example/wp-content/plugins/woocommerce/assets/js/shop.js?ver=8.4.1"></script>
        <script src="/wp-content/plugins/elementor/assets/js/frontend.js?ver=3.20"></script>
        <link href="/wp-content/plugins/custom-checkout/assets/style.css?ver=secret-token">
        </head></html>'''

        audit = analyze_plugins(page(html), await self.context())
        plugins = {item.slug: item for item in audit.observation.plugins}
        findings = {item.check_id: item for item in audit.module.findings}

        self.assertEqual(audit.module.id, "plugins")
        self.assertEqual(audit.observation.observed_plugin_count, 3)
        self.assertEqual(plugins["woocommerce"].observed_resource_count, 2)
        self.assertEqual(plugins["woocommerce"].version_hints, ["8.4.1"])
        self.assertEqual(plugins["woocommerce"].version_hint_source, "asset_query_parameter")
        self.assertEqual(plugins["woocommerce"].version_hint_confidence, "low")
        self.assertEqual(plugins["woocommerce"].category, "commerce")
        self.assertEqual(plugins["elementor"].category, "builder")
        self.assertEqual(plugins["custom-checkout"].category, "unclassified")
        self.assertEqual(audit.observation.category_counts["commerce"], 1)
        self.assertEqual(findings["PLG-03"].status, "not_run")
        self.assertEqual(audit.observation.metadata_provider_requests, 0)
        self.assertNotIn("secret-token", audit.model_dump_json())
        self.assertNotIn("store.css", audit.model_dump_json())

    async def test_conflicting_versions_are_flagged_but_not_confirmed(self):
        html = b'''<link href="/wp-content/plugins/wordpress-seo/css/a.css?ver=22.1">
        <script src="/wp-content/plugins/wordpress-seo/js/a.js?ver=23.0"></script>'''

        audit = analyze_plugins(page(html), await self.context())
        plugin = audit.observation.plugins[0]
        plg02 = next(item for item in audit.module.findings if item.check_id == "PLG-02")

        self.assertEqual(plugin.version_hints, ["22.1", "23.0"])
        self.assertTrue(plugin.version_hint_conflict)
        self.assertEqual(plg02.status, "warning")
        self.assertFalse(plg02.value["version_hints_are_confirmed"])

    async def test_no_plugin_evidence_is_unknown_not_an_empty_inventory_claim(self):
        audit = analyze_plugins(page(b"<html><body><p>Static fixture</p></body></html>"), await self.context())
        plg01 = next(item for item in audit.module.findings if item.check_id == "PLG-01")

        self.assertEqual(plg01.status, "unknown")
        self.assertFalse(audit.observation.plugin_path_evidence)
        self.assertEqual(audit.observation.observed_plugin_count, 0)
        self.assertIn("not proof", plg01.limitations[0])

    async def test_non_html_page_has_not_applicable_plugin_checks(self):
        audit = analyze_plugins(page(b"plain response", content_type="text/plain"), await self.context())

        self.assertFalse(audit.observation.is_html)
        self.assertEqual(audit.observation.plugins, [])
        self.assertEqual(audit.module.findings[0].status, "not_applicable")

    async def test_caps_unique_plugin_slugs_and_marks_truncation(self):
        links = "".join(
            f'<script src="/wp-content/plugins/test-plugin-{index}/asset.js"></script>'
            for index in range(130)
        )
        audit = analyze_plugins(page(links.encode()), await self.context())

        self.assertEqual(audit.observation.observed_plugin_count, 128)
        self.assertTrue(audit.observation.plugins_truncated)


if __name__ == "__main__":
    unittest.main()
