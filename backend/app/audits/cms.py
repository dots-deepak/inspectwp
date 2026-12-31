"""Passive CMS and public WordPress observations from one bounded page."""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

from pydantic import BaseModel, Field

from app.core.context import ScanContext
from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.safe_fetch import FetchError, SafeFetchResult, SafeFetcher


MAX_RESOURCE_REFERENCES = 512
MAX_REPORTED_RESOURCE_PATHS = 24
MAX_VERSION_HINTS = 8
CORE_VERSION = re.compile(r"(?<![0-9])([0-9]+\.[0-9]+(?:\.[0-9]+){0,2})(?![0-9])")


class CMSCandidate(BaseModel):
    platform: str
    evidence: list[str] = Field(default_factory=list)
    confidence: str


class PublicEndpointObservation(BaseModel):
    endpoint: str
    status: str
    http_status: int | None = None
    content_type: str | None = None
    elapsed_ms: int | None = Field(default=None, ge=0)
    error: str | None = None


class CMSObservation(BaseModel):
    page_content_type: str | None = None
    candidates: list[CMSCandidate] = Field(default_factory=list)
    wordpress_detected: bool | None = None
    wordpress_version_hints: list[dict[str, str]] = Field(default_factory=list)
    resource_version_hints: list[dict[str, str]] = Field(default_factory=list)
    version_conflict: bool = False
    public_endpoints: list[PublicEndpointObservation] = Field(default_factory=list)
    multisite_hint: bool | None = None
    gutenberg_hint: bool | None = None
    block_theme_hint: bool | None = None
    wordpress_resource_paths: list[str] = Field(default_factory=list)
    http_request_count: int = Field(ge=1)
    http_request_limit: int = Field(ge=1)


class CMSAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: CMSObservation


