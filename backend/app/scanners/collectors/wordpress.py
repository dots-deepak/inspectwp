"""Passive WordPress identification — what the homepage already told us.

PURPOSE
    Decide whether a site is WordPress, and what version it admits to, from a
    response the scanner has already fetched.

RESPONSIBILITIES
    Reading markup and headers. It issues no request, and it never guesses a
    version from anything but a value the site published.

ARCHITECTURE DECISIONS

    DETECTION IS PASSIVE AND MUST STAY THAT WAY. ADR-006 and `PASSIVE_SCANNING.md`
    permit inspecting publicly served content and nothing else. Every signal below
    comes from the homepage HTML or its headers — no version probe, no
    `/wp-admin/` request, no comparison against a fingerprint database that would
    need one.

    SEVERAL INDEPENDENT SIGNALS, COUNTED. A single marker is weak: `wp-content`
    appears in a URL on plenty of sites that merely link to a WordPress blog, and
    a `generator` meta tag can be left behind by a migration. Requiring two makes
    a false positive need two independent coincidences.

    THE VERSION IS ONLY EVER READ, NEVER INFERRED. `SCANNER_CATALOG.md` §11 and
    the product's own rule — "Confidence: High only when directly observed. Never
    infer" — mean a version comes from a `generator` tag or a `?ver=` query on a
    core asset, or it is unknown. Deducing "5.x because this file exists" is the
    kind of inference that produces a confident, wrong finding in a customer's
    report.

    A `?ver=` ON A CORE ASSET IS EVIDENCE; ON A PLUGIN ASSET IT IS NOT.
    WordPress appends its own version to core scripts under `/wp-includes/`, but a
    plugin appends the PLUGIN's version to its own files. Reading the latter as
    the WordPress version is a mistake that looks right — it produces a plausible
    number — and it is why the pattern below is anchored to `/wp-includes/`.

WHY THIS LIVES IN `collectors/` AND NOT IN THE RULE PACK
    Two callers need it and they sit on opposite sides of the layering. The rules
    consume it, which would suggest `rules/wordpress/` — but `modules/evidence.py`
    needs it FIRST, to decide whether to spend seven requests on WordPress paths at
    all, and a module importing a rule pack inverts the dependency that
    `rules/__init__.py` is careful to keep one-way.

    Collectors already flow the other way: `RuleContext` documents that "a rule
    imports the concrete types itself" for collector artifacts. So this sits with
    the collectors and both callers reach it downhill.

SECURITY CONSIDERATIONS
    Nothing here fetches. A rule that wanted to confirm a version by requesting
    `/wp-links-opml.php` would be probing, and this module deliberately offers no
    place to put that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Markers that appear in the markup of essentially every WordPress site.
#:
#: `wp-content` AND `wp-includes` ARE SEPARATE SIGNALS. A site can serve assets
#: from a CDN and rewrite one of the two, so requiring both would miss real
#: installations; counting them separately is what makes the threshold meaningful.
_MARKUP_MARKERS: tuple[tuple[str, str], ...] = (
    ("/wp-content/", "wp-content asset path"),
    ("/wp-includes/", "wp-includes asset path"),
    ("wp-json", "REST API link"),
    ("wp-emoji-release", "core emoji script"),
    ("wp-block-library", "core block styles"),
)

#: `<meta name="generator" content="WordPress 6.4.2">`
_GENERATOR = re.compile(
    r"""<meta[^>]+name=["']generator["'][^>]+content=["']\s*WordPress\s*([0-9][0-9.]*)?""",
    re.IGNORECASE,
)

#: `?ver=6.4.2` on a core asset. Anchored to `/wp-includes/` — see the module
#: docstring for why a plugin's `?ver=` must not be read as the core version.
_CORE_ASSET_VERSION = re.compile(
    r"""/wp-includes/[^"'\s>]+\?[^"'\s>]*\bver=([0-9]+\.[0-9]+(?:\.[0-9]+)?)""",
    re.IGNORECASE,
)

#: `<link rel="https://api.w.org/" href="…/wp-json/">` — the REST API link tag.
_REST_LINK = re.compile(r"""rel=["']https://api\.w\.org/["']""", re.IGNORECASE)

#: Headers WordPress or its common plugins add.
_HEADER_MARKERS: tuple[tuple[str, str], ...] = (
    ("x-pingback", "pingback endpoint advertised"),
    ("x-powered-by-wp-rocket", "WP Rocket header"),
    ("x-litespeed-cache", "LiteSpeed Cache header"),
)

