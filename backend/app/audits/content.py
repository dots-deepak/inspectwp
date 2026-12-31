"""Bounded static HTML and content observations for one page."""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, Field

from app.core.context import ScanContext
from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.safe_fetch import FetchError, SafeFetchResult, SafeFetcher
from app.core.target import TargetError, normalize_target


MAX_HTML_BYTES = 1_000_000
MAX_REFERENCES = 512
MAX_TEXT_CHARS = 1_000_000
MAX_ATTRIBUTES = 128
_VOID_ELEMENTS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
})
_SKIP_TEXT = frozenset({"head", "script", "style", "template", "noscript", "svg"})


class ResourceCheck(BaseModel):
    status: str
    http_status: int | None = None
    content_type: str | None = None
    error: str | None = None


class ContentObservation(BaseModel):
    is_html: bool
    doctype_present: bool | None = None
    language: str | None = None
    charset: str | None = None
    viewport_present: bool | None = None
    title_present: bool | None = None
    response_bytes: int
    parse_status: str
    duplicate_id_count: int = Field(ge=0)
    unmatched_end_tag_count: int = Field(ge=0)
    unclosed_element_count: int = Field(ge=0)
    word_count_estimate: int | None = None
    heading_counts: dict[str, int] = Field(default_factory=dict)
    heading_order: list[str] = Field(default_factory=list)
    image_count: int = Field(ge=0)
    images_with_alt: int = Field(ge=0)
    images_missing_alt: int = Field(ge=0)
    images_empty_alt: int = Field(ge=0)
    images_decorative: int = Field(ge=0)
    images_with_dimensions: int = Field(ge=0)
    image_format_hints: dict[str, int] = Field(default_factory=dict)
    stylesheet_reference_count: int = Field(ge=0)
    script_reference_count: int = Field(ge=0)
    references_truncated: bool = False
    same_origin_resource_count: int = Field(ge=0)
    external_resource_count: int = Field(ge=0)
    mixed_content_active_count: int = Field(ge=0)
    mixed_content_passive_count: int = Field(ge=0)
    icon_link_count: int = Field(ge=0)
    favicon: ResourceCheck
    feed_links_discovered: int = Field(ge=0)
    feed: ResourceCheck
    feed_root_type: str | None = None
    webmaster_markers: list[str] = Field(default_factory=list)
    analytics_markers: list[str] = Field(default_factory=list)
    browser_runtime_checks: str = "not_run"
    http_request_count: int = Field(ge=1)
    http_request_limit: int = Field(ge=1)


class ContentAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: ContentObservation


