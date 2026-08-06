"""WP-011 — the plugins the site publishes in its own markup.

WHAT IT CHECKS
    Asset URLs on the homepage for `/wp-content/plugins/<slug>/…`, and the
    `?ver=` each carries.

WHY IT IS INFORMATIONAL RATHER THAN A WEAKNESS
    Having plugins is what WordPress is. This is Info for the same reason WP-001
    is: it is a fact a reader needs before the findings around it mean anything,
    and a report that discusses plugin risk without ever saying which plugins are
    installed is asking the reader to take its word for it.

    It is also the single most useful piece of context this scanner produces. Most
    WordPress compromises arrive through a plugin rather than through core, so an
    inventory with versions is what turns "keep your plugins updated" into a list
    of things to check.

WHY THE VERSION IS REPORTED AS OBSERVED, NEVER AS FACT
    WordPress defaults an asset's `?ver=` to the plugin's version, and a plugin is
    free to pass anything — a build hash, a timestamp, the WordPress version. So
    the finding says what the query string carried and does not assert that it is
    the plugin's release.

    Deducing "vulnerable because version 5.1.2 has a known advisory" would need
    that number to be trustworthy, and it is not. That is a deliberate stop: this
    rule inventories, it does not adjudicate.

DETECTION
    Passive, and adds NO requests. Every URL read here was written into the
    homepage by WordPress for a browser to fetch.

    NOTHING IS GUESSED. `PASSIVE_SCANNING.md` and ADR-006 exclude enumeration, so
    the scanner never requests `/wp-content/plugins/akismet/` to see whether it is
    there. The inventory is exactly as complete as what the site chose to publish.

SEVERITY
    Info. No CVSS — a score on an informational finding is a contradiction a
    report will display without resolving.

FALSE POSITIVE PREVENTION
    * THE LIST IS A FLOOR, NOT A CENSUS, and the finding says so. A plugin with no
      front-end assets — a security plugin, a backup tool, anything admin-only —
      emits nothing on the homepage and is absent here. A reader who took a short
      list as a small attack surface would be drawing the opposite of the right
      conclusion.
    * ONLY THE HOMEPAGE IS READ. A plugin active on one template and not another
      will not appear, which is the same limitation stated differently.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.collectors.wordpress import inventory
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.wordpress.base import WordPressRule


@register_rule
class PluginInventory(WordPressRule):
    rule_id = "WP-011"
    slug = "wordpress_plugin_inventory"
    rule_name = "WordPress Plugins Detected"
    version = "1.0.0"
    severity = Severity.INFO
    #: MEDIUM, and declared. The slug is observed exactly; that the `?ver=` is the
    #: plugin's version is an inference, and `SCANNER_CATALOG.md` reserves High for
    #: what is observed unambiguously.
    confidence = Confidence.MEDIUM
    confidence_strategy = "heuristic"
    knowledge_base_id = "KB-WP-011"
    owasp = ()
    cwe = ("CWE-200",)
    cvss = None
    evidence_type = "html_content"
    priority = 15

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        found = inventory(context.html)
        if not found.plugins and not found.must_use_plugins:
            return None

        evidence = [
            Evidence(
                subject=plugin.slug,
                observed=(
                    f"version {plugin.version}" if plugin.version else "version not published"
                ),
                expected=None,
                # ONE ENTRY PER PLUGIN. The Findings Engine fingerprints on
                # `location`, so a plugin removed later resolves on its own rather
                # than the whole inventory reopening.
                location=f"/wp-content/plugins/{plugin.slug}/",
                raw=f"{plugin.references} asset reference(s) on the homepage",
                method="response_body",
            )
            for plugin in found.plugins
        ]

        evidence.extend(
            Evidence(
                subject=slug,
                # Must-use plugins cannot be disabled from the admin — a site owner
                # reading advice about "deactivate the plugin" cannot follow it here,
                # so they are labelled rather than mixed in.
                observed="must-use plugin, cannot be deactivated from the admin",
                expected=None,
                location=f"/wp-content/mu-plugins/{slug}",
                method="response_body",
            )
            for slug in found.must_use_plugins
        )

        return self.fail(evidence, detail_code="plugin_inventory")
