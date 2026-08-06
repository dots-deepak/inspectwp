"""Tests for the WordPress inventory — the collector, WP-011 and WP-012.

WHAT MATTERS HERE. An inventory has a failure mode a detection rule does not: it
can be quietly INCOMPLETE and still look authoritative. A reader who takes a
three-plugin list as the whole attack surface has been misled by a finding that
was technically accurate.

So the tests below check three things beyond "does it parse":

  * the extraction is passive — slugs come from markup, never from probing;
  * a version is reported as observed, not asserted as the plugin's release;
  * must-use plugins are separated, because advice to "deactivate the plugin"
    cannot be followed for one.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.models.enums import Confidence, Severity
from app.scanners.collectors.wordpress import inventory
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rules.wordpress.wp_011_plugin_inventory import PluginInventory
from app.scanners.rules.wordpress.wp_012_theme_inventory import ThemeInventory

pytestmark = pytest.mark.anyio

WP_MARKERS = (
    '<meta name="generator" content="WordPress 6.4.2">'
    '<link rel="stylesheet" href="/wp-includes/css/x.css?ver=6.4.2">'
)


def html(*fragments: str) -> str:
    return f"<html><head>{WP_MARKERS}{''.join(fragments)}</head><body></body></html>"


def context(markup: str) -> RuleContext:
    return RuleContext(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url="https://example.com/",
        normalized_domain="example.com",
        html=markup,
    )


PLUGIN_ASSETS = (
    '<script src="/wp-content/plugins/woocommerce/assets/js/frontend.js?ver=8.5.2"></script>'
    '<script src="/wp-content/plugins/woocommerce/assets/js/cart.js?ver=8.5.2"></script>'
    '<script src="/wp-content/plugins/contact-form-7/includes/js/index.js?ver=5.9"></script>'
)
THEME_ASSETS = (
    '<link rel="stylesheet" href="/wp-content/themes/astra-child/style.css?ver=1.0.2">'
    '<link rel="stylesheet" href="/wp-content/themes/astra/assets/css/main.css?ver=4.6.1">'
)


# ── The collector ─────────────────────────────────────────────────────


class TestInventoryExtraction:
    def test_it_finds_plugins_and_their_versions(self) -> None:
        found = inventory(html(PLUGIN_ASSETS))

        assert [p.slug for p in found.plugins] == ["contact-form-7", "woocommerce"]
        assert {p.slug: p.version for p in found.plugins} == {
            "contact-form-7": "5.9",
            "woocommerce": "8.5.2",
        }

    def test_repeated_assets_count_rather_than_duplicate(self) -> None:
        """A plugin contributing several assets is one plugin, seen several times.
        The count is worth keeping — one reference in a comment is weaker evidence
        than four script tags."""
        found = inventory(html(PLUGIN_ASSETS))
        woo = next(p for p in found.plugins if p.slug == "woocommerce")

        assert woo.references == 2

    def test_the_active_theme_comes_from_the_stylesheet(self) -> None:
        """WordPress enqueues the ACTIVE theme's `style.css`, so the slug in front
        of it is active rather than merely present."""
        found = inventory(html(THEME_ASSETS))

        assert found.active_theme == "astra-child"
        assert found.parent_theme == "astra"
        assert found.is_child_theme is True

    def test_a_single_theme_is_not_reported_as_a_child(self) -> None:
        """Most sites do not use one, and a finding that fired on every unmodified
        installation would be noise."""
        found = inventory(
            html('<link rel="stylesheet" href="/wp-content/themes/twentytwentyfour/style.css">')
        )

        assert found.active_theme == "twentytwentyfour"
        assert found.parent_theme is None
        assert found.is_child_theme is False

    def test_must_use_plugins_are_separated(self) -> None:
        """They cannot be deactivated from the admin, so advice about deactivating
        a plugin cannot be followed for one — mixing them in would give a reader an
        instruction they cannot carry out."""
        found = inventory(
            html('<script src="/wp-content/mu-plugins/wpengine-security/loader.js"></script>')
        )

        assert found.must_use_plugins == ("wpengine-security",)
        assert found.plugins == ()

    def test_a_missing_version_is_none_rather_than_invented(self) -> None:
        found = inventory(html('<script src="/wp-content/plugins/akismet/js/a.js"></script>'))

        assert found.plugins[0].slug == "akismet"
        assert found.plugins[0].version is None

    def test_a_nested_path_does_not_become_part_of_the_slug(self) -> None:
        found = inventory(
            html('<script src="/wp-content/plugins/jetpack/modules/photon/x.js?ver=13.1"></script>')
        )
        assert found.plugins[0].slug == "jetpack"

    def test_a_site_with_no_plugins_yields_an_empty_inventory(self) -> None:
        found = inventory(html())
        assert found.plugins == ()
        assert found.themes == ()


# ── WP-011 ────────────────────────────────────────────────────────────


class TestPluginInventoryRule:
    async def test_it_reports_one_entry_per_plugin(self) -> None:
        """The Findings Engine fingerprints on `location`, so a plugin removed
        later resolves on its own rather than the whole inventory reopening."""
        result = await PluginInventory().detect(context(html(PLUGIN_ASSETS)))

        assert result is not None
        assert result.severity == Severity.INFO
        assert sorted(e.location for e in result.evidence) == [
            "/wp-content/plugins/contact-form-7/",
            "/wp-content/plugins/woocommerce/",
        ]

    async def test_it_says_nothing_when_no_plugins_are_published(self) -> None:
        assert await PluginInventory().detect(context(html())) is None

    async def test_it_skips_a_non_wordpress_site(self) -> None:
        result = await PluginInventory().detect(context("<html><body>Django</body></html>"))
        assert result is not None and result.outcome.value == "skipped"

    async def test_a_must_use_plugin_is_labelled_as_undeactivatable(self) -> None:
        result = await PluginInventory().detect(
            context(html('<script src="/wp-content/mu-plugins/hardening/x.js"></script>'))
        )

        assert result is not None
        assert "cannot be deactivated" in (result.evidence[0].observed or "")

    async def test_a_missing_version_is_stated_rather_than_omitted(self) -> None:
        """ "Version not published" is information. A blank would read as a
        rendering fault."""
        result = await PluginInventory().detect(
            context(html('<script src="/wp-content/plugins/akismet/js/a.js"></script>'))
        )

        assert result is not None
        assert result.evidence[0].observed == "version not published"

    def test_it_declares_medium_confidence(self) -> None:
        """The slug is observed exactly; that the `?ver=` is the plugin's release is
        an inference, and the confidence has to say which is which."""
        assert PluginInventory.confidence == Confidence.MEDIUM
        assert PluginInventory.confidence_strategy == "heuristic"

    def test_it_carries_no_cvss(self) -> None:
        """A score on an informational finding is a contradiction a report would
        display without resolving."""
        assert PluginInventory.cvss is None
        assert PluginInventory.severity == Severity.INFO


# ── WP-012 ────────────────────────────────────────────────────────────


class TestThemeInventoryRule:
    async def test_it_reports_the_active_theme_and_its_parent(self) -> None:
        result = await ThemeInventory().detect(context(html(THEME_ASSETS)))

        assert result is not None
        assert result.detail_code == "child_theme_in_use"
        subjects = [e.subject for e in result.evidence]
        assert "astra-child" in subjects and "astra" in subjects

    async def test_a_single_theme_reports_without_a_child_claim(self) -> None:
        result = await ThemeInventory().detect(
            context(html('<link href="/wp-content/themes/twentytwentyfour/style.css">'))
        )

        assert result is not None
        assert result.detail_code == "theme_inventory"
        assert "child of" not in (result.evidence[0].observed or "")

    async def test_it_skips_a_non_wordpress_site(self) -> None:
        result = await ThemeInventory().detect(context("<html><body>Django</body></html>"))
        assert result is not None and result.outcome.value == "skipped"

    async def test_it_says_nothing_when_no_theme_is_published(self) -> None:
        assert await ThemeInventory().detect(context(html())) is None


# ── The guarantee that licenses the whole pack ────────────────────────


class TestStillPassive:
    def test_neither_rule_nor_the_collector_imports_an_http_client(self) -> None:
        """The inventory is read from markup already fetched. The moment it probes
        `/wp-content/plugins/<name>/` to confirm a guess, it is enumeration —
        which ADR-006 and `PASSIVE_SCANNING.md` exclude."""
        import ast
        import inspect

        from app.scanners.collectors import wordpress as collector
        from app.scanners.rules.wordpress import (
            wp_011_plugin_inventory,
            wp_012_theme_inventory,
        )

        for module in (collector, wp_011_plugin_inventory, wp_012_theme_inventory):
            tree = ast.parse(inspect.getsource(module))
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(a.name.split(".")[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])

            assert not imported & {"httpx", "requests", "aiohttp", "socket", "urllib"}, (
                module.__name__
            )

    def test_the_inventory_is_a_pure_function_of_the_markup(self) -> None:
        """Same input, same output, no I/O — which is what lets every rule built on
        it be tested without a network."""
        markup = html(PLUGIN_ASSETS + THEME_ASSETS)
        assert inventory(markup) == inventory(markup)