class _ContentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.doctype_present = False
        self.language: str | None = None
        self.charset: str | None = None
        self.viewport_present = False
        self.title_present = False
        self.heading_counts = {f"h{level}": 0 for level in range(1, 7)}
        self.heading_order: list[str] = []
        self.image_count = 0
        self.images_with_alt = 0
        self.images_missing_alt = 0
        self.images_empty_alt = 0
        self.images_decorative = 0
        self.images_with_dimensions = 0
        self.image_format_hints: dict[str, int] = {}
        self.stylesheets: list[str] = []
        self.scripts: list[str] = []
        self.frames: list[str] = []
        self.image_sources: list[str] = []
        self.icons: list[str] = []
        self.feeds: list[str] = []
        self.ids: set[str] = set()
        self.duplicate_id_count = 0
        self.unmatched_end_tag_count = 0
        self.stack: list[str] = []
        self._skip_depth = 0
        self._text_parts: list[str] = []
        self._text_chars = 0
        self.resource_overflow = False

    def _append_bounded(self, target: list[str], value: str) -> None:
        if len(target) < MAX_REFERENCES:
            target.append(value)
        else:
            self.resource_overflow = True

    def handle_decl(self, decl: str) -> None:
        if decl.strip().lower().startswith("doctype html"):
            self.doctype_present = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if len(attrs) > MAX_ATTRIBUTES:
            attrs = attrs[:MAX_ATTRIBUTES]
        values: dict[str, str] = {}
        for key, value in attrs:
            name = key.lower()
            if name not in values:
                values[name] = value or ""
        if tag == "html" and self.language is None:
            candidate = values.get("lang", "").strip()[:64]
            if re.fullmatch(r"[A-Za-z0-9-]{1,64}", candidate):
                self.language = candidate
        if tag == "meta":
            charset = values.get("charset", "").strip()
            if charset and self.charset is None and re.fullmatch(r"[A-Za-z0-9._-]{1,40}", charset):
                self.charset = charset.lower()
            elif self.charset is None and values.get("http-equiv", "").lower() == "content-type":
                declared = re.search(r"(?i)charset\s*=\s*[\"']?([A-Za-z0-9._-]{1,40})", values.get("content", ""))
                if declared:
                    self.charset = declared.group(1).lower()
            elif values.get("name", "").lower() == "viewport":
                self.viewport_present = True
        if tag == "title":
            self.title_present = True
        if tag in self.heading_counts:
            self.heading_counts[tag] += 1
            if len(self.heading_order) < 256:
                self.heading_order.append(tag)
        if tag == "img":
            self.image_count += 1
            if values.get("src"):
                self._append_bounded(self.image_sources, values["src"][:2048])
            if "alt" not in values:
                self.images_missing_alt += 1
            elif values["alt"].strip():
                self.images_with_alt += 1
            else:
                self.images_empty_alt += 1
            role = values.get("role", "").lower().split()
            if ("alt" in values and not values["alt"].strip()) or any(x in role for x in ("presentation", "none")) or values.get("aria-hidden", "").lower() == "true":
                self.images_decorative += 1
            if _valid_dimension(values.get("width", "")) and _valid_dimension(values.get("height", "")):
                self.images_with_dimensions += 1
            path = urlsplit(values.get("src", "")).path.lower()
            extension = path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else "unknown"
            fmt = extension if extension in {"jpg", "jpeg", "png", "gif", "webp", "avif", "svg", "bmp"} else "other" if extension != "unknown" else "unknown"
            self.image_format_hints[fmt] = self.image_format_hints.get(fmt, 0) + 1
        if tag == "link":
            rel = {part.lower() for part in values.get("rel", "").split()}
            href = values.get("href", "").strip()[:2048]
            if href and "icon" in rel:
                self._append_bounded(self.icons, href)
            if href and "alternate" in rel and any(token in values.get("type", "").lower() for token in ("rss", "atom")):
                self._append_bounded(self.feeds, href)
            if href and "stylesheet" in rel:
                self._append_bounded(self.stylesheets, href)
        if tag == "script" and values.get("src", "").strip():
            self._append_bounded(self.scripts, values["src"].strip()[:2048])
        if tag == "iframe" and values.get("src", "").strip():
            self._append_bounded(self.frames, values["src"].strip()[:2048])
        element_id = values.get("id", "")
        if element_id:
            if element_id in self.ids:
                self.duplicate_id_count += 1
            else:
                self.ids.add(element_id)
        if tag not in _VOID_ELEMENTS:
            self.stack.append(tag)
        if tag in _SKIP_TEXT:
            self._skip_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TEXT and self._skip_depth:
            self._skip_depth -= 1
        if tag in self.stack:
            index = len(self.stack) - 1 - self.stack[::-1].index(tag)
            del self.stack[index:]
        elif tag not in _VOID_ELEMENTS:
            self.unmatched_end_tag_count += 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth or self._text_chars >= MAX_TEXT_CHARS:
            return
        clipped = data[: MAX_TEXT_CHARS - self._text_chars]
        self._text_parts.append(clipped)
        self._text_chars += len(clipped)

def _valid_dimension(value: str) -> bool:
    return bool(re.fullmatch(r"\d{1,5}", value.strip()) and 0 < int(value) <= 100_000)


