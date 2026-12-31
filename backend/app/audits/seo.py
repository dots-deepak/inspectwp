"""Bounded static SEO observations for one fetched page."""

from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, Field

from app.core.context import ScanContext
from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.safe_fetch import FetchError, SafeFetchResult, SafeFetcher
from app.core.target import TargetError, normalize_target


MAX_META_VALUE = 2048
MAX_META_ITEMS = 16
MAX_JSONLD_BYTES = 32768
MAX_JSONLD_TYPES = 32
MAX_ROBOTS_DIRECTIVES = 64
MAX_SITEMAP_BYTES = 512_000
_SAFE_ROBOTS_TOKENS = frozenset({
    "index", "noindex", "follow", "nofollow", "none", "noarchive",
    "nosnippet", "noimageindex", "notranslate", "max-image-preview:large",
})


class MetaValue(BaseModel):
    key: str
    values: list[str] = Field(default_factory=list)
    count: int = Field(ge=0)
    duplicate: bool = False


class SecondaryFetch(BaseModel):
    status: str
    http_status: int | None = None
    content_type: str | None = None
    error: str | None = None


class SEOObservation(BaseModel):
    title: MetaValue
    description: MetaValue
    canonical_urls: list[str] = Field(default_factory=list)
    canonical_status: str
    robots_meta: list[str] = Field(default_factory=list)
    x_robots_tag: list[str] = Field(default_factory=list)
    language: str | None = None
    hreflang: list[dict[str, str]] = Field(default_factory=list)
    open_graph: list[MetaValue] = Field(default_factory=list)
    twitter_cards: list[MetaValue] = Field(default_factory=list)
    jsonld_script_count: int = Field(ge=0)
    jsonld_parse_errors: int = Field(ge=0)
    jsonld_oversized_count: int = Field(ge=0)
    jsonld_types: list[str] = Field(default_factory=list)
    robots_txt: SecondaryFetch
    robots_directive_counts: dict[str, int] = Field(default_factory=dict)
    robots_disallow_paths: list[str] = Field(default_factory=list)
    sitemap_candidates: list[str] = Field(default_factory=list)
    sitemap_declaration_count: int = Field(ge=0)
    sitemap_candidates_truncated: bool = False
    sitemap: SecondaryFetch
    sitemap_kind: str | None = None
    sitemap_entry_count: int | None = Field(default=None, ge=0)
    sitemap_children_not_fetched: bool = True
    feed_links: list[str] = Field(default_factory=list)
    http_request_count: int = Field(ge=1)
    http_request_limit: int = Field(ge=1)


class SEOAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: SEOObservation


class _SEOPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.titles: list[str] = []
        self._in_title = False
        self._title_text: list[str] = []
        self.meta: dict[str, list[str]] = {}
        self.canonicals: list[str] = []
        self.hreflang: list[dict[str, str]] = []
        self.feed_links: list[str] = []
        self.sitemap_links: list[str] = []
        self.sitemap_link_count = 0
        self.language: str | None = None
        self.jsonld: list[str] = []
        self.jsonld_oversized_count = 0
        self._jsonld_active = False
        self._jsonld_current: list[str] = []
        self._jsonld_overflow = False
        self._resource_count = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {name.lower(): (value or "") for name, value in attrs}
        tag = tag.lower()
        if tag == "html" and not self.language:
            language = attributes.get("lang", "")[:64]
            self.language = language if re.fullmatch(r"[A-Za-z0-9-]{1,64}", language) else None
        if tag == "title":
            self._in_title = True
            self._title_text = []
        if tag == "meta":
            name = (attributes.get("name") or attributes.get("property") or "").lower()[:128]
            content = attributes.get("content", "")[:MAX_META_VALUE]
            if name and "content" in attributes and self._resource_count < MAX_META_ITEMS * 16:
                self.meta.setdefault(name, []).append(content)
                self._resource_count += 1
        if tag == "link":
            rel = {item.lower() for item in attributes.get("rel", "").split()}
            href = attributes.get("href", "")
            if not href:
                return
            if "canonical" in rel and len(self.canonicals) < MAX_META_ITEMS:
                self.canonicals.append(href[:MAX_META_VALUE])
            if "alternate" in rel and attributes.get("hreflang") and len(self.hreflang) < MAX_META_ITEMS:
                self.hreflang.append({"hreflang": attributes["hreflang"][:64], "href": href[:MAX_META_VALUE]})
            if "alternate" in rel and any(kind in attributes.get("type", "").lower() for kind in ("rss", "atom")) and len(self.feed_links) < MAX_META_ITEMS:
                self.feed_links.append(href[:MAX_META_VALUE])
            if "sitemap" in rel and len(self.sitemap_links) < MAX_META_ITEMS:
                self.sitemap_links.append(href[:MAX_META_VALUE])
            elif "sitemap" in rel:
                self.sitemap_link_count += 1
        if tag == "script" and "ld+json" in attributes.get("type", "").lower() and len(self.jsonld) < MAX_META_ITEMS:
            self._jsonld_active = True
            self._jsonld_current = []
            self._jsonld_overflow = False

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title" and self._in_title:
            value = " ".join("".join(self._title_text).split())[:MAX_META_VALUE]
            self.titles.append(value)
            self._in_title = False
        if tag.lower() == "script" and self._jsonld_active:
            if self._jsonld_overflow:
                self.jsonld_oversized_count += 1
            self.jsonld.append("" if self._jsonld_overflow else "".join(self._jsonld_current))
            self._jsonld_active = False

    def handle_data(self, data: str) -> None:
        if self._in_title and sum(map(len, self._title_text)) < MAX_META_VALUE:
            self._title_text.append(data[:MAX_META_VALUE])
        if self._jsonld_active:
            current_length = sum(map(len, self._jsonld_current))
            if current_length + len(data) > MAX_JSONLD_BYTES:
                self._jsonld_overflow = True
            elif not self._jsonld_overflow:
                self._jsonld_current.append(data)


