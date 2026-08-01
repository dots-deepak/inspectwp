# InspectWP - Scanner Catalog

**Project:** InspectWP  
**Document:** Scanner Catalog  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team

---

# 1. Purpose

The Scanner Catalog is the master inventory of every security check implemented by InspectWP.

It provides a centralized reference for:

- Scanner Rules
- Categories
- Severity Levels
- OWASP Mapping
- CWE Mapping
- Detection Method
- Evidence Collected
- Knowledge Base Reference
- Development Status

This document serves as the primary index for the scanner engine.

---

# 2. Scanner Philosophy

InspectWP performs **passive security analysis only**.

The scanner:

- Never exploits vulnerabilities
- Never modifies the target website
- Never performs brute-force attacks
- Never uploads files
- Never executes remote code
- Never performs denial-of-service testing

Its objective is to identify security weaknesses using publicly accessible information.

---

# 3. Rule Categories

The scanner is organized into the following categories:

| Category | Purpose |
|----------|----------|
| HTTP Security Headers | Analyze missing or weak HTTP security headers |
| SSL / TLS | Certificate and HTTPS configuration |
| Cookies | Cookie security attributes |
| Server Configuration | Information disclosure and server settings |
| WordPress | WordPress-specific checks |
| Files & Directories | Publicly accessible files |
| Information Disclosure | Version leaks and sensitive data |
| DNS | DNS configuration analysis |
| Content Security | Browser protection mechanisms |
| Performance & Security | Security-impacting performance configurations |

---

# 4. Rule Status

Each rule has one of the following statuses:

- Planned
- In Development
- Testing
- Production
- Deprecated

---

# 5. Severity Levels

| Severity | Description |
|-----------|-------------|
| Critical | Immediate action required |
| High | Significant security risk |
| Medium | Moderate security risk |
| Low | Minor security improvement |
| Info | Informational finding |

---

# 6. Detection Confidence

Each finding includes a confidence score.

| Level | Meaning |
|--------|---------|
| High | Strong evidence |
| Medium | Good evidence |
| Low | Limited evidence |

---

# 7. Scanner Rule Catalog

## HTTP Security Headers

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| HDR-001 | Missing HSTS Header | High | Planned |
| HDR-002 | Missing CSP Header | High | Planned |
| HDR-003 | Missing X-Frame-Options | Medium | Planned |
| HDR-004 | Missing X-Content-Type-Options | Medium | Planned |
| HDR-005 | Missing Referrer-Policy | Low | Planned |
| HDR-006 | Missing Permissions-Policy | Low | Planned |
| HDR-007 | Weak CSP Configuration | Medium | Planned |
| HDR-008 | Insecure CORS Configuration | High | Planned |

---

## SSL / TLS

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| SSL-001 | HTTPS Not Enabled | Critical | Planned |
| SSL-002 | Invalid Certificate | High | Planned |
| SSL-003 | Expired Certificate | High | Planned |
| SSL-004 | Weak TLS Version | High | Planned |
| SSL-005 | Weak Cipher Suites | Medium | Planned |
| SSL-006 | Self-Signed Certificate | Medium | Planned |
| SSL-007 | Certificate Chain Issues | Medium | Planned |

---

## Cookie Security

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| COK-001 | Missing Secure Flag | High | Planned |
| COK-002 | Missing HttpOnly Flag | High | Planned |
| COK-003 | Missing SameSite Attribute | Medium | Planned |
| COK-004 | Weak Cookie Configuration | Medium | Planned |

---

## WordPress

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| WP-001 | WordPress Detected | Info | Planned |
| WP-002 | WordPress Version Exposed | Medium | Planned |
| WP-003 | XML-RPC Enabled | Medium | Planned |
| WP-004 | REST API User Enumeration | Medium | Planned |
| WP-005 | Directory Listing Enabled | Medium | Planned |
| WP-006 | Readme File Accessible | Low | Planned |
| WP-007 | License File Accessible | Low | Planned |
| WP-008 | Debug Log Accessible | High | Planned |
| WP-009 | wp-config Backup Detected | Critical | Planned |
| WP-010 | Installation Files Exposed | High | Planned |

---

