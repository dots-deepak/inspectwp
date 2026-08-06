"""Security check catalog seed data — Step 4 Part 6.

WHY THIS FILE EXISTS
    docs/02_SCANNER/SCANNER_CATALOG.md §7 is the authoritative rule catalog.
    This file transcribes it into a form the seeder can load, so the database
    catalog and the documentation cannot drift silently apart.

WHAT IT IS AND IS NOT
    It is RULE METADATA — id, name, category, severity, standards mappings.
    It is NOT detection logic. security_checks.md §16 draws that line:
    "Security Checks define WHAT should be executed. The Scanner Engine
    decides WHEN the rule executes." The detectors arrive in Step 10.

WHY MOST RULES ARE SEEDED AS `DRAFT`
    SCANNER_CATALOG.md §7 lists every rule with status "Planned", and
    security_checks.md §7 states plainly: "Only Production rules are executed
    during normal scans."

    Seeding these as PRODUCTION would mean the scanner attempts to execute
    rules whose detector does not exist yet. Worse, if a detector existed but
    was unvalidated, it would ship false positives directly into a customer's
    security report.

    A rule is promoted to PRODUCTION when its detector and its tests both exist.
    As of Step 13 that is the sixteen HTTP security header rules; every other row
    here remains DRAFT and is promoted by the step that implements it.

CVSS SCORES
    Published for IMPLEMENTED rules, omitted for the rest.

    security_checks.md §13 says every rule stores a default CVSS base score, but
    SCANNER_CATALOG.md does not publish them. A fabricated score would flow into
    findings and reports as though it were authoritative, so `None` is used where
    no score has been assigned — it honestly represents "not yet assigned", where
    a plausible guess would not.

    For the HDR rules the score is a real CVSS v3.1 base score, reasoned about in
    the rule module's SEVERITY section. The rule class is the source of truth;
    this file is the second transcription, and
    `tests/test_rules_headers.py::test_catalog_parity` asserts they agree.

WHY THIS FILE IS NOT DERIVED FROM THE REGISTRY
    It would remove the duplication, and it cannot be done: this table holds rows
    for 48 rules, of which 16 have detectors. Deriving it from the registry would
    silently shrink the catalog to whatever is implemented, and the catalog is
    what tells a customer which checks exist. The parity test binds the two
    representations instead.
"""

from __future__ import annotations

from typing import Any

from app.models.enums import Confidence, RuleCategory, RuleStatus, Severity

#: Scanner module names, from docs/02_SCANNER/SCANNER_MODULES.md §6-§17.
#: security_checks.md §8: "Every rule belongs to one scanner module."
MODULE_HEADERS = "security_header_scanner"
MODULE_SSL = "ssl_tls_scanner"
MODULE_COOKIES = "cookie_scanner"
MODULE_WORDPRESS = "wordpress_security_scanner"
MODULE_INFO = "information_disclosure_scanner"
MODULE_FILES = "backup_exposure_scanner"
MODULE_DNS = "dns_scanner"
MODULE_SERVER = "server_fingerprint_scanner"


def _slug(rule_id: str, name: str) -> str:
    """Derive a URL-safe slug. Unique because `rule_id` is unique."""
    normalized = name.lower().replace("/", " ").replace("-", " ")
    words = "-".join(part for part in normalized.split() if part)
    return f"{rule_id.lower()}-{words}"


def _check(
    rule_id: str,
    name: str,
    category: RuleCategory,
    severity: Severity,
    module: str,
    *,
    owasp: tuple[str, ...] = (),
    cwe: tuple[str, ...] = (),
    confidence: Confidence = Confidence.HIGH,
    description: str = "",
    cvss: float | None = None,
    status: RuleStatus = RuleStatus.DRAFT,
) -> dict[str, Any]:
    """Build one catalog row.

    A helper rather than 48 literal dicts: it guarantees every row carries the
    same keys, so a rule cannot be seeded with a field silently missing.

    `status` defaults to DRAFT and is passed explicitly only for rules whose
    detector exists — see the module docstring. Defaulting the other way would
    mean a newly transcribed catalog row starts executing before anyone wrote the
    code to execute it.
    """
    return {
        "rule_id": rule_id,
        "name": name,
        "slug": _slug(rule_id, name),
        "version": "1.0.0",
        "description": description or name,
        "category": category,
        "severity": severity,
        "default_confidence": confidence,
        "owasp_categories": list(owasp),
        "cwe_ids": list(cwe),
        "cvss_base_score": cvss,  # see module docstring
        "scanner_module": module,
        "status": status,
        "is_enabled": True,
        "documentation_url": None,
        "internal_notes": None,
    }


