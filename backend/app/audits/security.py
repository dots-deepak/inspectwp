"""Passive, single-response security observations for the static audit mode."""

from __future__ import annotations

import email.utils
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.core.models import FindingResult, ModuleResult, ScanResult, TargetResult
from app.core.safe_fetch import SafeFetchResult


class SecurityObservation(BaseModel):
    tls: dict[str, Any] | None = None
    security_headers: list[str] = Field(default_factory=list)
    cookie_attributes: list[dict[str, object]] = Field(default_factory=list)
    mixed_content: dict[str, list[str] | int] = Field(default_factory=dict)


class SecurityAuditResponse(BaseModel):
    schema_version: str = "1.0"
    target: TargetResult
    scan: ScanResult
    module: ModuleResult
    observation: SecurityObservation


SECURITY_HEADERS = (
    "content-security-policy",
    "content-security-policy-report-only",
    "strict-transport-security",
    "x-frame-options",
    "x-content-type-options",
    "referrer-policy",
    "permissions-policy",
    "cross-origin-opener-policy",
    "cross-origin-embedder-policy",
    "cross-origin-resource-policy",
    "access-control-allow-origin",
    "access-control-allow-credentials",
    "access-control-allow-methods",
    "access-control-allow-headers",
    "access-control-expose-headers",
    "access-control-max-age",
)


class _MixedContentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.active: list[str] = []
        self.passive: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value or "" for key, value in attrs}
        candidate = ""
        group = ""
        if tag.lower() == "script":
            candidate, group = values.get("src", ""), "active"
        elif tag.lower() == "iframe":
            candidate, group = values.get("src", ""), "active"
        elif tag.lower() == "img":
            candidate, group = values.get("src", ""), "passive"
        elif tag.lower() == "link" and "stylesheet" in values.get("rel", "").lower().split():
            candidate, group = values.get("href", ""), "active"
        if group and candidate.strip().lower().startswith("http://"):
            try:
                parsed = urlsplit(candidate.strip())
                hostname = parsed.hostname
                if hostname:
                    authority = f"[{hostname}]" if ":" in hostname else hostname
                    if parsed.port:
                        authority += f":{parsed.port}"
                    origin = f"http://{authority}"
                    target = self.active if group == "active" else self.passive
                    if origin not in target and len(target) < 100:
                        target.append(origin)
            except ValueError:
                return


def _mixed_content(body: bytes, final_url: str) -> dict[str, list[str] | int]:
    if urlsplit(final_url).scheme != "https":
        return {"active_origins": [], "passive_origins": [], "reference_count": 0}
    parser = _MixedContentParser()
    try:
        parser.feed(body[:1_000_000].decode("utf-8", errors="replace"))
        parser.close()
    except Exception:
        return {"active_origins": [], "passive_origins": [], "reference_count": 0}
    return {
        "active_origins": parser.active,
        "passive_origins": parser.passive,
        "reference_count": len(parser.active) + len(parser.passive),
    }


def _finding(
    check_id: str,
    title: str,
    status: str,
    severity: str,
    value: dict[str, object],
    observed: str,
    recommendation: str | None = None,
    limitations: list[str] | None = None,
    confidence: str = "high",
) -> FindingResult:
    return FindingResult(
        check_id=check_id,
        title=title,
        status=status,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        confidence=confidence,  # type: ignore[arg-type]
        value=value,
        evidence=[{"source": "http_response", "observed": observed}],
        recommendation=recommendation,
        limitations=limitations or ["Only the submitted page response was inspected; referenced resources were not fetched."],
    )