def _clean_public_text(value: str, limit: int = MAX_META_VALUE) -> str:
    value = " ".join(value.split())
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[redacted-email]", value)
    value = re.sub(r"(?i)([?&](?:token|secret|password|api[-_]?key|access[-_]?token|authorization|session|signature|code)=)[^&#\s,;]+", r"\1[REDACTED]", value)
    value = re.sub(r"(?i)\b(token|secret|password|api[-_]?key|access[-_]?token|authorization)(\s*[=:]\s*)[^&\s,;]+", r"\1\2[REDACTED]", value)
    return value[:limit]


def _meta_value(key: str, values: list[str]) -> MetaValue:
    cleaned = [_clean_public_text(value) for value in values[:MAX_META_ITEMS]]
    return MetaValue(key=key, values=cleaned, count=len(values), duplicate=len(values) > 1)


def _safe_public_url(base_url: str, raw_url: str) -> str | None:
    try:
        target = normalize_target(urljoin(base_url, raw_url))
    except TargetError:
        return None
    return target.redacted_url


def _same_origin(base_url: str, absolute_url: str) -> bool:
    base = urlsplit(base_url)
    candidate = urlsplit(absolute_url)
    return (
        candidate.scheme.lower() == base.scheme.lower()
        and (candidate.hostname or "").lower() == (base.hostname or "").lower()
        and candidate.port == base.port
    )


def _robots_tokens(values: list[str]) -> list[str]:
    tokens: set[str] = set()
    for value in values:
        for item in value.lower().split(","):
            token = item.strip()
            if token in _SAFE_ROBOTS_TOKENS:
                tokens.add(token)
            elif token.startswith(("max-snippet:", "max-video-preview:", "max-image-preview:")):
                tokens.add(token[:64])
    return sorted(tokens)


def _parse_robots(body: bytes) -> tuple[dict[str, int], list[str], list[str]]:
    counts = {"user_agent": 0, "allow": 0, "disallow": 0, "crawl_delay": 0, "sitemap": 0}
    disallow_paths: list[str] = []
    sitemap_urls: list[str] = []
    for raw_line in body.decode("utf-8", errors="replace").splitlines()[:MAX_ROBOTS_DIRECTIVES]:
        directive, separator, value = raw_line.partition(":")
        if not separator:
            continue
        directive = directive.strip().lower()
        value = value.split("#", 1)[0].strip()
        count_key = "user_agent" if directive == "user-agent" else directive
        if count_key in counts and value:
            counts[count_key] += 1
        if directive == "disallow" and value and len(disallow_paths) < MAX_META_ITEMS:
            disallow_paths.append(_clean_public_text(value, 256))
        if directive == "sitemap" and value and len(sitemap_urls) < MAX_META_ITEMS:
            sitemap_urls.append(value[:MAX_META_VALUE])
    return counts, disallow_paths, sitemap_urls