def _implemented(
    rule_id: str,
    name: str,
    category: RuleCategory,
    severity: Severity,
    module: str,
    **kwargs: Any,
) -> dict[str, Any]:
    """A catalog row for a rule whose detector and tests exist.

    Distinct helper rather than a keyword on `_check`, so the promoted rules are
    visually obvious in the table below. Reading which rules actually run should
    not require checking a keyword on fifty near-identical lines.
    """
    return _check(rule_id, name, category, severity, module, status=RuleStatus.PRODUCTION, **kwargs)


#: OWASP Top 10 2021 categories referenced below.
_A02 = "A02:2021"  # Cryptographic Failures
_A05 = "A05:2021"  # Security Misconfiguration
_A01 = "A01:2021"  # Broken Access Control
_A06 = "A06:2021"  # Vulnerable and Outdated Components
_A07 = "A07:2021"  # Identification and Authentication Failures
_A08 = "A08:2021"  # Software and Data Integrity Failures


SECURITY_CHECKS: list[dict[str, Any]] = [
    # ── HTTP Security Headers — SCANNER_CATALOG.md §7 ─────────────────
    #
    # IMPLEMENTED IN STEP 13, so these are PRODUCTION. HDR-001 to HDR-008 keep
    # the names and severities §7 documents. HDR-009 to HDR-016 are new rules
    # numbered above the documented range, so no existing id changes meaning —
    # recorded in ROADMAP.md as a catalog amendment.
    _implemented(
        "HDR-001",
        "Missing HSTS Header",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.HIGH,
        MODULE_HEADERS,
        owasp=(_A05, _A02),
        cwe=("CWE-319",),
        cvss=6.5,
    ),
    _implemented(
        "HDR-002",
        "Missing CSP Header",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.HIGH,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-1021", "CWE-79"),
        cvss=6.1,
    ),
    _implemented(
        "HDR-003",
        "Missing X-Frame-Options",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.MEDIUM,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-1021",),
        cvss=4.3,
    ),
    _implemented(
        "HDR-004",
        "Missing X-Content-Type-Options",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.MEDIUM,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-16", "CWE-430"),
        cvss=4.3,
    ),
    _implemented(
        "HDR-005",
        "Missing Referrer-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.1,
    ),
    _implemented(
        "HDR-006",
        "Missing Permissions-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-16",),
        cvss=3.1,
    ),
    _implemented(
        "HDR-007",
        "Weak CSP Configuration",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.MEDIUM,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-1021", "CWE-79"),
        confidence=Confidence.MEDIUM,
        cvss=5.4,
    ),
    _implemented(
        "HDR-008",
        "Insecure CORS Configuration",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.HIGH,
        MODULE_HEADERS,
        owasp=(_A05, _A01),
        cwe=("CWE-942", "CWE-346"),
        cvss=7.5,
    ),
    # ── HTTP Security Headers — Step 13 catalog amendment ─────────────
    _implemented(
        "HDR-009",
        "Weak HSTS Configuration",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05, _A02),
        cwe=("CWE-319",),
        cvss=3.1,
    ),
    _implemented(
        "HDR-010",
        "Weak X-Frame-Options",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.MEDIUM,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-1021",),
        cvss=4.3,
    ),
    _implemented(
        "HDR-011",
        "Weak Referrer-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.1,
    ),
    _implemented(
        "HDR-012",
        "Weak Permissions-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-16",),
        cvss=3.1,
    ),
    _implemented(
        "HDR-013",
        "Missing Cross-Origin-Opener-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-1021",),
        cvss=3.1,
    ),
    # HDR-014 and HDR-015 are INFO with no CVSS and no OWASP mapping: nothing is
    # exposed, and the Top 10 categorises weaknesses rather than unused optional
    # features. See each rule module's SEVERITY section.
    _implemented(
        "HDR-014",
        "Missing Cross-Origin-Embedder-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.INFO,
        MODULE_HEADERS,
        cwe=("CWE-16",),
        description="Informational: cross-origin isolation is intended but inactive.",
    ),
    _implemented(
        "HDR-015",
        "Missing Cross-Origin-Resource-Policy",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.INFO,
        MODULE_HEADERS,
        cwe=("CWE-200",),
        description="Informational: the document does not restrict cross-origin embedding.",
    ),
    _implemented(
        "HDR-016",
        "Deprecated Security Headers",
        RuleCategory.HTTP_SECURITY_HEADERS,
        Severity.LOW,
        MODULE_HEADERS,
        owasp=(_A05,),
        cwe=("CWE-1104",),
    ),
    # ── SSL / TLS ─────────────────────────────────────────────────────
    _implemented(
        "SSL-001",
        "HTTPS Not Enabled",
        RuleCategory.SSL_TLS,
        Severity.CRITICAL,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-319",),
    ),
    _check(
        "SSL-002",
        "Invalid Certificate",
        RuleCategory.SSL_TLS,
        Severity.HIGH,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-295",),
    ),
    _check(
        "SSL-003",
        "Expired Certificate",
        RuleCategory.SSL_TLS,
        Severity.HIGH,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-298",),
    ),
    _check(
        "SSL-004",
        "Weak TLS Version",
        RuleCategory.SSL_TLS,
        Severity.HIGH,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-326",),
    ),
    _check(
        "SSL-005",
        "Weak Cipher Suites",
        RuleCategory.SSL_TLS,
        Severity.MEDIUM,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-327",),
    ),
    _check(
        "SSL-006",
        "Self-Signed Certificate",
        RuleCategory.SSL_TLS,
        Severity.MEDIUM,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-295",),
    ),
    _check(
        "SSL-007",
        "Certificate Chain Issues",
        RuleCategory.SSL_TLS,
        Severity.MEDIUM,
        MODULE_SSL,
        owasp=(_A02,),
        cwe=("CWE-295",),
        confidence=Confidence.MEDIUM,
    ),
    # ── Cookie Security ───────────────────────────────────────────────
    _implemented(
        "COK-001",
        "Missing Secure Flag",
        RuleCategory.COOKIES,
        Severity.HIGH,
        MODULE_COOKIES,
        owasp=(_A05, _A02),
        cwe=("CWE-614", "CWE-311"),
        cvss=6.5,
    ),
    _implemented(
        "COK-002",
        "Missing HttpOnly Flag",
        RuleCategory.COOKIES,
        Severity.HIGH,
        MODULE_COOKIES,
        owasp=(_A05,),
        cwe=("CWE-1004",),
    ),
    _implemented(
        "COK-003",
        "Missing SameSite Attribute",
        RuleCategory.COOKIES,
        Severity.MEDIUM,
        MODULE_COOKIES,
        owasp=(_A05,),
        cwe=("CWE-1275",),
    ),
    _implemented(
        "COK-004",
        "Weak Cookie Configuration",
        RuleCategory.COOKIES,
        Severity.MEDIUM,
        MODULE_COOKIES,
        owasp=(_A05,),
        cwe=("CWE-16",),
        confidence=Confidence.MEDIUM,
    ),
    # ── WordPress ─────────────────────────────────────────────────────
    _implemented(
        "WP-001",
        "WordPress Detected",
        RuleCategory.WORDPRESS,
        Severity.INFO,
        MODULE_WORDPRESS,
        cwe=("CWE-200",),
        description="Informational: identifies the site as WordPress.",
    ),
    _implemented(
        "WP-002",
        "WordPress Version Exposed",
        RuleCategory.WORDPRESS,
        Severity.MEDIUM,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-200",),
    ),
    _implemented(
        "WP-003",
        "XML-RPC Enabled",
        RuleCategory.WORDPRESS,
        Severity.MEDIUM,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-16",),
    ),
    _implemented(
        "WP-004",
        "REST API User Enumeration",
        RuleCategory.WORDPRESS,
        Severity.MEDIUM,
        MODULE_WORDPRESS,
        owasp=(_A01,),
        cwe=("CWE-200",),
    ),
    _implemented(
        "WP-005",
        "Directory Listing Enabled",
        RuleCategory.WORDPRESS,
        Severity.MEDIUM,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-548",),
    ),
    _implemented(
        "WP-006",
        "Readme File Accessible",
        RuleCategory.WORDPRESS,
        Severity.LOW,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-200",),
    ),
    _implemented(
        "WP-007",
        "License File Accessible",
        RuleCategory.WORDPRESS,
        Severity.LOW,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-200",),
    ),
    _implemented(
        "WP-008",
        "Debug Log Accessible",
        RuleCategory.WORDPRESS,
        Severity.HIGH,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-532",),
    ),
    _implemented(
        "WP-009",
        "wp-config Backup Detected",
        RuleCategory.WORDPRESS,
        Severity.CRITICAL,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-530",),
    ),
    _implemented(
        "WP-010",
        "Installation Files Exposed",
        RuleCategory.WORDPRESS,
        Severity.HIGH,
        MODULE_WORDPRESS,
        owasp=(_A05,),
        cwe=("CWE-200",),
    ),
    # ── Information Disclosure ────────────────────────────────────────
    #
    # IMPLEMENTED IN STEP 17 except INF-004. INF-001, 002, 003 and 005 keep the
    # names and severities §7 documents; INF-006 to INF-011 are new rules numbered
    # above the documented range, so no existing id changes meaning. Recorded in
    # ROADMAP.md as a catalog amendment.
    _implemented(
        "INF-001",
        "Server Banner Disclosure",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.LOW,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    _implemented(
        "INF-002",
        "PHP Version Disclosure",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.MEDIUM,
        MODULE_INFO,
        owasp=(_A05, _A06),
        cwe=("CWE-200",),
        cvss=5.3,
    ),
    _implemented(
        "INF-003",
        "X-Powered-By Header",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.LOW,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    # NOT IMPLEMENTED. Directory index detection needs a directory to request, and
    # requesting candidate directory names is brute force — which ADR-006 and the
    # Step 17 brief both exclude. It waits for a step that can reach a directory
    # path legitimately, from a sitemap or a link in the page.
    _check(
        "INF-004",
        "Directory Index Exposure",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.MEDIUM,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-548",),
    ),
    _implemented(
        "INF-005",
        "Sensitive File Exposure",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.HIGH,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200", "CWE-538"),
        cvss=7.5,
    ),
    _implemented(
        "INF-006",
        "ASP.NET Version Exposed",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.LOW,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    _implemented(
        "INF-007",
        "ASP.NET MVC Version Exposed",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.LOW,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    _implemented(
        "INF-008",
        "Verbose Error Page",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.MEDIUM,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-209", "CWE-200"),
        cvss=5.3,
    ),
    _implemented(
        "INF-009",
        "Stack Trace Exposed",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.HIGH,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-209", "CWE-497"),
        cvss=7.5,
    ),
    _implemented(
        "INF-010",
        "Sensitive HTTP Headers Exposed",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.LOW,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    _implemented(
        "INF-011",
        "Technology Version Leakage",
        RuleCategory.INFORMATION_DISCLOSURE,
        Severity.LOW,
        MODULE_INFO,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    # ── Files & Directories ───────────────────────────────────────────
    #
    # FIL-003, 005 and 006 IMPLEMENTED IN STEP 17 with their documented names and
    # severities. The Step 17 brief numbered these DISC-012, DISC-008 and DISC-009
    # in the Information Disclosure category; they stay here, because category
    # drives §12 execution order and report grouping and KB-FIL-006 is already
    # published against FIL-006. Confirmed by the user.
    #
    # FIL-007 and FIL-008 are new, above the documented range.
    _check(
        "FIL-001",
        "robots.txt Found",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.INFO,
        MODULE_FILES,
        cwe=("CWE-200",),
        description="Informational: robots.txt is present and readable.",
    ),
    _check(
        "FIL-002",
        "sitemap.xml Found",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.INFO,
        MODULE_FILES,
        cwe=("CWE-200",),
        description="Informational: sitemap.xml is present and readable.",
    ),
    _implemented(
        "FIL-003",
        "Public Backup Files",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.HIGH,
        MODULE_FILES,
        owasp=(_A05,),
        cwe=("CWE-530", "CWE-200"),
        cvss=7.5,
    ),
    # NOT IMPLEMENTED. A log path is not deterministic — WordPress writes
    # `wp-content/debug.log`, other stacks write anywhere — so covering it needs a
    # WordPress-aware collector rather than a generic path list.
    _check(
        "FIL-004",
        "Public Log Files",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.HIGH,
        MODULE_FILES,
        owasp=(_A05,),
        cwe=("CWE-532",),
    ),
    _implemented(
        "FIL-005",
        "Git Repository Exposure",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.CRITICAL,
        MODULE_FILES,
        owasp=(_A05,),
        cwe=("CWE-527", "CWE-200"),
        cvss=9.1,
    ),
    _implemented(
        "FIL-006",
        "Environment File Exposure",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.CRITICAL,
        MODULE_FILES,
        owasp=(_A05,),
        cwe=("CWE-538", "CWE-200"),
        cvss=9.8,
    ),
    _implemented(
        "FIL-007",
        "Composer Files Accessible",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.MEDIUM,
        MODULE_FILES,
        owasp=(_A05, _A06),
        cwe=("CWE-200",),
        cvss=5.3,
    ),
    _implemented(
        "FIL-008",
        "Package Manifest Accessible",
        RuleCategory.FILES_AND_DIRECTORIES,
        Severity.LOW,
        MODULE_FILES,
        owasp=(_A05,),
        cwe=("CWE-200",),
        cvss=3.7,
    ),
    # ── DNS ───────────────────────────────────────────────────────────
    #
    # IMPLEMENTED IN STEP 19. DNS-001 to DNS-004 keep the names and severities §7
    # documents; DNS-005 to DNS-012 are new rules numbered above the documented range.
    # Recorded in ROADMAP.md as a catalog amendment.
    #
    # DNS-004 reports at MEDIUM confidence: DKIM selectors cannot be enumerated, so
    # "none of eight known selectors answered" is not the same fact as "DKIM is absent".
    # DNS-012 likewise — the RA flag is observed, what it implies about openness is not.
    _implemented(
        "DNS-001",
        "DNSSEC Not Enabled",
        RuleCategory.DNS,
        Severity.LOW,
        MODULE_DNS,
        owasp=(_A05, _A08),
        cwe=("CWE-350",),
        cvss=3.7,
    ),
    _implemented(
        "DNS-002",
        "SPF Missing",
        RuleCategory.DNS,
        Severity.MEDIUM,
        MODULE_DNS,
        owasp=(_A05, _A07),
        cwe=("CWE-290", "CWE-16"),
        cvss=5.3,
    ),
    _implemented(
        "DNS-003",
        "DMARC Missing",
        RuleCategory.DNS,
        Severity.MEDIUM,
        MODULE_DNS,
        owasp=(_A05, _A07),
        cwe=("CWE-290", "CWE-16"),
        cvss=5.3,
    ),
    _implemented(
        "DNS-004",
        "DKIM Missing",
        RuleCategory.DNS,
        Severity.MEDIUM,
        MODULE_DNS,
        owasp=(_A05, _A07),
        cwe=("CWE-290",),
        confidence=Confidence.MEDIUM,
        cvss=5.3,
    ),
    # ── DNS — Step 19 catalog amendment ───────────────────────────────
    _implemented(
        "DNS-005",
        "Weak SPF Policy",
        RuleCategory.DNS,
        Severity.MEDIUM,
        MODULE_DNS,
        owasp=(_A05, _A07),
        cwe=("CWE-290", "CWE-16"),
        cvss=5.3,
    ),
    _implemented(
        "DNS-006",
        "Weak DMARC Policy",
        RuleCategory.DNS,
        Severity.MEDIUM,
        MODULE_DNS,
        owasp=(_A05, _A07),
        cwe=("CWE-290", "CWE-16"),
        cvss=5.3,
    ),
    _implemented(
        "DNS-007",
        "CAA Record Missing",
        RuleCategory.DNS,
        Severity.LOW,
        MODULE_DNS,
        owasp=(_A05,),
        cwe=("CWE-295",),
        cvss=3.7,
    ),
    _implemented(
        "DNS-008",
        "Wildcard DNS Record Detected",
        RuleCategory.DNS,
        Severity.LOW,
        MODULE_DNS,
        owasp=(_A05,),
        cwe=("CWE-16",),
        cvss=3.7,
    ),
    # DNS-009 and DNS-012 are INFO with no CVSS and, for DNS-009, no OWASP mapping: a
    # cache lifetime is an operational trade-off rather than a weakness the Top 10
    # categorises. See each rule module's SEVERITY section.
    _implemented(
        "DNS-009",
        "Long DNS TTL",
        RuleCategory.DNS,
        Severity.INFO,
        MODULE_DNS,
        cwe=("CWE-16",),
        description="Informational: a TTL long enough to delay incident response.",
    ),
    _implemented(
        "DNS-010",
        "Multiple MX Misconfiguration",
        RuleCategory.DNS,
        Severity.MEDIUM,
        MODULE_DNS,
        owasp=(_A05,),
        cwe=("CWE-16",),
        cvss=5.3,
    ),
    _implemented(
        "DNS-011",
        "Deprecated DNS Record Types",
        RuleCategory.DNS,
        Severity.LOW,
        MODULE_DNS,
        owasp=(_A05,),
        cwe=("CWE-200", "CWE-1104"),
        cvss=3.1,
    ),
    _implemented(
        "DNS-012",
        "Open Resolver Detection",
        RuleCategory.DNS,
        Severity.INFO,
        MODULE_DNS,
        owasp=(_A05,),
        cwe=("CWE-16",),
        confidence=Confidence.MEDIUM,
        description="Informational: a nameserver advertises recursion via the RA flag.",
    ),
    # ── Server Configuration ──────────────────────────────────────────
    #
    # IMPLEMENTED IN STEP 18 except SRV-001. SRV-002, 003 and 004 keep the names and
    # severities §7 documents; SRV-005 to SRV-014 are new rules numbered above the
    # documented range. Recorded in ROADMAP.md as a catalog amendment.
    #
    # SRV-001 IS DELIBERATELY NOT IMPLEMENTED. "Server Information Disclosure" is the
    # `Server` header, which INF-001 already reports at Low with KB-INF-001 published.
    # A second rule for one directive would give a customer two findings, two
    # severities and two articles for one change — and the Step 18 brief's own
    # SRV-010 "Server Banner Exposure" is the same check a third time.
    #
    # It stays DRAFT rather than being deleted, because relationships.md §15 keeps
    # rules permanently: a historical finding may reference it.
    _check(
        "SRV-001",
        "Server Information Disclosure",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-200",),
        description="Superseded by INF-001, which reports the Server header.",
    ),
    _implemented(
        "SRV-002",
        "TRACE Method Enabled",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.HIGH,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-16", "CWE-489"),
        cvss=5.3,
    ),
    _implemented(
        "SRV-003",
        "OPTIONS Method Exposure",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-16",),
        cvss=3.7,
    ),
    _implemented(
        "SRV-004",
        "Directory Browsing Enabled",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.MEDIUM,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-548", "CWE-200"),
        cvss=5.3,
    ),
    # ── Server Configuration — Step 18 catalog amendment ──────────────
    _implemented(
        "SRV-005",
        "Default Apache Page Detected",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-1188", "CWE-200"),
        cvss=3.7,
    ),
    _implemented(
        "SRV-006",
        "Default Nginx Page Detected",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-1188", "CWE-200"),
        cvss=3.7,
    ),
    _implemented(
        "SRV-007",
        "Default IIS Page Detected",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-1188", "CWE-200"),
        cvss=3.7,
    ),
    _implemented(
        "SRV-008",
        "Default Server Error Pages",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-200", "CWE-1188"),
        cvss=3.7,
    ),
    _implemented(
        "SRV-009",
        "Missing HTTPS Redirect",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.MEDIUM,
        MODULE_SERVER,
        owasp=(_A05, _A02),
        cwe=("CWE-319",),
        cvss=5.9,
    ),
    _implemented(
        "SRV-010",
        "Mixed HTTP/HTTPS Availability",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.MEDIUM,
        MODULE_SERVER,
        owasp=(_A05, _A02),
        cwe=("CWE-319", "CWE-1188"),
        cvss=5.9,
    ),
    _implemented(
        "SRV-011",
        "Improper Redirect Configuration",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05, _A02),
        cwe=("CWE-601", "CWE-319"),
        cvss=3.1,
    ),
    # SRV-012 and SRV-013 report at MEDIUM confidence: the observation is direct, but
    # the relevance depends on conditions a passive scan cannot see — whether a shared
    # cache is in the path, and three of BREACH's four preconditions.
    _implemented(
        "SRV-012",
        "Improper Cache-Control Headers",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-524", "CWE-525"),
        confidence=Confidence.MEDIUM,
        cvss=3.1,
    ),
    _implemented(
        "SRV-013",
        "Weak Compression Configuration",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-310",),
        confidence=Confidence.MEDIUM,
        cvss=3.1,
    ),
    _implemented(
        "SRV-014",
        "Improper MIME Type Configuration",
        RuleCategory.SERVER_CONFIGURATION,
        Severity.LOW,
        MODULE_SERVER,
        owasp=(_A05,),
        cwe=("CWE-430", "CWE-16"),
        cvss=3.1,
    ),
    _implemented(
        "WP-011",
        "WordPress Plugins Detected",
        RuleCategory.WORDPRESS,
        Severity.INFO,
        MODULE_WORDPRESS,
        confidence=Confidence.MEDIUM,
        owasp=(),
        cwe=("CWE-200",),
    ),
    _implemented(
        "WP-012",
        "WordPress Theme Detected",
        RuleCategory.WORDPRESS,
        Severity.INFO,
        MODULE_WORDPRESS,
        confidence=Confidence.MEDIUM,
        owasp=(),
        cwe=("CWE-200",),
    ),
]