def _same_origin(base: str, candidate: str) -> bool:
    left, right = urlsplit(base), urlsplit(candidate)
    left_scheme, right_scheme = left.scheme.lower(), right.scheme.lower()
    left_port = left.port or (443 if left_scheme == "https" else 80)
    right_port = right.port or (443 if right_scheme == "https" else 80)
    return left_scheme == right_scheme and (left.hostname or "").lower() == (right.hostname or "").lower() and left_port == right_port


def _safe_url(base: str, raw: str) -> str | None:
    try:
        return normalize_target(urljoin(base, raw)).redacted_url
    except TargetError:
        return None


def _resource_counts(base: str, values: list[str]) -> tuple[int, int, int]:
    same = external = mixed = 0
    for raw in values[:MAX_REFERENCES]:
        try:
            parsed = urlsplit(urljoin(base, raw))
        except ValueError:
            continue
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            continue
        if _same_origin(base, parsed.geturl()):
            same += 1
        else:
            external += 1
        if urlsplit(base).scheme.lower() == "https" and parsed.scheme.lower() == "http":
            mixed += 1
    return same, external, mixed


async def _fetch_one(fetcher: SafeFetcher, context: ScanContext, url: str, kind: str) -> tuple[ResourceCheck, SafeFetchResult | None]:
    try:
        result = await fetcher.fetch(url, context)
    except FetchError as exc:
        status = "response_too_large" if exc.code == "response_too_large" else "fetch_failed"
        return ResourceCheck(status=status, error=exc.code[:64]), None
    except Exception:
        return ResourceCheck(status="fetch_failed", error="fetch_failed"), None
    if not 200 <= result.status_code < 300:
        state = "not_found" if result.status_code == 404 else "unavailable"
    elif kind == "favicon" and not (result.content_type or "").lower().startswith("image/"):
        state = "unexpected_content_type"
    else:
        state = "available"
    return ResourceCheck(status=state, http_status=result.status_code,
                         content_type=result.content_type[:128] if result.content_type else None), result


def _feed_root(body: bytes) -> str | None:
    lowered = body[:1_000_000].lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        return None
    try:
        root = ET.fromstring(body[:1_000_000])
    except (ET.ParseError, ValueError, RecursionError):
        return None
    name = root.tag.rsplit("}", 1)[-1].lower() if isinstance(root.tag, str) else ""
    if name == "feed":
        return "atom"
    if name == "rss":
        return "rss"
    if name == "rdf":
        return "rdf"
    return None


def _markers(page_text: str) -> tuple[list[str], list[str]]:
    source = page_text[:MAX_HTML_BYTES].lower()
    webmaster: list[str] = []
    for marker, label in (("google-site-verification", "google_search_console"), ("msvalidate.01", "bing_webmaster"), ("yandex-verification", "yandex_webmaster"), ("p:domain_verify", "pinterest_domain_verification")):
        if marker in source and label not in webmaster:
            webmaster.append(label)
    analytics: list[str] = []
    signatures = (("googletagmanager.com", "google_tag_manager"), ("google-analytics.com", "google_analytics"), ("gtag(", "google_tagging"), ("matomo", "matomo"), ("plausible.io", "plausible"), ("hotjar", "hotjar"), ("clarity.ms", "microsoft_clarity"), ("connect.facebook.net", "meta_pixel"))
    for marker, label in signatures:
        if marker in source and label not in analytics:
            analytics.append(label)
    return webmaster, analytics


def _finding(check_id: str, title: str, status: str, value: dict[str, object], observed: str,
             limitations: list[str] | None = None, recommendation: str | None = None) -> FindingResult:
    severity = "low" if status == "warning" else "none" if status in {"unknown", "not_run", "not_applicable"} else "info"
    return FindingResult(check_id=check_id, title=title, status=status, severity=severity,
                         confidence="medium" if status == "warning" else "unknown" if status in {"unknown", "not_run", "not_applicable"} else "high",
                         value=value, evidence=[{"source": "static_http_html", "observed": observed}],
                         recommendation=recommendation, limitations=limitations or [])


