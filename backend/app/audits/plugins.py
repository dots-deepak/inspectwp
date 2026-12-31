"""Passive WordPress plugin path and asset-version observations."""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

from pydantic import BaseModel, Field

from app.core.context import ScanContext
from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.safe_fetch import SafeFetchResult


MAX_PAGE_BYTES = 1_000_000
MAX_REFERENCES = 512
MAX_PLUGINS = 128
MAX_VERSION_HINTS = 8
MAX_ATTRIBUTES = 128
_PLUGIN_PATH = re.compile(r"(?i)(?:^|/)wp-content/plugins/([a-z0-9][a-z0-9._-]{0,99})(?:/|$)")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
_VERSION = re.compile(r"^\d{1,4}(?:\.\d{1,4}){0,3}(?:[-+][A-Za-z0-9.-]{1,24})?$")

_CATEGORY_BY_SLUG = {
    "all-in-one-wp-security-and-firewall": "security",
    "ithemes-security": "security",
    "sucuri-scanner": "security",
    "wordfence": "security",
    "all-in-one-seo-pack": "seo",
    "seo-by-rank-math": "seo",
    "the-seo-framework": "seo",
    "wordpress-seo": "seo",
    "autoptimize": "cache_performance",
    "litespeed-cache": "cache_performance",
    "wp-rocket": "cache_performance",
    "wp-super-cache": "cache_performance",
    "w3-total-cache": "cache_performance",
    "beaver-builder-lite-version": "builder",
    "brizy": "builder",
    "divi-builder": "builder",
    "elementor": "builder",
    "oxygen": "builder",
    "siteorigin-panels": "builder",
    "easy-digital-downloads": "commerce",
    "give": "commerce",
    "woocommerce": "commerce",
    "contact-form-7": "forms",
    "formidable": "forms",
    "gravityforms": "forms",
    "ninja-forms": "forms",
    "wpforms-lite": "forms",
    "all-in-one-wp-migration": "backup",
    "duplicator": "backup",
    "updraftplus": "backup",
    "imagify": "media",
    "shortpixel-image-optimiser": "media",
    "smush": "media",
}


class PluginObservation(BaseModel):
    slug: str
    category: str
    confidence: str
    evidence: list[str] = Field(default_factory=list)
    observed_resource_count: int = Field(ge=1)
    version_hints: list[str] = Field(default_factory=list)
    version_hint_source: str | None = None
    version_hint_confidence: str | None = None
    version_hint_conflict: bool = False


class PluginAuditObservation(BaseModel):
    is_html: bool
    plugin_path_evidence: bool
    plugins: list[PluginObservation] = Field(default_factory=list)
    observed_plugin_count: int = Field(ge=0)
    category_counts: dict[str, int] = Field(default_factory=dict)
    plugin_resource_reference_count: int = Field(ge=0)
    examined_resource_reference_count: int = Field(ge=0)
    references_truncated: bool = False
    plugins_truncated: bool = False
    metadata_enrichment_status: str = "not_run"
    metadata_provider_requests: int = 0
    http_request_count: int = Field(ge=1)
    http_request_limit: int = Field(ge=1)
    limitations: list[str] = Field(default_factory=list)


class PluginAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: PluginAuditObservation


class _PluginPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []
        self.references_truncated = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag not in {"script", "link", "img", "source"}:
            return
        wanted = "href" if tag == "link" else "src"
        for key, value in attrs[:MAX_ATTRIBUTES]:
            if key.lower() == wanted and value:
                if len(self.references) < MAX_REFERENCES:
                    self.references.append(value[:2048])
                else:
                    self.references_truncated = True
                return

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


@dataclass
class _PluginSignals:
    occurrence_count: int = 0
    versions: Counter[str] = field(default_factory=Counter)


def _finding(
    check_id: str,
    title: str,
    status: str,
    value: dict[str, object],
    observed: str,
    *,
    severity: str = "info",
    confidence: str = "high",
    recommendation: str | None = None,
    limitations: list[str] | None = None,
) -> FindingResult:
    return FindingResult(
        check_id=check_id,
        title=title,
        status=status,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        confidence=confidence,  # type: ignore[arg-type]
        value=value,
        evidence=[{"source": "public_page_asset_path", "observed": observed}],
        recommendation=recommendation,
        limitations=limitations or [],
    )


def _plugin_evidence(parser: _PluginPageParser, base_url: str) -> tuple[dict[str, _PluginSignals], int, bool]:
    observed: dict[str, _PluginSignals] = {}
    reference_count = 0
    plugins_truncated = False
    for raw in parser.references:
        try:
            parsed = urlsplit(urljoin(base_url, raw))
        except ValueError:
            continue
        match = _PLUGIN_PATH.search(parsed.path)
        if not match:
            continue
        slug = match.group(1).lower()
        if slug in {".", ".."} or not _SLUG.fullmatch(slug):
            continue
        reference_count += 1
        if slug not in observed and len(observed) >= MAX_PLUGINS:
            plugins_truncated = True
            continue
        signals = observed.setdefault(slug, _PluginSignals())
        signals.occurrence_count += 1
        if len(parsed.query) <= 2048:
            for value in parse_qs(parsed.query, keep_blank_values=False).get("ver", [])[:2]:
                if len(value) <= 40 and _VERSION.fullmatch(value):
                    signals.versions[value] += 1
    return observed, reference_count, plugins_truncated


