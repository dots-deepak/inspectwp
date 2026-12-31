"""Passive WordPress theme path and block-theme observations."""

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
MAX_THEMES = 64
MAX_VERSION_HINTS = 8
MAX_ATTRIBUTES = 128
_THEME_PATH = re.compile(r"(?i)(?:^|/)wp-content/themes/([a-z0-9][a-z0-9._-]{0,99})(?:/|$)")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
_VERSION = re.compile(r"^\d{1,4}(?:\.\d{1,4}){0,3}(?:[-+][A-Za-z0-9.-]{1,24})?$")
_BLOCK_CLASS_MARKERS = frozenset({"wp-site-blocks", "wp-block-template-part", "wp-block-template"})


class ThemeObservation(BaseModel):
    slug: str
    confidence: str
    evidence: list[str] = Field(default_factory=list)
    observed_resource_count: int = Field(ge=1)
    stylesheet_reference_count: int = Field(ge=0)
    other_resource_reference_count: int = Field(ge=0)
    version_hints: list[str] = Field(default_factory=list)
    version_hint_source: str | None = None
    version_hint_confidence: str | None = None
    version_hint_conflict: bool = False


class ThemeAuditObservation(BaseModel):
    is_html: bool
    themes: list[ThemeObservation] = Field(default_factory=list)
    observed_theme_count: int = Field(ge=0)
    stylesheet_theme_candidate_count: int = Field(ge=0)
    parent_child_relationship_status: str = "unknown"
    directory_metadata_status: str = "not_run"
    metadata_provider_requests: int = 0
    block_theme_hint: bool | None = None
    classic_theme_hint: bool | None = None
    block_theme_evidence: list[str] = Field(default_factory=list)
    examined_resource_reference_count: int = Field(ge=0)
    references_truncated: bool = False
    themes_truncated: bool = False
    http_request_count: int = Field(ge=1)
    http_request_limit: int = Field(ge=1)
    limitations: list[str] = Field(default_factory=list)


class ThemeAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: ThemeAuditObservation


class _ThemePageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[tuple[str, str]] = []
        self.references_truncated = False
        self.block_markers: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attributes = {name.lower(): value or "" for name, value in attrs[:MAX_ATTRIBUTES]}
        classes = set(attributes.get("class", "").lower().split())
        self.block_markers.update(classes & _BLOCK_CLASS_MARKERS)
        if tag not in {"script", "link", "img", "source"}:
            return
        wanted = "href" if tag == "link" else "src"
        raw = attributes.get(wanted, "").strip()
        if not raw:
            return
        if len(self.references) < MAX_REFERENCES:
            self.references.append((raw[:2048], "stylesheet" if tag == "link" and "stylesheet" in classes_from_rel(attributes.get("rel", "")) else "other"))
        else:
            self.references_truncated = True

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_comment(self, data: str) -> None:
        if re.search(r"(?i)\bwp:template-part\b|\bwp:template\b", data[:512]):
            self.block_markers.add("block_template_comment")


def classes_from_rel(value: str) -> set[str]:
    return {part.lower() for part in value.split()}


@dataclass
class _ThemeSignals:
    occurrence_count: int = 0
    stylesheet_count: int = 0
    other_count: int = 0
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
        evidence=[{"source": "public_page_theme_path_or_markup", "observed": observed}],
        recommendation=recommendation,
        limitations=limitations or [],
    )


def _theme_evidence(parser: _ThemePageParser, base_url: str) -> tuple[dict[str, _ThemeSignals], bool]:
    observed: dict[str, _ThemeSignals] = {}
    themes_truncated = False
    for raw, resource_kind in parser.references:
        try:
            parsed = urlsplit(urljoin(base_url, raw))
        except ValueError:
            continue
        match = _THEME_PATH.search(parsed.path)
        if not match:
            continue
        slug = match.group(1).lower()
        if slug in {".", ".."} or not _SLUG.fullmatch(slug):
            continue
        if slug not in observed and len(observed) >= MAX_THEMES:
            themes_truncated = True
            continue
        signals = observed.setdefault(slug, _ThemeSignals())
        signals.occurrence_count += 1
        if resource_kind == "stylesheet":
            signals.stylesheet_count += 1
        else:
            signals.other_count += 1
        if len(parsed.query) <= 2048:
            for value in parse_qs(parsed.query, keep_blank_values=False).get("ver", [])[:2]:
                if len(value) <= 40 and _VERSION.fullmatch(value):
                    signals.versions[value] += 1
    return observed, themes_truncated