#: Two independent signals. See the module docstring.
_CONFIDENCE_THRESHOLD = 2


@dataclass(frozen=True, slots=True)
class WordPressFingerprint:
    """What the homepage said about WordPress.

    `signals` carries the human-readable reasons, which become the evidence for
    WP-001 — a detection finding that cannot say WHY it detected anything is one a
    customer cannot dispute or confirm.
    """

    detected: bool
    signals: tuple[str, ...]
    version: str | None = None
    version_source: str | None = None

    @property
    def version_is_known(self) -> bool:
        return self.version is not None


def fingerprint(html: str, headers: dict[str, str] | None = None) -> WordPressFingerprint:
    """Identify WordPress from markup and headers already in hand.

    `headers` is a plain mapping so this stays usable from a test with no HTTP
    layer at all — the function is pure, which is what lets the rules that depend
    on it be tested without a network.
    """
    signals: list[str] = []
    lowered = html.lower()

    for marker, description in _MARKUP_MARKERS:
        if marker in lowered:
            signals.append(description)

    if _REST_LINK.search(html):
        signals.append("api.w.org REST link")

    for name, description in _HEADER_MARKERS:
        if headers and name in {key.lower() for key in headers}:
            signals.append(description)

    version: str | None = None
    source: str | None = None

    generator = _GENERATOR.search(html)
    if generator:
        signals.append("generator meta tag")
        # The tag can name WordPress without a version — a theme that stripped the
        # number but not the tag. That is still a detection signal and not a
        # version, and conflating them would publish `None` as a version string.
        if generator.group(1):
            version = generator.group(1).rstrip(".")
            source = "generator meta tag"

    if version is None:
        asset = _CORE_ASSET_VERSION.search(html)
        if asset:
            version = asset.group(1)
            source = "core asset query string"
            signals.append("versioned core asset")

    return WordPressFingerprint(
        detected=len(signals) >= _CONFIDENCE_THRESHOLD,
        signals=tuple(dict.fromkeys(signals)),
        version=version,
        version_source=source,
    )


# ── Inventory ─────────────────────────────────────────────────────────
#
# WHY THIS IS PASSIVE, AND WHY IT MATTERS THAT IT IS.
#
# WordPress serves its plugin and theme assets from predictable public paths:
#
#     /wp-content/plugins/<slug>/assets/app.js?ver=3.2.1
#     /wp-content/themes/<slug>/style.css?ver=1.4.0
#
# Every one of those URLs is written into the homepage by WordPress itself, for a
# browser to fetch. Reading them is reading the page — the same act as reading the
# generator tag, and nothing like requesting `/wp-content/plugins/akismet/` to see
# whether it exists.
#
# THAT DISTINCTION IS THE WHOLE PACK'S LICENCE TO OPERATE. `PASSIVE_SCANNING.md`
# and ADR-006 exclude enumeration; `rules/wordpress/__init__.py` states that this
# pack performs none. Extracting slugs from markup keeps that true: the inventory
# is exactly as complete as what the site chose to publish, and no more.
#
# THE CONSEQUENCE, STATED HONESTLY: a plugin with no front-end assets is invisible
# here. A security plugin, a backup plugin, an admin-only tool — none of them
# necessarily emit anything on the homepage. The inventory is therefore a floor,
# never a census, and anything built on it must say so rather than implying the
# list is complete.


#: `/wp-content/plugins/<slug>/…` optionally followed by `?ver=`.
#:
#: The slug stops at the next `/`, which is what keeps a nested asset path from
#: being read as part of the name.
_PLUGIN_ASSET = re.compile(
    r"""/wp-content/plugins/([A-Za-z0-9._-]+)/[^"'\s>]*?(?:\?[^"'\s>]*?\bver=([0-9][A-Za-z0-9.\-]*))?["'\s>]""",
    re.IGNORECASE,
)

#: The same for themes. `/wp-content/themes/<slug>/`.
_THEME_ASSET = re.compile(
    r"""/wp-content/themes/([A-Za-z0-9._-]+)/[^"'\s>]*?(?:\?[^"'\s>]*?\bver=([0-9][A-Za-z0-9.\-]*))?["'\s>]""",
    re.IGNORECASE,
)