class _PageSignals(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.generators: list[str] = []
        self.references: list[tuple[str, str]] = []
        self.block_class = False
        self.markers: set[str] = set()
        self._inside_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {name.lower(): value or "" for name, value in attrs}
        if tag.lower() == "meta" and attributes.get("name", "").lower() == "generator":
            if attributes.get("content"):
                self.generators.append(attributes["content"][:256])
        if tag.lower() == "script":
            self._inside_script = True
        if tag.lower() in {"script", "link", "img", "source"}:
            key = "href" if tag.lower() == "link" else "src"
            value = attributes.get(key)
            if value and len(self.references) < MAX_RESOURCE_REFERENCES:
                self.references.append((tag.lower(), value[:2048]))
        class_value = attributes.get("class", "").lower()
        if "wp-block-" in class_value:
            self.block_class = True
            self.markers.add("wp_block_class")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script":
            self._inside_script = False

    def handle_data(self, data: str) -> None:
        if not self._inside_script:
            return
        lowered = data.lower()
        if "drupalsettings" in lowered or "drupal.settings" in lowered:
            self.markers.add("drupal_script_marker")
        if "shopify.theme" in lowered:
            self.markers.add("shopify_script_marker")


def _confidence(evidence: list[str]) -> str:
    if any(item.endswith("generator") for item in evidence) and len(evidence) > 1:
        return "high"
    if any(item.endswith("generator") for item in evidence) or len(evidence) > 1:
        return "medium"
    return "low" if evidence else "unknown"


def _candidate_map(signals: _PageSignals, page_url: str) -> dict[str, list[str]]:
    evidence: dict[str, set[str]] = {}

    def add(platform: str, source: str) -> None:
        evidence.setdefault(platform, set()).add(source)

    for generator in signals.generators:
        lowered = generator.lower()
        for marker, platform in (
            ("wordpress", "WordPress"), ("drupal", "Drupal"),
            ("joomla", "Joomla"), ("shopify", "Shopify"),
            ("squarespace", "Squarespace"),
        ):
            if marker in lowered:
                add(platform, "generator")

    for _, reference in signals.references:
        absolute = urljoin(page_url, reference)
        parsed = urlsplit(absolute)
        host = (parsed.hostname or "").lower()
        path = parsed.path.lower()
        if "/wp-content/" in path or "/wp-includes/" in path:
            add("WordPress", "core_asset_path")
        if "/sites/default/" in path:
            add("Drupal", "platform_asset_path")
        if "/media/system/" in path:
            add("Joomla", "platform_asset_path")
        if host == "cdn.shopify.com" or host.endswith(".shopifycdn.com"):
            add("Shopify", "platform_asset_host")
        if host == "static1.squarespace.com" or host.endswith(".squarespace-cdn.com"):
            add("Squarespace", "platform_asset_host")
        if host.endswith(".wixstatic.com") or host == "static.wixstatic.com":
            add("Wix", "platform_asset_host")
    if "drupal_script_marker" in signals.markers:
        add("Drupal", "platform_script_marker")
    if "shopify_script_marker" in signals.markers:
        add("Shopify", "platform_script_marker")
    return {platform: sorted(sources) for platform, sources in evidence.items()}


def _wordpress_version_hints(signals: _PageSignals) -> list[dict[str, str]]:
    hints: list[dict[str, str]] = []
    for generator in signals.generators:
        if "wordpress" not in generator.lower():
            continue
        match = CORE_VERSION.search(generator)
        if match:
            hints.append({"version": match.group(1), "source": "generator_meta"})
    unique: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for hint in hints:
        key = (hint["version"], hint["source"])
        if key not in seen:
            seen.add(key)
            unique.append(hint)
    return unique[:MAX_VERSION_HINTS]


def _resource_version_hints(signals: _PageSignals) -> list[dict[str, str]]:
    hints: list[dict[str, str]] = []
    for _, reference in signals.references:
        parsed = urlsplit(reference)
        if "/wp-includes/" not in parsed.path.lower():
            continue
        for value in parse_qs(parsed.query).get("ver", [])[:1]:
            if CORE_VERSION.fullmatch(value):
                hints.append({"version": value, "source": "wp_includes_resource_query", "confidence": "low"})
    unique: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for hint in hints:
        key = (hint["version"], hint["source"])
        if key not in seen:
            seen.add(key)
            unique.append(hint)
    return unique[:MAX_VERSION_HINTS]


def _wordpress_paths(signals: _PageSignals, page_url: str) -> list[str]:
    paths: list[str] = []
    for _, reference in signals.references:
        parsed = urlsplit(urljoin(page_url, reference))
        path = parsed.path
        if re.search(r"/wp-(?:content|includes)/", path, re.IGNORECASE):
            clean = path[:512]
            if clean not in paths:
                paths.append(clean)
        if len(paths) >= MAX_REPORTED_RESOURCE_PATHS:
            break
    return paths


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
        evidence=[{"source": "public_page_or_endpoint", "observed": observed}],
        recommendation=recommendation,
        limitations=limitations or [],
    )


def _endpoint_status(endpoint: str, result: SafeFetchResult) -> PublicEndpointObservation:
    content_type = result.content_type
    if endpoint == "rest_api":
        status = "available" if 200 <= result.status_code < 300 and content_type and "json" in content_type.lower() else "not_found" if result.status_code == 404 else "blocked_or_ambiguous"
    elif endpoint == "feed":
        status = "available" if 200 <= result.status_code < 300 and content_type and any(kind in content_type.lower() for kind in ("xml", "rss", "atom")) else "not_found" if result.status_code == 404 else "blocked_or_ambiguous"
    else:
        status = "method_limited" if result.status_code == 405 else "responded" if result.status_code == 200 else "not_found" if result.status_code == 404 else "blocked_or_ambiguous"
    return PublicEndpointObservation(
        endpoint=endpoint,
        status=status,
        http_status=result.status_code,
        content_type=content_type[:128] if content_type else None,
        elapsed_ms=result.elapsed_ms,
    )


