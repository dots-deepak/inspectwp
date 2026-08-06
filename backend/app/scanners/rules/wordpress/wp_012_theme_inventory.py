"""WP-012 — the active theme, and whether it is a child theme.

WHAT IT CHECKS
    Theme asset URLs on the homepage, which theme's `style.css` is enqueued, and
    whether a second theme is still serving assets alongside it.

WHY THE CHILD-THEME ANSWER IS THE POINT
    A site editing its parent theme directly loses every change the next time that
    theme updates. That is not a security finding in itself, and it produces one
    reliably: the usual reaction to losing customisations is to stop updating the
    theme, and an unmaintained theme is one of the most common ways a WordPress
    site is compromised.

    So the finding reports what it sees — active theme, parent if there is one —
    and the guidance explains why a customised site without a child theme has a
    problem waiting.

HOW A CHILD THEME IS RECOGNISED
    WordPress enqueues the ACTIVE theme's `style.css` and continues to serve the
    parent's assets, so two theme slugs with one stylesheet between them is the
    signature.

    IT IS AN OBSERVATION, NOT A CERTAINTY, and the confidence says so. A theme can
    enqueue another theme's asset without being its child, and a child theme that
    inherits every style without adding one of its own will not show a second
    stylesheet.

DETECTION
    Passive, and adds NO requests. Every URL read here was written into the
    homepage by WordPress for a browser to fetch. Nothing is guessed — the scanner
    never requests `/wp-content/themes/twentytwentyfour/` to see whether it exists.

SEVERITY
    Info. No CVSS.

FALSE POSITIVE PREVENTION
    * THE ACTIVE THEME COMES FROM THE STYLESHEET FIRST, and only falls back to
      whichever theme contributed the most assets when no stylesheet appears in the
      markup. The fallback is weaker and is used only when the stronger signal is
      absent.
    * A SITE WITH ONE THEME IS NOT REPORTED AS HAVING NO CHILD THEME. Most sites
      do not need one, and a finding that fired on every unmodified installation
      would be noise. The child-theme observation appears only when there is
      something to say about it.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.collectors.wordpress import inventory
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.wordpress.base import WordPressRule


@register_rule
class ThemeInventory(WordPressRule):
    rule_id = "WP-012"
    slug = "wordpress_theme_inventory"
    rule_name = "WordPress Theme Detected"
    version = "1.0.0"
    severity = Severity.INFO
    confidence = Confidence.MEDIUM
    confidence_strategy = "heuristic"
    knowledge_base_id = "KB-WP-012"
    owasp = ()
    cwe = ("CWE-200",)
    cvss = None
    evidence_type = "html_content"
    priority = 16

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        found = inventory(context.html)
        if not found.themes:
            return None

        evidence: list[Evidence] = []

        if found.active_theme:
            evidence.append(
                Evidence(
                    subject=found.active_theme,
                    observed=(
                        f"active theme, a child of {found.parent_theme}"
                        if found.is_child_theme
                        else "active theme"
                    ),
                    expected=None,
                    location=f"/wp-content/themes/{found.active_theme}/",
                    method="response_body",
                )
            )

        # The parent, when there is one — it is the theme that receives updates,
        # so it is the one whose version matters.
        if found.is_child_theme and found.parent_theme:
            parent = next((t for t in found.themes if t.slug == found.parent_theme), None)
            evidence.append(
                Evidence(
                    subject=found.parent_theme,
                    observed=(
                        f"parent theme, version {parent.version}"
                        if parent and parent.version
                        else "parent theme"
                    ),
                    expected=None,
                    location=f"/wp-content/themes/{found.parent_theme}/",
                    method="response_body",
                )
            )

        # Any other theme still serving assets. Usually a leftover, and worth
        # naming because an inactive theme still receives requests and still needs
        # updating — an unmaintained one is a route in whether or not it is active.
        for theme in found.themes:
            if theme.slug in (found.active_theme, found.parent_theme):
                continue
            evidence.append(
                Evidence(
                    subject=theme.slug,
                    observed=(
                        f"serving assets, version {theme.version}"
                        if theme.version
                        else "serving assets"
                    ),
                    expected=None,
                    location=f"/wp-content/themes/{theme.slug}/",
                    method="response_body",
                )
            )

        if not evidence:
            return None

        detail = "child_theme_in_use" if found.is_child_theme else "theme_inventory"
        return self.fail(evidence, detail_code=detail)