#: A theme's own stylesheet. WordPress enqueues the ACTIVE theme's `style.css`,
#: so the slug in front of it is the active theme rather than merely a present one.
_THEME_STYLESHEET = re.compile(
    r"""/wp-content/themes/([A-Za-z0-9._-]+)/style\.css""",
    re.IGNORECASE,
)

#: `mu-plugins` are must-use plugins — installed by dropping a file in place and
#: not disableable from the admin. Worth separating: they cannot be turned off by
#: a site owner reading a finding, so advice about them differs.
_MU_PLUGIN_ASSET = re.compile(
    r"""/wp-content/mu-plugins/([A-Za-z0-9._-]+)""",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class DetectedComponent:
    """One plugin or theme observed in the markup.

    `version` IS THE ASSET'S `?ver=`, WHICH IS USUALLY BUT NOT ALWAYS THE
    COMPONENT'S VERSION. WordPress defaults the query string to the plugin's
    version, and a plugin is free to pass something else — a build hash, a
    timestamp, the WordPress version. So it is reported as observed and never
    described as authoritative.
    """

    slug: str
    version: str | None = None
    #: How many distinct asset URLs referenced it. A component contributing many
    #: assets is more certainly present than one seen once in a comment.
    references: int = 1


@dataclass(frozen=True, slots=True)
class WordPressInventory:
    """What the homepage disclosed about the installation.

    A FLOOR, NOT A CENSUS — see the module note above. Anything rendering this
    must say that plugins without front-end assets are absent from it, or a
    reader will take a short list as a small attack surface.
    """

    plugins: tuple[DetectedComponent, ...] = ()
    must_use_plugins: tuple[str, ...] = ()
    themes: tuple[DetectedComponent, ...] = ()
    active_theme: str | None = None
    parent_theme: str | None = None

    @property
    def is_child_theme(self) -> bool:
        """Whether the active theme appears to be a child of another.

        WordPress loads a child theme's `style.css` AND continues to serve the
        parent's assets, so two theme slugs with only one stylesheet is the
        signature. Reported as an observation rather than a certainty: a theme
        can enqueue another theme's asset without being its child.
        """
        return self.parent_theme is not None and self.parent_theme != self.active_theme


def _collect(pattern: re.Pattern[str], html: str) -> dict[str, DetectedComponent]:
    """Slugs and versions for one asset pattern, counted."""
    found: dict[str, DetectedComponent] = {}
    for match in pattern.finditer(html):
        slug = match.group(1)
        version = match.group(2)
        current = found.get(slug)
        if current is None:
            found[slug] = DetectedComponent(slug=slug, version=version)
            continue
        found[slug] = DetectedComponent(
            slug=slug,
            # FIRST VERSION SEEN WINS. A plugin's assets normally carry one
            # version; where they differ, later ones are usually a shared library
            # versioned separately, and overwriting would report that instead.
            version=current.version or version,
            references=current.references + 1,
        )
    return found


def inventory(html: str) -> WordPressInventory:
    """Everything the markup disclosed about plugins and themes.

    PURE, AND DELIBERATELY SO. It takes a string and returns a value, which is
    what lets every rule built on it be tested with no network and no database.
    """
    plugins = _collect(_PLUGIN_ASSET, html)
    themes = _collect(_THEME_ASSET, html)

    stylesheets = [m.group(1) for m in _THEME_STYLESHEET.finditer(html)]
    active = stylesheets[0] if stylesheets else None
    if active is None and themes:
        # No stylesheet in the markup — fall back to whichever theme contributed
        # the most assets. Weaker, and only used when the stronger signal is absent.
        active = max(themes.values(), key=lambda c: c.references).slug

    # A parent theme is any OTHER theme still serving assets. See `is_child_theme`.
    parent = next((slug for slug in themes if slug != active), None) if active else None

    return WordPressInventory(
        plugins=tuple(sorted(plugins.values(), key=lambda c: c.slug)),
        must_use_plugins=tuple(sorted({m.group(1) for m in _MU_PLUGIN_ASSET.finditer(html)})),
        themes=tuple(sorted(themes.values(), key=lambda c: c.slug)),
        active_theme=active,
        parent_theme=parent,
    )


__all__ = [
    "DetectedComponent",
    "WordPressFingerprint",
    "WordPressInventory",
    "fingerprint",
    "inventory",
]