## Information Disclosure

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| INF-001 | Server Banner Disclosure | Low | Planned |
| INF-002 | PHP Version Disclosure | Medium | Planned |
| INF-003 | X-Powered-By Header | Low | Planned |
| INF-004 | Directory Index Exposure | Medium | Planned |
| INF-005 | Sensitive File Exposure | High | Planned |

---

## Files & Directories

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| FIL-001 | robots.txt Found | Info | Planned |
| FIL-002 | sitemap.xml Found | Info | Planned |
| FIL-003 | Public Backup Files | High | Planned |
| FIL-004 | Public Log Files | High | Planned |
| FIL-005 | Git Repository Exposure | Critical | Planned |
| FIL-006 | Environment File Exposure | Critical | Planned |

---

## DNS

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| DNS-001 | DNSSEC Not Enabled | Low | Planned |
| DNS-002 | SPF Missing | Medium | Planned |
| DNS-003 | DMARC Missing | Medium | Planned |
| DNS-004 | DKIM Missing | Medium | Planned |

---

## Server Configuration

| Rule ID | Rule Name | Severity | Status |
|----------|-----------|----------|--------|
| SRV-001 | Server Information Disclosure | Low | Planned |
| SRV-002 | TRACE Method Enabled | High | Planned |
| SRV-003 | OPTIONS Method Exposure | Low | Planned |
| SRV-004 | Directory Browsing Enabled | Medium | Planned |

---

# 8. Rule Metadata

Every scanner rule must define:

- Rule ID
- Rule Name
- Category
- Description
- Severity
- Confidence
- OWASP Mapping
- CWE Mapping
- Knowledge Base ID
- Version
- Author
- Status

---

# 9. Rule Directory Structure

Each rule must follow the standard layout:

```
rule_name/

├── manifest.yaml
├── detector.py
├── tests.py
└── README.md
```

---

# 10. Rule Execution Requirements

Every rule must:

- Execute independently
- Produce structured findings
- Collect evidence
- Return confidence level
- Reference a Knowledge Base entry
- Complete within acceptable performance limits

Rules must never depend on other rules.

---

# 11. Evidence Requirements

Every finding should include evidence where applicable.

Examples:

- HTTP response headers
- Response status code
- Certificate details
- Cookie attributes
- DNS records
- HTML snippets
- Response URLs

Evidence should be sufficient for users to verify the finding.

---

# 12. Knowledge Base Mapping

Each rule maps to exactly one Knowledge Base entry.

Example:

```
Rule

HDR-001

↓

Knowledge Base

KB-HDR-001
```

Knowledge Base entries may evolve independently while preserving version history.

---

# 13. Testing Requirements

Every rule must include:

- Unit Tests
- Positive Detection Tests
- Negative Detection Tests
- Edge Case Tests
- Performance Tests (where applicable)

Regression tests should be added whenever bugs are fixed.

---

# 14. Performance Targets

Individual rule execution should:

- Minimize HTTP requests
- Avoid duplicate network calls
- Reuse shared scan context
- Complete within expected execution time

The scanner engine should execute rules efficiently without unnecessary overhead.

---

# 15. Future Rule Categories

Planned future additions include:

- Security.txt Analysis
- Content Fingerprinting
- Third-Party Library Detection
- CDN Configuration
- Cloud Provider Identification
- HTTP/2 & HTTP/3 Analysis
- Email Security
- Threat Intelligence Correlation
- Authenticated WordPress Checks
- Plugin & Theme Analysis (Phase 4)

---

# 16. Scanner Lifecycle

```
Discovery

↓

Context Collection

↓

Rule Selection

↓

Rule Execution

↓

Evidence Collection

↓

Finding Generation

↓

Knowledge Base Mapping

↓

Risk Scoring

↓

Report Generation
```

---

# 17. Maintenance

Every scanner rule should be periodically reviewed to:

- Reflect new security best practices
- Update OWASP mappings
- Update CWE mappings
- Improve detection accuracy
- Reduce false positives
- Improve performance

Deprecated rules should remain documented for historical reference.

---

# 18. Summary

The Scanner Catalog is the authoritative inventory of every security rule available in InspectWP.

It provides a standardized reference for development, testing, documentation, reporting, and future expansion of the scanning engine while ensuring every rule follows consistent engineering and security standards.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Scanner Catalog |