def _jsonld_types(documents: list[str]) -> tuple[list[str], int]:
    types: list[str] = []
    errors = 0
    for document in documents:
        if not document:
            errors += 1
            continue
        try:
            parsed = json.loads(document)
        except (ValueError, RecursionError):
            errors += 1
            continue
        nodes = parsed if isinstance(parsed, list) else [parsed]
        queue = list(nodes[:64])
        visited = 0
        while queue and visited < 64:
            node = queue.pop(0)
            visited += 1
            if not isinstance(node, dict):
                continue
            node_type = node.get("@type")
            for value in node_type if isinstance(node_type, list) else [node_type]:
                if isinstance(value, str) and value not in types:
                    types.append(_clean_public_text(value, 128))
            graph = node.get("@graph")
            if isinstance(graph, list):
                queue.extend(graph[:64 - visited])
    return types[:MAX_JSONLD_TYPES], errors


def _sitemap_info(body: bytes) -> tuple[str | None, int | None, str | None]:
    if len(body) > MAX_SITEMAP_BYTES:
        return None, None, "response_too_large"
    lowered = body.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        return None, None, "unsafe_xml_declaration"
    try:
        root = ET.fromstring(body)
    except (ET.ParseError, ValueError, RecursionError):
        return None, None, "invalid_xml"
    local_name = root.tag.rsplit("}", 1)[-1].lower() if isinstance(root.tag, str) else ""
    if local_name == "urlset":
        return "urlset", len(list(root)), None
    if local_name == "sitemapindex":
        return "sitemapindex", len(list(root)), None
    return None, None, "unsupported_root"


def _finding(check_id: str, title: str, status: str, value: dict[str, object], observed: str,
             *, severity: str | None = None, recommendation: str | None = None,
             limitations: list[str] | None = None) -> FindingResult:
    return FindingResult(
        check_id=check_id,
        title=title,
        status=status,  # type: ignore[arg-type]
        severity=severity or ("none" if status in {"unknown", "not_applicable", "not_run"} else "info"),  # type: ignore[arg-type]
        confidence="unknown" if status in {"unknown", "not_applicable", "not_run"} else "medium" if status == "warning" else "high",
        value=value,
        evidence=[{"source": "public_page_or_robots", "observed": observed}],
        recommendation=recommendation,
        limitations=limitations or [],
    )


async def _fetch_secondary(fetcher: SafeFetcher, context: ScanContext, url: str) -> tuple[SecondaryFetch, SafeFetchResult | None]:
    try:
        result = await fetcher.fetch(url, context)
    except FetchError as exc:
        status = "response_too_large" if exc.code == "response_too_large" else "fetch_failed"
        return SecondaryFetch(status=status, error=exc.code[:64]), None
    except Exception:
        return SecondaryFetch(status="fetch_failed", error="fetch_failed"), None
    status = "available" if 200 <= result.status_code < 300 else "not_found" if result.status_code == 404 else "blocked_or_ambiguous"
    return SecondaryFetch(status=status, http_status=result.status_code,
                          content_type=result.content_type[:128] if result.content_type else None), result