async def analyze_content(page: SafeFetchResult, fetcher: SafeFetcher, context: ScanContext) -> ContentAuditResponse:
    timer = time.perf_counter()
    is_html = bool(page.content_type and ("html" in page.content_type.lower() or "application/xhtml+xml" in page.content_type.lower()))
    parser = _ContentParser()
    parse_status = "not_applicable"
    decoded = ""
    if is_html:
        try:
            decoded = page.body[:MAX_HTML_BYTES].decode("utf-8", errors="replace")
            parser.feed(decoded)
            parser.close()
            parse_status = "completed_truncated" if len(page.body) > MAX_HTML_BYTES else "completed"
        except Exception:
            parse_status = "failed"
            is_html = False
    charset_header = None
    if page.content_type:
        match = re.search(r"(?i)(?:^|;)\s*charset\s*=\s*[\"']?([A-Za-z0-9._-]{1,40})", page.content_type)
        charset_header = match.group(1).lower() if match else None
    charset = parser.charset or charset_header
    base_url = page.final_url
    same_css, ext_css, mixed_active_css = _resource_counts(base_url, parser.stylesheets) if is_html else (0, 0, 0)
    same_js, ext_js, mixed_active_js = _resource_counts(base_url, parser.scripts) if is_html else (0, 0, 0)
    _, _, mixed_active_frames = _resource_counts(base_url, parser.frames) if is_html else (0, 0, 0)
    mixed_passive = 0
    if is_html:
        _, _, mixed_passive = _resource_counts(base_url, parser.image_sources)

    favicon_candidates = [_safe_url(base_url, raw) for raw in parser.icons] if is_html else []
    favicon_candidates = [url for url in favicon_candidates if url and _same_origin(base_url, url)]
    favicon_url = favicon_candidates[0] if favicon_candidates else None
    if favicon_url:
        favicon, _ = await _fetch_one(fetcher, context, favicon_url, "favicon")
    elif is_html and not parser.icons:
        favicon_url = urljoin(base_url, "/favicon.ico")
        favicon, _ = await _fetch_one(fetcher, context, favicon_url, "favicon")
    else:
        favicon = ResourceCheck(status="not_checked", error="no_same_origin_icon")

    feed_candidates = [_safe_url(base_url, raw) for raw in parser.feeds] if is_html else []
    feed_candidates = [url for url in feed_candidates if url and _same_origin(base_url, url)]
    feed_url = feed_candidates[0] if feed_candidates else None
    feed_root = None
    if feed_url:
        feed, feed_result = await _fetch_one(fetcher, context, feed_url, "feed")
        if feed_result and feed_result.status_code == 200:
            feed_root = _feed_root(feed_result.body)
            if feed_root is None:
                feed.status = "invalid_feed"
    else:
        feed = ResourceCheck(status="not_checked", error="no_same_origin_feed")

    webmaster, analytics = _markers(decoded) if is_html else ([], [])
    words = len(re.findall(r"[^\W_]+(?:['’][^\W_]+)?", " ".join(parser._text_parts))) if is_html else None
    findings = [
        _finding("HTML-01", "Document metadata", "info" if is_html else "unknown",
                 {"doctype_present": parser.doctype_present, "language": parser.language, "charset": charset, "viewport_present": parser.viewport_present},
                 f"HTML document metadata parsed; doctype {'present' if parser.doctype_present else 'not observed'}." if is_html else "The response was not identified as HTML."),
        _finding("HTML-02", "Favicon and icon availability", "info" if favicon.status == "available" else "warning" if favicon.status in {"not_found", "fetch_failed", "response_too_large", "unexpected_content_type"} else "unknown",
                 {"icon_link_count": len(parser.icons), "selected_icon_checked": bool(favicon_url), "favicon": favicon.model_dump()},
                 f"Observed {len(parser.icons)} icon link(s); selected favicon status is {favicon.status}.", ["Only one same-origin icon was checked; external icons and additional candidates were not fetched."]),
        _finding("HTML-03", "Stylesheet and script references", "info" if is_html else "unknown",
                 {"stylesheet_count": len(parser.stylesheets), "script_count": len(parser.scripts), "same_origin_count": same_css + same_js, "external_count": ext_css + ext_js, "references_truncated": parser.resource_overflow},
                 f"Observed {len(parser.stylesheets)} stylesheet and {len(parser.scripts)} script reference(s) in the static HTML."),
        _finding("HTML-04", "Mixed content and runtime diagnostics", "warning" if mixed_active_css + mixed_active_js + mixed_active_frames + mixed_passive else "info" if is_html else "unknown",
                 {"mixed_active_count": mixed_active_css + mixed_active_js + mixed_active_frames, "mixed_passive_count": mixed_passive, "runtime_checks": "not_run"},
                 f"Static HTML contains {mixed_active_css + mixed_active_js + mixed_active_frames} active and {mixed_passive} passive HTTP reference(s) on HTTPS." if urlsplit(base_url).scheme == "https" else "Static mixed-content count applies only to HTTPS documents.", ["Browser console warnings and actual loaded/blocked resources were not observed."]),
        _finding("HTML-05", "HTML payload and parse signals", "warning" if parser.duplicate_id_count or parser.unmatched_end_tag_count or parser.stack else "info" if is_html else "unknown",
                 {"response_bytes": page.response_bytes, "bytes_parsed": min(len(page.body), MAX_HTML_BYTES), "parse_status": parse_status, "duplicate_id_count": parser.duplicate_id_count, "unmatched_end_tag_count": parser.unmatched_end_tag_count, "unclosed_element_count": len(parser.stack)},
                 f"Parsed {min(len(page.body), MAX_HTML_BYTES)} byte(s) from a {page.response_bytes}-byte response; structural checks are heuristics.",
                 ["Python's tolerant HTML parser is not a standards-conformance validator."],
                 "Review repeated HTML id attributes." if parser.duplicate_id_count else None),
        _finding("CONT-01", "Text and heading structure", "warning" if is_html and not parser.heading_counts["h1"] else "info" if is_html else "unknown",
                 {"word_count_estimate": words, "heading_counts": parser.heading_counts, "heading_order": parser.heading_order},
                 f"Estimated {words} text word(s) and found {sum(parser.heading_counts.values())} heading(s)." if is_html else "Text and heading extraction requires an HTML response.",
                 ["Word count is a static text-extraction heuristic; hidden styling and rendered JavaScript content are not evaluated."],
                 "Review whether this page should have a clear primary H1 heading." if is_html and not parser.heading_counts["h1"] else None),
        _finding("CONT-02", "Image dimensions and format hints", "info" if is_html else "unknown",
                 {"image_count": parser.image_count, "with_declared_dimensions": parser.images_with_dimensions, "format_hints": parser.image_format_hints, "asset_bytes_checked": False},
                 f"Observed {parser.image_count} image element(s); image assets were not fetched.", ["Image byte sizes, decoded formats and rendered dimensions were not measured."]),
        _finding("CONT-03", "Image alternative text", "warning" if parser.images_missing_alt else "info" if is_html else "unknown",
                 {"image_count": parser.image_count, "with_alt": parser.images_with_alt, "missing_alt": parser.images_missing_alt, "empty_alt": parser.images_empty_alt, "decorative_detected": parser.images_decorative},
                 f"Observed {parser.images_missing_alt} image(s) without alt and {parser.images_empty_alt} with empty alt." if is_html else "Image alt checks require an HTML response.",
                 ["Empty alt is treated as a decorative candidate; semantic quality is not assessed."],
                 "Add suitable alt text to informative images; keep empty alt on decorative images." if parser.images_missing_alt else None),
        _finding("SEO-08", "Heading and image alt signals", "warning" if is_html and (not parser.heading_counts["h1"] or parser.images_missing_alt) else "info" if is_html else "unknown",
                 {"heading_counts": parser.heading_counts, "images_missing_alt": parser.images_missing_alt, "images_empty_alt": parser.images_empty_alt},
                 f"Reuses the same static content parse: {sum(parser.heading_counts.values())} heading(s), {parser.images_missing_alt} missing alt attribute(s).",
                 recommendation="Review the primary heading and add suitable alt text to informative images." if is_html and (not parser.heading_counts["h1"] or parser.images_missing_alt) else None),
        _finding("SEO-09", "Webmaster, analytics, favicon and feed signals", "warning" if favicon.status in {"not_found", "unexpected_content_type", "invalid_feed"} or feed.status == "invalid_feed" else "info" if webmaster or analytics or favicon.status == "available" or feed.status == "available" else "unknown",
                 {"webmaster_markers": webmaster, "analytics_markers": analytics, "favicon": favicon.model_dump(), "feed": feed.model_dump(), "feed_root_type": feed_root},
                 f"Observed {len(webmaster)} webmaster and {len(analytics)} analytics marker category/categories; favicon {favicon.status}, feed {feed.status}.", ["Markers are evidence of public page references only and may not prove complete or active site integrations.", "Only one same-origin feed link was checked; no site-wide feed crawler was run."]),
    ]
    secondary_failed = any(check.status in {"fetch_failed", "response_too_large"} for check in (favicon, feed))
    duration = page.elapsed_ms + max(0, int((time.perf_counter() - timer) * 1000))
    status = "partial" if secondary_failed else "completed"
    return ContentAuditResponse(target=TargetResult(requested_url=page.requested_url, final_url=page.final_url),
                                scan=ScanResult(started_at=context.started_at, duration_ms=duration, status=status),
                                module=ModuleResult(id="content", status=status, duration_ms=duration, findings=findings,
                                                    errors=["A selected secondary resource could not be fetched within the SafeFetch limits."] if secondary_failed else []),
                                observation=ContentObservation(
                                    is_html=is_html, doctype_present=parser.doctype_present if is_html else None,
                                    language=parser.language if is_html else None, charset=charset if is_html else None,
                                    viewport_present=parser.viewport_present if is_html else None, title_present=parser.title_present if is_html else None,
                                    response_bytes=page.response_bytes, parse_status=parse_status,
                                    duplicate_id_count=parser.duplicate_id_count, unmatched_end_tag_count=parser.unmatched_end_tag_count,
                                    unclosed_element_count=len(parser.stack), word_count_estimate=words,
                                    heading_counts=parser.heading_counts, heading_order=parser.heading_order,
                                    image_count=parser.image_count, images_with_alt=parser.images_with_alt,
                                    images_missing_alt=parser.images_missing_alt, images_empty_alt=parser.images_empty_alt,
                                    images_decorative=parser.images_decorative, images_with_dimensions=parser.images_with_dimensions,
                                    image_format_hints=parser.image_format_hints,
                                    stylesheet_reference_count=len(parser.stylesheets), script_reference_count=len(parser.scripts),
                                    references_truncated=parser.resource_overflow,
                                    same_origin_resource_count=same_css + same_js, external_resource_count=ext_css + ext_js,
                                    mixed_content_active_count=mixed_active_css + mixed_active_js, mixed_content_passive_count=mixed_passive,
                                    icon_link_count=len(parser.icons), favicon=favicon, feed_links_discovered=len(parser.feeds),
                                    feed=feed, feed_root_type=feed_root, webmaster_markers=webmaster,
                                    analytics_markers=analytics, http_request_count=context.requests_used, http_request_limit=3,
                                ))
