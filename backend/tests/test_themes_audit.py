import unittest
from datetime import datetime, timezone

from app.audits.themes import analyze_themes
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


class ThemeAuditTests(unittest.IsolatedAsyncioTestCase):
    async def context(self):
        context = ScanContext(max_requests=6)
        await context.consume_request()
        return context

    async def test_deduplicates_stylesheet_candidates_and_reports_block_marker(self):
        html = b'''<html><head>
        <link rel="stylesheet" href="/wp-content/themes/child-theme/style.css?ver=1.2.0">
        <link rel="stylesheet" href="/wp-content/themes/child-theme/layout.css?ver=1.2.0">
        <script src="https://cdn.example/wp-content/themes/parent-theme/js/site.js?ver=2.4"></script>
        </head><body class="wp-site-blocks"><!-- wp:template-part {"slug":"header"} --></body></html>'''

        audit = analyze_themes(page(html), await self.context())
        themes = {theme.slug: theme for theme in audit.observation.themes}
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(audit.module.id, "themes")
        self.assertEqual(audit.observation.observed_theme_count, 2)
        self.assertEqual(audit.observation.stylesheet_theme_candidate_count, 1)
        self.assertEqual(themes["child-theme"].observed_resource_count, 2)
        self.assertEqual(themes["child-theme"].version_hints, ["1.2.0"])
        self.assertEqual(themes["child-theme"].version_hint_confidence, "low")
        self.assertEqual(themes["parent-theme"].stylesheet_reference_count, 0)
        self.assertEqual(audit.observation.parent_child_relationship_status, "unknown")
        self.assertTrue(audit.observation.block_theme_hint)
        self.assertIsNone(audit.observation.classic_theme_hint)
        self.assertEqual(findings["THM-02"].value["metadata_provider_requests"], 0)
        self.assertEqual(findings["THM-03"].status, "info")
        self.assertNotIn("style.css", audit.model_dump_json())

    async def test_no_theme_path_or_block_marker_remains_unknown(self):
        audit = analyze_themes(page(b"<html><body class='wp-some-custom-class'></body></html>"), await self.context())
        findings = {finding.check_id: finding for finding in audit.module.findings}

        self.assertEqual(audit.observation.themes, [])
        self.assertEqual(findings["THM-01"].status, "unknown")
        self.assertEqual(findings["THM-03"].status, "unknown")
        self.assertIsNone(audit.observation.classic_theme_hint)

    async def test_conflicting_asset_hints_are_low_confidence_and_metadata_is_not_run(self):
        html = b'''<link rel="stylesheet" href="/wp-content/themes/sample/style.css?ver=1.0">
        <link rel="stylesheet" href="/wp-content/themes/sample/extra.css?ver=2.0">'''

        audit = analyze_themes(page(html), await self.context())
        theme = audit.observation.themes[0]
        thm02 = next(finding for finding in audit.module.findings if finding.check_id == "THM-02")

        self.assertTrue(theme.version_hint_conflict)
        self.assertEqual(thm02.status, "warning")
        self.assertFalse(thm02.value["version_hints_are_confirmed"])
        self.assertEqual(audit.observation.directory_metadata_status, "not_run")

    async def test_non_html_response_is_not_applicable(self):
        audit = analyze_themes(page(b"plain response", content_type="text/plain"), await self.context())

        self.assertFalse(audit.observation.is_html)
        self.assertEqual(audit.observation.themes, [])
        self.assertEqual(audit.module.findings[0].status, "not_applicable")


if __name__ == "__main__":
    unittest.main()