def _plugin_items(observed: dict[str, _PluginSignals]) -> list[PluginObservation]:
    items: list[PluginObservation] = []
    for slug, signals in sorted(observed.items()):
        versions = sorted(signals.versions)
        items.append(PluginObservation(
            slug=slug,
            category=_CATEGORY_BY_SLUG.get(slug, "unclassified"),
            confidence="medium",
            evidence=["public_plugin_asset_path"],
            observed_resource_count=signals.occurrence_count,
            version_hints=versions[:MAX_VERSION_HINTS],
            version_hint_source="asset_query_parameter" if versions else None,
            version_hint_confidence="low" if versions else None,
            version_hint_conflict=len(versions) > 1,
        ))
    return items


def analyze_plugins(page: SafeFetchResult, context: ScanContext) -> PluginAuditResponse:
    timer = time.perf_counter()
    is_html = bool(page.content_type and ("html" in page.content_type.lower() or "application/xhtml+xml" in page.content_type.lower()))
    parser = _PluginPageParser()
    if is_html:
        try:
            parser.feed(page.body[:MAX_PAGE_BYTES].decode("utf-8", errors="replace"))
            parser.close()
        except Exception:
            is_html = False
    observed, plugin_reference_count, plugins_truncated = _plugin_evidence(parser, page.final_url) if is_html else ({}, 0, False)
    plugins = _plugin_items(observed)
    categories = Counter(item.category for item in plugins)
    all_versions = sum(bool(item.version_hints) for item in plugins)
    conflicts = sum(item.version_hint_conflict for item in plugins)
    plugin_status = "info" if plugins else "unknown" if is_html else "not_applicable"
    version_status = "warning" if conflicts else "info" if all_versions else "unknown" if is_html else "not_applicable"
    duration = page.elapsed_ms + max(0, int((time.perf_counter() - timer) * 1000))
    findings = [
        _finding(
            "PLG-01", "Publicly observed plugin paths", plugin_status,
            {"plugins": [item.model_dump() for item in plugins], "observed_plugin_count": len(plugins),
             "plugin_resource_reference_count": plugin_reference_count},
            f"Observed {len(plugins)} unique WordPress plugin path slug(s) across {plugin_reference_count} resource reference(s)." if is_html else "Plugin paths require an HTML response.",
            confidence="medium" if plugins else "unknown",
            limitations=["Public asset paths are evidence of referenced plugin files, not proof that a plugin is currently active or a complete installed inventory."],
        ),
        _finding(
            "PLG-02", "Public asset version hints", version_status,
            {"plugins_with_version_hints": all_versions, "conflicting_plugin_hints": conflicts,
             "version_hints_are_confirmed": False},
            f"Observed version-shaped asset query hints for {all_versions} plugin(s); {conflicts} plugin(s) have conflicting hints." if is_html else "Version hints require an HTML response.",
            severity="low" if conflicts else "info" if all_versions else "none",
            confidence="low" if all_versions else "unknown",
            limitations=["Asset query parameters can be cache-busters and do not confirm the installed plugin version."],
        ),
        _finding(
            "PLG-03", "Plugin directory metadata", "not_run",
            {"status": "not_run", "provider_requests": 0},
            "No external plugin metadata provider was configured or queried.",
            severity="none", confidence="unknown",
            limitations=["Canonical names, authors, descriptions, latest versions and directory statistics are unavailable until a provider and its terms are approved."],
        ),
        _finding(
            "PLG-04", "Observed plugin totals and categories", "info" if plugins else "unknown" if is_html else "not_applicable",
            {"observed_plugin_count": len(plugins), "category_counts": dict(sorted(categories.items())),
             "unclassified_count": categories.get("unclassified", 0)},
            f"Classified {len(plugins)} observed slug(s); {categories.get('unclassified', 0)} remain unclassified." if is_html else "Plugin category counts require an HTML response.",
            confidence="medium" if plugins else "unknown",
            limitations=["Categories cover only recognized public slug names; no hidden or unreferenced plugin inventory is inferred."],
        ),
    ]
    return PluginAuditResponse(
        target=TargetResult(requested_url=page.requested_url, final_url=page.final_url),
        scan=ScanResult(started_at=context.started_at, duration_ms=duration, status="completed"),
        module=ModuleResult(id="plugins", status="completed", duration_ms=duration, findings=findings),
        observation=PluginAuditObservation(
            is_html=is_html,
            plugin_path_evidence=bool(plugins),
            plugins=plugins,
            observed_plugin_count=len(plugins),
            category_counts=dict(sorted(categories.items())),
            plugin_resource_reference_count=plugin_reference_count,
            examined_resource_reference_count=len(parser.references),
            references_truncated=parser.references_truncated,
            plugins_truncated=plugins_truncated,
            http_request_count=context.requests_used,
            http_request_limit=context.max_requests,
            limitations=[
                "Only public plugin asset paths in the submitted page were checked; this is not a complete plugin inventory.",
                "Directory metadata enrichment is not run because no provider is approved.",
            ],
        ),
    )
