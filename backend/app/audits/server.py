"""Pure server and response-header observations for SRV checks."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.safe_fetch import SafeFetchResult


class TechnologyHint(BaseModel):
    kind: str
    source_header: str
    observed_value: str | None = None
    confidence: str = "low"


class ServerObservation(BaseModel):
    http_status: int
    protocol: str
    content_type: str | None
    https_upgrade: bool
    response_bytes: int = Field(ge=0)
    elapsed_ms: int = Field(ge=0)
    redirect_count: int = Field(ge=0)
    redirect_chain: list[str]
    response_headers: dict[str, list[str]]
    cache_headers: dict[str, list[str]]
    technology_hints: list[TechnologyHint]


class ServerAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: ServerObservation


_CACHE_HEADERS = ("cache-control", "etag", "last-modified", "age", "vary", "expires")
_PROXY_MARKERS = ("via", "x-cache", "x-cache-status", "x-served-by", "x-varnish", "cf-ray")
_PHP_VERSION = re.compile(r"(?i)(?:^|\b)php\s*/\s*([0-9]+(?:\.[0-9]+){1,3})(?:\b|$)")


def analyze_server_response(
    result: SafeFetchResult, started_at: datetime | None = None
) -> ServerAuditResponse:
    """Map a bounded fetch result to stable, evidence-led SRV findings."""
    response_headers = {name: list(values) for name, values in result.headers.items()}
    cache_headers = {
        name: response_headers[name]
        for name in _CACHE_HEADERS
        if name in response_headers
    }
    hints: list[TechnologyHint] = []
    for header_name, kind in (("server", "server_banner"), ("x-powered-by", "powered_by_hint")):
        for value in response_headers.get(header_name, []):
            hints.append(
                TechnologyHint(kind=kind, source_header=header_name, observed_value=value)
            )
    for header_name in _PROXY_MARKERS:
        if header_name in response_headers:
            hints.append(
                TechnologyHint(kind="proxy_or_cache_marker", source_header=header_name)
            )

    observation = ServerObservation(
        http_status=result.status_code,
        protocol=result.protocol,
        content_type=result.content_type,
        https_upgrade=(
            urlsplit(result.requested_url).scheme == "http"
            and urlsplit(result.final_url).scheme == "https"
            and urlsplit(result.requested_url).hostname == urlsplit(result.final_url).hostname
        ),
        response_bytes=result.response_bytes,
        elapsed_ms=result.elapsed_ms,
        redirect_count=result.redirect_count,
        redirect_chain=list(result.redirect_chain),
        response_headers=response_headers,
        cache_headers=cache_headers,
        technology_hints=hints,
    )
    php_version_hint = next(
        (
            match.group(1)
            for value in response_headers.get("x-powered-by", [])
            if (match := _PHP_VERSION.search(value))
        ),
        None,
    )
    content_encoding = response_headers.get("content-encoding", [])
    compression_state = (
        "not_advertised" if not content_encoding
        else "identity" if all(value.strip().lower() in {"", "identity"} for value in content_encoding)
        else "encoded"
    )
    findings = [
        FindingResult(
            check_id="SRV-01",
            title="HTTP response and redirects",
            status="info",
            severity="info",
            confidence="high",
            value={
                "status_code": result.status_code,
                "redirect_count": result.redirect_count,
                "redirect_chain": list(result.redirect_chain),
                "https_upgrade": observation.https_upgrade,
            },
            evidence=[
                {
                    "source": "http_response",
                    "observed": f"Final response status {result.status_code}; {result.redirect_count} same-origin redirects.",
                }
            ],
            limitations=["Only the submitted page and its same-origin redirect chain were fetched."],
        ),
        FindingResult(
            check_id="SRV-02",
            title="Selected response headers",
            status="info" if response_headers else "unknown",
            severity="info" if response_headers else "none",
            confidence="high" if response_headers else "unknown",
            value={"headers": response_headers},
            evidence=[
                {
                    "source": "response_headers",
                    "observed": f"{len(response_headers)} allowlisted response header names were retained.",
                }
            ],
            limitations=["Cookie, authorization, redirect-location, and unrelated headers are omitted."],
        ),
        FindingResult(
            check_id="SRV-03",
            title="Observed protocol, response size, and elapsed time",
            status="info",
            severity="info",
            confidence="high",
            value={
                "protocol": result.protocol,
                "response_bytes": result.response_bytes,
                "elapsed_ms": result.elapsed_ms,
                "content_encoding": response_headers.get("content-encoding", ["identity"]),
            },
            evidence=[
                {
                    "source": "http_response",
                    "observed": f"{result.protocol}; {result.response_bytes} body bytes; {result.elapsed_ms} ms elapsed.",
                }
            ],
            limitations=["Compressed responses are rejected; no decoded-size measurement is claimed."],
        ),
        FindingResult(
            check_id="SRV-04",
            title="Server and proxy technology hints",
            status="info" if hints else "unknown",
            severity="info" if hints else "none",
            confidence="low" if hints else "unknown",
            value={"hints": [hint.model_dump() for hint in hints]},
            evidence=[
                {
                    "source": "response_headers",
                    "observed": f"{len(hints)} banner or proxy/cache hints observed.",
                }
            ],
            limitations=["Header banners can be altered and do not establish origin-server identity."],
        ),
        FindingResult(
            check_id="HOST-02",
            title="HTTP server, PHP and protocol hints",
            status="info",
            severity="info",
            confidence="high",
            value={
                "server_banner": response_headers.get("server"),
                "server_banner_confidence": "low" if response_headers.get("server") else "unknown",
                "php_version_hint": php_version_hint,
                "php_hint_source": "x-powered-by" if php_version_hint else None,
                "php_hint_confidence": "low" if php_version_hint else "unknown",
                "protocol": result.protocol,
                "content_encoding": content_encoding,
                "compression_state": compression_state,
                "encoded_response_policy": "non_identity_content_encoding_rejected_by_safe_fetch",
            },
            evidence=[
                {
                    "source": "http_response",
                    "observed": f"Observed protocol {result.protocol}; PHP hint {'present' if php_version_hint else 'not exposed'}; content encoding {compression_state}.",
                }
            ],
            limitations=[
                "Server banners and X-Powered-By are unverified hints and do not establish origin software or installed PHP version.",
                "Non-identity encoded responses are rejected by SafeFetch, so compressed and decoded size are not measured.",
            ],
        ),
        FindingResult(
            check_id="SRV-06",
            title="Cache response hints",
            status="info" if cache_headers else "unknown",
            severity="info" if cache_headers else "none",
            confidence="high" if cache_headers else "unknown",
            value={"headers": cache_headers},
            evidence=[
                {
                    "source": "response_headers",
                    "observed": f"{len(cache_headers)} selected cache hint names observed.",
                }
            ],
            limitations=["Observed cache headers do not prove cache correctness."],
        ),
    ]
    started = started_at or result.fetched_at
    return ServerAuditResponse(
        target=TargetResult(requested_url=result.requested_url, final_url=result.final_url),
        scan=ScanResult(
            started_at=started,
            duration_ms=result.elapsed_ms,
            status="completed",
        ),
        module=ModuleResult(
            id="server",
            status="completed",
            duration_ms=result.elapsed_ms,
            findings=findings,
        ),
        observation=observation,
    )