def analyze_security_response(
    result: SafeFetchResult, started_at: datetime | None = None
) -> SecurityAuditResponse:
    started = started_at or datetime.now(timezone.utc)
    final_scheme = urlsplit(result.final_url).scheme
    headers = {name: result.headers[name] for name in SECURITY_HEADERS if name in result.headers}
    tls = result.tls_metadata if final_scheme == "https" else None
    cookies = [dict(attributes) for attributes in result.cookie_attributes[:16]]
    mixed = _mixed_content(result.body, result.final_url) if result.content_type and "html" in result.content_type.lower() else {
        "active_origins": [], "passive_origins": [], "reference_count": 0
    }
    findings: list[FindingResult] = []

    https = final_scheme == "https"
    https_status = "pass" if https else "unknown"
    findings.append(_finding(
        "SEC-01", "HTTPS availability", https_status,
        "info" if https else "none", {"verified_https_response": https, "final_scheme": final_scheme,
                                        "alternate_scheme_probed": False},
        f"The final response used {final_scheme.upper()} after {result.redirect_count} redirects.",
        None,
        limitations=[] if https else ["The submitted URL stayed on HTTP; HTTPS availability was not independently probed."],
    ))

    if not https:
        findings.append(_finding(
            "SEC-02", "TLS certificate and connection", "not_applicable", "none", {"available": False},
            "The final response used HTTP, so no TLS connection was observed.",
        ))
        findings.append(_finding(
            "SEC-03", "TLS configuration signals", "not_applicable", "none", {"available": False},
            "The final response used HTTP, so no TLS negotiation was observed.",
        ))
    elif tls:
        certificate_expiry = tls.get("not_after")
        expires_within_30_days: bool | None = None
        if isinstance(certificate_expiry, str):
            try:
                expiry_at = email.utils.parsedate_to_datetime(certificate_expiry)
                now = datetime.now(timezone.utc)
                expires_within_30_days = now < expiry_at <= now + timedelta(days=30)
            except (TypeError, ValueError, OverflowError):
                expires_within_30_days = None
        findings.append(_finding(
            "SEC-02", "TLS certificate and connection",
            "warning" if expires_within_30_days else "pass" if expires_within_30_days is False else "unknown",
            "medium" if expires_within_30_days else "info" if expires_within_30_days is False else "none",
            {**{key: tls.get(key) for key in ("verified", "hostname", "subject", "issuer", "not_before", "not_after")},
             "expires_within_30_days": expires_within_30_days},
            "A TLS connection completed with certificate and hostname verification enabled.",
            "Renew the TLS certificate before it expires." if expires_within_30_days else None,
            limitations=["The certificate chain was validated by the local TLS library; only the verified peer summary is shown."],
        ))
        protocol = tls.get("protocol")
        weak = isinstance(protocol, str) and protocol in {"TLSv1", "TLSv1.1", "SSLv3"}
        findings.append(_finding(
            "SEC-03", "TLS configuration signals", "warning" if weak else "info",
            "medium" if weak else "info", {"protocol": protocol, "cipher": tls.get("cipher"), "cipher_bits": tls.get("cipher_bits")},
            f"The verified connection negotiated {protocol or 'an unavailable TLS protocol'}.",
            "Review the TLS configuration and disable obsolete protocol versions." if weak else None,
            limitations=["This is one negotiated connection, not an exhaustive TLS configuration scan."],
        ))
    else:
        findings.append(_finding(
            "SEC-02", "TLS certificate and connection", "unknown", "none", {"available": False},
            "The transport did not expose verified certificate metadata.",
            limitations=["The connection remained certificate-verified; metadata was unavailable from the active transport."],
            confidence="unknown",
        ))
        findings.append(_finding(
            "SEC-03", "TLS configuration signals", "unknown", "none", {"available": False},
            "The transport did not expose negotiated TLS details.", confidence="unknown",
        ))

    enforced = headers.get("content-security-policy", [])
    report_only = headers.get("content-security-policy-report-only", [])
    csp_values = enforced[:4]
    directive_names: list[str] = []
    unsafe: list[str] = []
    frame_ancestors = False
    for policy in csp_values:
        for directive in policy.split(";")[:64]:
            pieces = directive.strip().lower().split()
            if not pieces:
                continue
            if pieces[0] not in directive_names and len(directive_names) < 64:
                directive_names.append(pieces[0])
            if pieces[0] == "frame-ancestors" and len(pieces) > 1:
                frame_ancestors = True
            for token in pieces[1:]:
                if token in {"'unsafe-inline'", "'unsafe-eval'"} and token not in unsafe:
                    unsafe.append(token)
    csp_present = bool(enforced)
    csp_warning = not csp_present or bool(unsafe)
    findings.append(_finding(
        "SEC-04", "Content Security Policy", "warning" if csp_warning else "info",
        "medium" if not csp_present else "low" if unsafe else "info",
        {"enforced": csp_present, "report_only": bool(report_only), "directive_names": directive_names,
         "unsafe_keywords": unsafe, "frame_ancestors": frame_ancestors},
        "An enforced CSP was observed." if csp_present else ("Only a report-only CSP was observed." if report_only else "No CSP header was observed."),
        "Review the CSP and remove unsafe script execution sources where practical." if unsafe else "Consider a tested Content Security Policy appropriate for the site." if not csp_present else None,
    ))

    hsts_values = headers.get("strict-transport-security", [])
    hsts_text = ";".join(hsts_values).lower()
    max_age_match = re.search(r"(?:^|;)\s*max-age\s*=\s*(\d{1,12})", hsts_text)
    hsts = {"present": bool(hsts_values), "max_age": int(max_age_match.group(1)) if max_age_match else None,
            "include_subdomains": bool(re.search(r"(?:^|;)\s*includesubdomains(?:;|$)", hsts_text)),
            "preload_token": bool(re.search(r"(?:^|;)\s*preload(?:;|$)", hsts_text))}
    hsts_usable = bool(max_age_match and int(max_age_match.group(1)) > 0)
    hsts_status = "not_applicable" if not https else ("info" if hsts_values and hsts_usable else "warning")
    findings.append(_finding(
        "SEC-05", "HTTP Strict Transport Security", hsts_status,
        "none" if hsts_status == "not_applicable" else ("info" if hsts_values and hsts_usable else "medium"), hsts,
        "HSTS is meaningful only on HTTPS." if not https else ("A positive max-age directive was observed." if hsts_usable else "HSTS was absent or had no positive max-age directive."),
        "Enable HSTS with an intentional positive max-age after confirming HTTPS coverage." if https and not hsts_usable else None,
    ))

    xfo = headers.get("x-frame-options", [])
    xcto = headers.get("x-content-type-options", [])
    valid_xfo = [value.strip().upper() for value in xfo if value.strip().upper() in {"DENY", "SAMEORIGIN"}]
    valid_xcto = [value.strip().lower() for value in xcto if value.strip().lower() == "nosniff"]
    frame_control = bool(valid_xfo or frame_ancestors)
    findings.append(_finding(
        "SEC-06", "Framing and MIME sniffing controls",
        "info" if frame_control and valid_xcto else "warning",
        "info" if frame_control and valid_xcto else "low",
        {"x_frame_options": valid_xfo, "csp_frame_ancestors_present": frame_ancestors,
         "x_content_type_options": valid_xcto},
        f"Valid frame control {'was' if frame_control else 'was not'} observed; valid nosniff {'was' if valid_xcto else 'was not'} observed.",
        "Review framing and MIME sniffing controls for the site's content types." if not (frame_control and valid_xcto) else None,
        limitations=["A missing X-Frame-Options header is not a weakness when an effective CSP frame-ancestors directive is present."],
    ))

    valid_referrer = {
        "no-referrer", "no-referrer-when-downgrade", "origin", "origin-when-cross-origin",
        "same-origin", "strict-origin", "strict-origin-when-cross-origin", "unsafe-url",
    }
    referrer = [v.strip().lower() for value in headers.get("referrer-policy", []) for v in value.split(",")]
    referrer_present = bool(referrer)
    referrer_valid = all(value in valid_referrer for value in referrer) if referrer_present else None
    recognized_referrer = [value for value in referrer if value in valid_referrer][:8]
    permissions = headers.get("permissions-policy", [])
    permission_names: list[str] = []
    permissions_present = bool(permissions)
    permissions_valid: bool | None = True if permissions_present else None
    for policy in permissions:
        pieces = [piece.strip() for piece in policy.split(",") if piece.strip()]
        if not pieces:
            permissions_valid = False
        for piece in pieces:
            match = re.fullmatch(r"([a-z][a-z0-9-]*)\s*=\s*\([^()]{0,256}\)", piece, re.I)
            if not match:
                permissions_valid = False
            elif match.group(1).lower() not in permission_names and len(permission_names) < 64:
                permission_names.append(match.group(1).lower())
    findings.append(_finding(
        "SEC-07", "Referrer and browser permissions policies",
        "info" if referrer_valid is True or permissions_valid is True else "warning",
        "info" if referrer_valid is True or permissions_valid is True else "low",
        {"referrer_policy_present": referrer_present,
         "referrer_policy_values": recognized_referrer,
         "referrer_syntax_valid": referrer_valid,
         "permissions_policy_present": permissions_present,
         "permissions_policy_directives": permission_names,
         "permissions_policy_syntax_valid": permissions_valid},
        (
            "Referrer-Policy was absent."
            if not referrer_present
            else "Referrer-Policy syntax was recognized."
            if referrer_valid
            else "Referrer-Policy syntax was not recognized."
        ) + " " + (
            "Permissions-Policy was absent."
            if not permissions_present
            else "Permissions-Policy syntax was recognized."
            if permissions_valid
            else "Permissions-Policy syntax was not recognized."
        ),
        None if referrer_valid is True and permissions_valid is True else "Review referrer and browser feature policies for the site's needs.",
    ))

    cross_names = ("cross-origin-opener-policy", "cross-origin-embedder-policy", "cross-origin-resource-policy")
    allowed_cross = {
        "cross-origin-opener-policy": {"unsafe-none", "same-origin-allow-popups", "same-origin"},
        "cross-origin-embedder-policy": {"unsafe-none", "require-corp", "credentialless"},
        "cross-origin-resource-policy": {"same-site", "same-origin", "cross-origin"},
    }
    cross = {
        name: [value.strip().lower() for value in headers[name] if value.strip().lower() in allowed_cross[name]]
        for name in cross_names if name in headers
    }
    findings.append(_finding(
        "SEC-08", "Cross-origin isolation policies", "info" if cross else "unknown", "info" if cross else "none",
        {name.removeprefix("cross-origin-"): [v[:128] for v in values] for name, values in cross.items()},
        f"{len(cross)} selected cross-origin policy header names were observed.",
        limitations=["These policies are context-dependent and are not required for every site."],
    ))

    findings.append(_finding(
        "SEC-10", "Static mixed-content references", "warning" if mixed["reference_count"] else "pass" if https else "not_applicable",
        "none" if not https else "medium" if mixed["active_origins"] else "low" if mixed["passive_origins"] else "info",
        dict(mixed),
        f"Found {len(mixed['active_origins'])} active and {len(mixed['passive_origins'])} passive HTTP resource origins in inspected HTML." if https else "Static mixed-content checks apply to HTTPS pages.",
        "Update active and passive HTTP resource references to HTTPS." if mixed["reference_count"] else None,
        limitations=["Static HTML references only; runtime-injected, loaded, or browser-blocked resources were not observed."],
    ))

    cookie_policy_issues = any(
        not cookie.get("secure") or not cookie.get("httponly") or not cookie.get("samesite")
        for cookie in cookies
    )
    findings.append(_finding(
        "SEC-11", "Cookie security attributes",
        "warning" if cookie_policy_issues else "info" if cookies else "unknown",
        "medium" if any(not cookie.get("secure") for cookie in cookies) else "low" if cookie_policy_issues else "info" if cookies else "none",
        {"cookie_count": len(cookies), "attributes": cookies},
        f"Observed security attributes for {len(cookies)} Set-Cookie response headers; values and names were discarded.",
        "Review Secure, HttpOnly and SameSite attributes for each cookie." if cookie_policy_issues else None,
        limitations=["Only response cookies from the inspected request are covered; browser-created and JavaScript cookies are not observed."],
    ))

    cors_names = tuple(name for name in headers if name.startswith("access-control-"))
    cors: dict[str, object] = {}
    for name in cors_names:
        label = name.removeprefix("access-control-")
        if name == "access-control-allow-origin":
            safe_origins: list[str] = []
            for value in headers[name][:8]:
                candidate = value.strip()
                if candidate == "*" or candidate.lower() == "null":
                    safe_origins.append(candidate)
                    continue
                try:
                    parsed_origin = urlsplit(candidate)
                    if parsed_origin.scheme in {"http", "https"} and parsed_origin.hostname:
                        host = parsed_origin.hostname
                        authority = f"[{host}]" if ":" in host else host
                        if parsed_origin.port:
                            authority += f":{parsed_origin.port}"
                        safe_origins.append(f"{parsed_origin.scheme}://{authority}")
                except ValueError:
                    continue
            cors[label] = safe_origins
        else:
            cors[label] = [v[:64] for v in headers[name][:8]]
    allowed_origins = cors.get("allow-origin", [])
    allow_credentials = any(value.strip().lower() == "true" for value in headers.get("access-control-allow-credentials", []))
    cors_inconsistencies = bool(
        ("*" in allowed_origins and allow_credentials)
        or len(headers.get("access-control-allow-origin", [])) > 1
    )
    findings.append(_finding(
        "SEC-16", "CORS response hints", "warning" if cors_inconsistencies else "info" if cors else "unknown",
        "low" if cors_inconsistencies else "info" if cors else "none",
        {"headers": cors, "credentials_allowed": allow_credentials, "inconsistency_observed": cors_inconsistencies},
        f"{len(cors_names)} selected CORS response header names were observed; inconsistent header combinations {'were' if cors_inconsistencies else 'were not'} observed.",
        "Review the CORS response headers for consistency." if cors_inconsistencies else None,
        limitations=["No cross-origin request was sent; these headers alone do not establish exploitability."],
    ))

    duration = max(0, int((datetime.now(timezone.utc) - started).total_seconds() * 1000))
    return SecurityAuditResponse(
        target=TargetResult(requested_url=result.requested_url, final_url=result.final_url),
        scan=ScanResult(started_at=started, duration_ms=duration, status="completed"),
        module=ModuleResult(id="security", status="completed", duration_ms=duration, findings=findings),
        observation=SecurityObservation(
            tls=tls,
            security_headers=list(headers),
            cookie_attributes=cookies,
            mixed_content=mixed,
        ),
    )