def _theme_items(observed: dict[str, _ThemeSignals]) -> list[ThemeObservation]:
    items: list[ThemeObservation] = []
    for slug, signals in sorted(observed.items()):
        versions = sorted(signals.versions)
        evidence = ["public_theme_asset_path"]
        if signals.stylesheet_count:
            evidence.append("stylesheet_link")
        items.append(ThemeObservation(
            slug=slug,
            confidence="medium",
            evidence=evidence,
            observed_resource_count=signals.occurrence_count,
            stylesheet_reference_count=signals.stylesheet_count,
            other_resource_reference_count=signals.other_count,
            version_hints=versions[:MAX_VERSION_HINTS],
            version_hint_source="asset_query_parameter" if versions else None,
            version_hint_confidence="low" if versions else None,
            version_hint_conflict=len(versions) > 1,
        ))
    return items


def analyze_themes(page: SafeFetchResult, context: ScanContext) -> ThemeAuditResponse:
    timer = time.perf_counter()
    is_html = bool(page.content_type and ("html" in page.content_type.lower() or "application/xhtml+xml" in page.content_type.lower()))
    parser = _ThemePageParser()
    if is_html:
        try:
            parser.feed(page.body[:MAX_PAGE_BYTES].decode("utf-8", errors="replace"))
            parser.close()
        except Exception:
            is_html = False
    observed, themes_truncated = _theme_evidence(parser, page.final_url) if is_html else ({}, False)
    themes = _theme_items(observed)
    stylesheet_candidates = sum(item.stylesheet_reference_count > 0 for item in themes)
    versioned_themes = sum(bool(item.version_hints) for item in themes)
    conflicting_themes = sum(item.version_hint_conflict for item in themes)
    block_hint = True if parser.block_markers and is_html else None
    thm01_status = "info" if themes else "unknown" if is_html else "not_applicable"
    thm02_status = "warning" if conflicting_themes else "info" if versioned_themes else "unknown" if is_html else "not_applicable"
    thm03_status = "info" if block_hint else "unknown" if is_html else "not_applicable"
    duration = page.elapsed_ms + max(0, int((time.perf_counter() - timer) * 1000))
    findings = [
        _finding(
            "THM-01", "Public theme path observations", thm01_status,
            {"themes": [item.model_dump() for item in themes], "observed_theme_count": len(themes),
             "stylesheet_theme_candidate_count": stylesheet_candidates, "parent_child_relationship_status": "unknown"},
            f"Observed {len(themes)} unique theme path slug(s), including {stylesheet_candidates} stylesheet-linked candidate(s)." if is_html else "Theme paths require an HTML response.",
            confidence="medium" if themes else "unknown",
            limitations=["A public theme asset path does not prove the theme is active. Parent/child relationships were not inspected."],
        ),
        _finding(
            "THM-02", "Theme version and directory metadata", thm02_status,
            {"themes_with_version_hints": versioned_themes, "conflicting_theme_hints": conflicting_themes,
             "version_hints_are_confirmed": False, "directory_metadata_status": "not_run", "metadata_provider_requests": 0},
            f"Observed version-shaped asset query hints for {versioned_themes} theme(s); {conflicting_themes} theme(s) have multiple hints." if is_html else "Theme version hints require an HTML response.",
            severity="low" if conflicting_themes else "info" if versioned_themes else "none",
            confidence="low" if versioned_themes else "unknown",
            limitations=["Asset query values can be cache-busters and do not confirm an installed theme version.", "Canonical names, authors, URLs, latest versions and price require an approved metadata provider."],
        ),
        _finding(
            "THM-03", "Block and classic theme indicators", thm03_status,
            {"block_theme_hint": block_hint, "classic_theme_hint": None, "observed_markers": sorted(parser.block_markers) if is_html else []},
            f"Observed {len(parser.block_markers)} direct block-template marker(s); no classic-theme claim is made." if is_html else "Theme-type indicators require an HTML response.",
            confidence="medium" if block_hint else "unknown",
            limitations=["Block markup can be emitted by plugins and does not by itself prove the active theme is a block theme.", "No block marker does not establish that a theme is classic."],
        ),
    ]
    return ThemeAuditResponse(
        target=TargetResult(requested_url=page.requested_url, final_url=page.final_url),
        scan=ScanResult(started_at=context.started_at, duration_ms=duration, status="completed"),
        module=ModuleResult(id="themes", status="completed", duration_ms=duration, findings=findings),
        observation=ThemeAuditObservation(
            is_html=is_html,
            themes=themes,
            observed_theme_count=len(themes),
            stylesheet_theme_candidate_count=stylesheet_candidates,
            directory_metadata_status="not_run",
            metadata_provider_requests=0,
            block_theme_hint=block_hint,
            classic_theme_hint=None,
            block_theme_evidence=sorted(parser.block_markers) if is_html else [],
            examined_resource_reference_count=len(parser.references),
            references_truncated=parser.references_truncated,
            themes_truncated=themes_truncated,
            http_request_count=context.requests_used,
            http_request_limit=context.max_requests,
            limitations=[
                "Only theme paths in the submitted page were checked; a theme asset path does not prove active status.",
                "Parent/child relationships and directory metadata were not checked.",
            ],
        ),
    )