async def analyze_seo(page: SafeFetchResult, fetcher: SafeFetcher, context: ScanContext) -> SEOAuditResponse:
    timer = time.perf_counter()
    parser = _SEOPageParser()
    is_html = bool(page.content_type and "html" in page.content_type.lower())
    if is_html:
        try:
            parser.feed(page.body.decode("utf-8", errors="replace"))
        except Exception:
            is_html = False
    base_url = page.final_url
    canonical_urls = list(dict.fromkeys(
        safe for raw in parser.canonicals if (safe := _safe_public_url(base_url, raw))
    )) if is_html else []
    canonical_status = "invalid" if parser.canonicals and not canonical_urls else "duplicate" if len(parser.canonicals) > 1 else "present" if canonical_urls else "missing"
    robots_meta = _robots_tokens(parser.meta.get("robots", []) + parser.meta.get("googlebot", []))
    x_robots_tag = _robots_tokens(list(page.headers.get("x-robots-tag", ())))
    og = [_meta_value(key, values) for key, values in parser.meta.items() if key.startswith("og:")]
    twitter = [_meta_value(key, values) for key, values in parser.meta.items() if key.startswith("twitter:")]
    jsonld_types, jsonld_errors = _jsonld_types(parser.jsonld)
    safe_hreflang = [
        {"hreflang": item["hreflang"].lower(), "href": safe}
        for item in parser.hreflang
        if re.fullmatch(r"[A-Za-z0-9-]{1,64}", item["hreflang"])
        and (safe := _safe_public_url(base_url, item["href"]))
    ] if is_html else []
    feed_links = list(dict.fromkeys(
        safe for raw in parser.feed_links if (safe := _safe_public_url(base_url, raw))
    )) if is_html else []

    robots_url = urljoin(base_url, "/robots.txt")
    robots_observation, robots_result = await _fetch_secondary(fetcher, context, robots_url)
    directive_counts: dict[str, int] = {}
    disallow_paths: list[str] = []
    robots_sitemaps: list[str] = []
    if robots_result and robots_result.status_code == 200:
        directive_counts, disallow_paths, robots_sitemaps = _parse_robots(robots_result.body)
    raw_sitemap_candidates = robots_sitemaps + parser.sitemap_links
    sitemap_declaration_count = directive_counts.get("sitemap", 0) + parser.sitemap_link_count + len(parser.sitemap_links)
    safe_sitemap_candidates: list[str] = []
    same_origin_candidates: list[str] = []
    for raw in raw_sitemap_candidates:
        safe = _safe_public_url(base_url, raw)
        if safe and safe not in safe_sitemap_candidates:
            safe_sitemap_candidates.append(safe)
            if _same_origin(base_url, safe):
                same_origin_candidates.append(safe)
        if len(safe_sitemap_candidates) >= MAX_META_ITEMS:
            break
    default_sitemap = urljoin(base_url, "/sitemap.xml")
    if not same_origin_candidates:
        safe_sitemap_candidates.append(default_sitemap)
        same_origin_candidates.append(default_sitemap)
    selected_sitemap = same_origin_candidates[0] if same_origin_candidates else None
    sitemap_candidates_truncated = sitemap_declaration_count > len(safe_sitemap_candidates)
    sitemap_observation = SecondaryFetch(status="not_checked", error="no_same_origin_candidate")
    sitemap_kind: str | None = None
    sitemap_entry_count: int | None = None
    if selected_sitemap:
        sitemap_observation, sitemap_result = await _fetch_secondary(fetcher, context, selected_sitemap)
        if sitemap_result and sitemap_result.status_code == 200:
            sitemap_kind, sitemap_entry_count, parse_error = _sitemap_info(sitemap_result.body)
            if parse_error:
                sitemap_observation.status = parse_error

    duration = page.elapsed_ms + max(0, int((time.perf_counter() - timer) * 1000))
    secondary_failures = sum(item.status in {"fetch_failed", "response_too_large"} for item in (robots_observation, sitemap_observation))
    module_status = "partial" if secondary_failures else "completed"
    title = _meta_value("title", parser.titles if is_html else [])
    descriptions = parser.meta.get("description", []) if is_html else []
    description = _meta_value("description", descriptions)
    index_blocked = "noindex" in robots_meta or "none" in robots_meta or "noindex" in x_robots_tag or "none" in x_robots_tag
    findings = [
        _finding("SEO-01", "Page title and meta description", "unknown" if not is_html else "warning" if title.duplicate or description.duplicate or title.count == 0 or description.count == 0 else "info",
                 {"title": title.model_dump(), "description": description.model_dump(),
                  "title_length": [len(value) for value in title.values], "description_length": [len(value) for value in description.values]},
                 f"Observed {title.count} title element(s) and {description.count} meta description(s) on this page.",
                 severity="none" if not is_html else "low" if title.duplicate or description.duplicate or title.count == 0 or description.count == 0 else "info",
                 recommendation=("Add one descriptive page title." if title.count == 0 else "Use a single page title." if title.duplicate else "")
                 + (" Add a concise meta description." if description.count == 0 else " Use a single meta description." if description.duplicate else "") or None),
        _finding("SEO-02", "Canonical and robots metadata", "warning" if canonical_status in {"invalid", "duplicate"} else "info" if canonical_urls or robots_meta or x_robots_tag else "unknown",
                 {"canonical_urls": canonical_urls, "canonical_status": canonical_status, "robots_meta": robots_meta, "x_robots_tag": x_robots_tag},
                 f"Canonical status is {canonical_status}; observed {len(robots_meta)} recognized meta-robots and {len(x_robots_tag)} X-Robots-Tag directives.",
                 severity="low" if canonical_status in {"invalid", "duplicate"} else "info" if canonical_urls or robots_meta or x_robots_tag else "none"),
        _finding("SEO-03", "robots.txt availability and directives", "warning" if robots_observation.status in {"fetch_failed", "response_too_large"} else "info" if robots_observation.status == "available" else "unknown" if robots_observation.status == "blocked_or_ambiguous" else "info",
                 {"robots_txt": robots_observation.model_dump(), "directive_counts": directive_counts, "disallow_paths": disallow_paths},
                 f"robots.txt status is {robots_observation.status}; parsed {sum(directive_counts.values())} bounded directive(s).",
                 severity="low" if robots_observation.status in {"fetch_failed", "response_too_large"} else "info" if robots_observation.status != "blocked_or_ambiguous" else "none"),
        _finding("SEO-04", "XML sitemap discovery and basic structure", "warning" if sitemap_observation.status in {"fetch_failed", "response_too_large", "invalid_xml", "unsafe_xml_declaration", "unsupported_root"} else "info" if sitemap_kind else "unknown" if sitemap_observation.status == "blocked_or_ambiguous" else "info",
                 {"candidates": safe_sitemap_candidates, "declaration_count": sitemap_declaration_count,
                  "candidates_truncated": sitemap_candidates_truncated,
                  "selected": selected_sitemap, "fetch": sitemap_observation.model_dump(), "kind": sitemap_kind, "entry_count": sitemap_entry_count, "children_fetched": False},
                 f"Sitemap check status is {sitemap_observation.status}; kind {sitemap_kind or 'unknown'}.",
                 severity="low" if sitemap_observation.status in {"fetch_failed", "response_too_large", "invalid_xml", "unsafe_xml_declaration", "unsupported_root"} else "info" if sitemap_kind or sitemap_observation.status == "not_found" else "none",
                 limitations=["Sitemap entries and child sitemap URLs are not fetched or returned."]),
        _finding("SEO-05", "Open Graph and Twitter/X metadata", "info" if og or twitter else "unknown",
                 {"open_graph": [item.model_dump() for item in og], "twitter_cards": [item.model_dump() for item in twitter]},
                 f"Observed {len(og)} Open Graph and {len(twitter)} Twitter/X metadata keys.",
                 limitations=["Only metadata on the submitted page is checked."]),
        _finding("SEO-06", "JSON-LD structured data", "warning" if jsonld_errors else "info" if parser.jsonld else "unknown",
                 {"script_count": len(parser.jsonld), "parse_error_count": jsonld_errors, "types": jsonld_types, "oversized_script_count": parser.jsonld_oversized_count},
                 f"Found {len(parser.jsonld)} bounded JSON-LD script(s), {len(jsonld_types)} type(s), and {jsonld_errors} parse error(s).",
                 severity="low" if jsonld_errors else "info" if parser.jsonld else "none",
                 limitations=["Presence and parsing do not establish search rich-result eligibility."]),
        _finding("SEO-07", "Indexability, language and hreflang hints", "warning" if index_blocked else "info" if parser.language or safe_hreflang or robots_meta or x_robots_tag else "unknown",
                 {"noindex_observed": index_blocked, "robots_meta": robots_meta, "x_robots_tag": x_robots_tag, "language": parser.language, "hreflang": safe_hreflang},
                 f"Noindex is {'present' if index_blocked else 'not observed'}; language is {'present' if parser.language else 'unknown'}; {len(safe_hreflang)} hreflang link(s) observed.",
                 severity="low" if index_blocked else "info" if parser.language or safe_hreflang or robots_meta or x_robots_tag else "none",
                 limitations=["This reports public page directives only and does not confirm actual search-engine indexing."]),
        _finding("SEO-10", "Feed discoverability", "info" if feed_links else "unknown",
                 {"feed_links": feed_links, "availability_checked": False},
                 f"Found {len(feed_links)} feed link(s) in page metadata; this module does not fetch them.",
                 limitations=["Link discoverability does not confirm feed availability or validity."]),
    ]
    errors = [f"{secondary_failures} secondary SEO fetch(es) failed or exceeded limits."] if secondary_failures else []
    return SEOAuditResponse(
        target=TargetResult(requested_url=page.requested_url, final_url=page.final_url),
        scan=ScanResult(started_at=context.started_at, duration_ms=duration, status=module_status),
        module=ModuleResult(id="seo", status=module_status, duration_ms=duration, findings=findings, errors=errors),
        observation=SEOObservation(
            title=title, description=description,
            canonical_urls=canonical_urls, canonical_status=canonical_status,
            robots_meta=robots_meta, x_robots_tag=x_robots_tag,
            language=parser.language, hreflang=safe_hreflang,
            open_graph=og, twitter_cards=twitter,
            jsonld_script_count=len(parser.jsonld), jsonld_parse_errors=jsonld_errors,
            jsonld_oversized_count=parser.jsonld_oversized_count, jsonld_types=jsonld_types,
            robots_txt=robots_observation, robots_directive_counts=directive_counts,
            robots_disallow_paths=disallow_paths, sitemap_candidates=safe_sitemap_candidates,
            sitemap_declaration_count=sitemap_declaration_count,
            sitemap_candidates_truncated=sitemap_candidates_truncated,
            sitemap=sitemap_observation, sitemap_kind=sitemap_kind,
            sitemap_entry_count=sitemap_entry_count,
            feed_links=feed_links,
            http_request_count=1 + 1 + (1 if selected_sitemap else 0), http_request_limit=3,
        ),
    )