async def _safe_endpoint_check(
    fetcher: SafeFetcher, context: ScanContext, page_url: str, endpoint: str, path: str
) -> PublicEndpointObservation:
    try:
        result = await fetcher.fetch(urljoin(page_url, path), context)
    except FetchError as exc:
        status = "response_too_large" if exc.code == "response_too_large" else "fetch_failed"
        return PublicEndpointObservation(endpoint=endpoint, status=status, error=exc.code[:64])
    except Exception:
        return PublicEndpointObservation(endpoint=endpoint, status="fetch_failed", error="fetch_failed")
    return _endpoint_status(endpoint, result)


async def analyze_cms(
    page: SafeFetchResult,
    fetcher: SafeFetcher,
    context: ScanContext,
) -> CMSAuditResponse:
    started = context.started_at
    timer = time.perf_counter()
    signals = _PageSignals()
    is_html = bool(page.content_type and "html" in page.content_type.lower())
    if is_html:
        try:
            signals.feed(page.body.decode("utf-8", errors="replace"))
        except Exception:
            is_html = False

    candidate_evidence = _candidate_map(signals, page.final_url) if is_html else {}
    candidates = [
        CMSCandidate(platform=platform, evidence=sources, confidence=_confidence(sources))
        for platform, sources in sorted(candidate_evidence.items())
    ]
    wp_sources = candidate_evidence.get("WordPress", [])
    wp_generator = "generator" in wp_sources
    wordpress_detected: bool | None = (
        True if wp_generator or len(wp_sources) >= 2
        else False if any(candidate.platform != "WordPress" and candidate.confidence in {"medium", "high"} for candidate in candidates)
        else None
    )
    version_hints = _wordpress_version_hints(signals) if is_html else []
    resource_version_hints = _resource_version_hints(signals) if is_html else []
    versions = sorted({hint["version"] for hint in version_hints})
    version_conflict = len(versions) > 1
    resource_paths = _wordpress_paths(signals, page.final_url) if is_html else []
    markers = {reference.lower() for _, reference in signals.references}
    multisite_hint = True if any(
        marker in " ".join(markers) for marker in ("/wp-content/blogs.dir/", "/wp-includes/ms-files.php", "/wp-content/uploads/sites/")
    ) else None
    gutenberg_hint = True if signals.block_class or any(
        "/wp-includes/js/dist/block-library/" in reference
        or "/wp-includes/css/dist/block-library/" in reference
        for reference in markers
    ) else None
    block_theme_hint = True if any("/wp-content/themes/" in reference and "theme.json" in reference for reference in markers) or "wp-block-template" in " ".join(markers) else None

    public_endpoints: list[PublicEndpointObservation] = []
    if wordpress_detected is True:
        checks = (("rest_api", "/wp-json/"), ("xmlrpc", "/xmlrpc.php"), ("feed", "/feed/"))
        public_endpoints = list(await asyncio.gather(*(
            _safe_endpoint_check(fetcher, context, page.final_url, endpoint, path)
            for endpoint, path in checks
        )))

    module_status = "partial" if any(item.status in {"fetch_failed", "response_too_large"} for item in public_endpoints) else "completed"
    secondary_elapsed = max((item.elapsed_ms or 0 for item in public_endpoints), default=0)
    duration = max(page.elapsed_ms + secondary_elapsed, int((time.perf_counter() - timer) * 1000) + page.elapsed_ms)
    candidates_value: list[dict[str, object]] = [candidate.model_dump() for candidate in candidates]
    cms_status = "info" if candidates else "unknown"
    cms_confidence = candidates[0].confidence if len(candidates) == 1 else "low" if candidates else "unknown"
    wp_status = "info" if wordpress_detected is True else "not_applicable" if wordpress_detected is False else "unknown"
    findings = [
        _finding(
            "CMS-01", "Public CMS fingerprints", cms_status,
            {"candidates": candidates_value, "ambiguous": len(candidates) > 1},
            f"Observed {len(candidates)} supported CMS candidate(s) from public page markers.",
            confidence=cms_confidence,
            limitations=["Public signatures can be removed, spoofed or shared by custom sites; this is not a complete technology inventory."],
        ),
        _finding(
            "WP-01", "WordPress detection and core version hints", "warning" if version_conflict else wp_status,
            {"detected": wordpress_detected, "evidence": wp_sources, "version_hints": version_hints,
             "resource_version_hints": resource_version_hints,
             "version": versions[0] if len(versions) == 1 else None, "version_conflict": version_conflict},
            f"WordPress detection is {'positive' if wordpress_detected is True else 'negative from an identified alternative CMS' if wordpress_detected is False else 'unknown'}; found {len(version_hints)} public version hint(s).",
            severity="low" if version_conflict else "info",
            confidence="low" if version_conflict or wordpress_detected is None else "medium" if version_hints else _confidence(wp_sources),
            limitations=["Generator and asset versions are public hints and can be stale or spoofed; no installed-state claim is made."],
        ),
        _finding(
            "WP-03", "Public WordPress endpoints", "warning" if any(item.status in {"fetch_failed", "response_too_large"} for item in public_endpoints) else "info" if wordpress_detected is True and public_endpoints else "unknown" if wordpress_detected is None else "not_applicable",
            {"endpoints": [item.model_dump() for item in public_endpoints]},
            f"Checked {len(public_endpoints)} bounded public endpoint(s)." if wordpress_detected is True else "WordPress endpoint checks were not run because WordPress was not positively detected.",
            severity="low" if any(item.status in {"fetch_failed", "response_too_large"} for item in public_endpoints) else "info",
            recommendation="One or more endpoint checks could not finish within SafeFetch limits; treat those endpoint results as unknown." if any(item.status in {"fetch_failed", "response_too_large"} for item in public_endpoints) else None,
            limitations=["GET responses show public reachability only; they do not establish vulnerability or permit writes."],
        ),
        _finding(
            "WP-04", "WordPress multisite and block-editor hints", "info" if any(value is True for value in (multisite_hint, gutenberg_hint, block_theme_hint)) else "unknown" if wordpress_detected is not False else "not_applicable",
            {"multisite_hint": multisite_hint, "gutenberg_hint": gutenberg_hint, "block_theme_hint": block_theme_hint},
            "Reported only visible multisite, block-editor and block-theme markers.",
            confidence="medium" if any(value is True for value in (multisite_hint, gutenberg_hint, block_theme_hint)) else "unknown",
            limitations=["Absence of public markers does not establish that a feature is not installed or active."],
        ),
        _finding(
            "WP-05", "Public WordPress resource paths", "info" if resource_paths else "unknown" if wordpress_detected is None else "not_applicable" if wordpress_detected is False else "unknown",
            {"resource_paths": resource_paths, "truncated": len(resource_paths) >= MAX_REPORTED_RESOURCE_PATHS},
            f"Observed {len(resource_paths)} bounded WordPress core resource path(s).",
            confidence="high" if resource_paths else "unknown",
            limitations=["Paths are page-visible references only; they do not prove a complete or active component inventory."],
        ),
    ]
    if version_conflict:
        findings[1].recommendation = "Treat the exposed WordPress version as ambiguous and verify it through an authorized site-side source."
    errors = [
        f"One or more public WordPress endpoint checks failed or exceeded limits: {sum(item.status in {'fetch_failed', 'response_too_large'} for item in public_endpoints)}."
    ] if module_status == "partial" else []
    return CMSAuditResponse(
        target=TargetResult(requested_url=page.requested_url, final_url=page.final_url),
        scan=ScanResult(started_at=started, duration_ms=duration, status=module_status),
        module=ModuleResult(id="cms", status=module_status, duration_ms=duration, findings=findings, errors=errors),
        observation=CMSObservation(
            page_content_type=page.content_type,
            candidates=candidates,
            wordpress_detected=wordpress_detected,
            wordpress_version_hints=version_hints,
            version_conflict=version_conflict,
            public_endpoints=public_endpoints,
            resource_version_hints=resource_version_hints,
            multisite_hint=multisite_hint,
            gutenberg_hint=gutenberg_hint,
            block_theme_hint=block_theme_hint,
            wordpress_resource_paths=resource_paths,
            http_request_count=1 + len(public_endpoints),
            http_request_limit=4,
        ),
    )
