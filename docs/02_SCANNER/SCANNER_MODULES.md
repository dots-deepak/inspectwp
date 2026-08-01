# InspectWP - Scanner Modules & Security Checks

**Project:** InspectWP
**Document:** Scanner Modules & Security Checks
**Version:** 1.0
**Status:** Approved
**Owner:** Deepak

---

# 1. Purpose

This document defines every scanner module available in InspectWP.

It serves as the master catalog for:

- Scanner development
- Rule implementation
- QA testing
- Report generation
- Knowledge Base mapping
- Future roadmap planning

Every security check implemented in InspectWP must belong to one scanner module.

---

# 2. Scanner Architecture

```
                    Website URL
                         │
                         ▼
                 Scan Orchestrator
                         │
 ┌──────────┬──────────┬──────────┬──────────┐
 ▼          ▼          ▼          ▼
HTTP       DNS        SSL      WordPress
 │          │          │          │
 ▼          ▼          ▼          ▼
 Rules     Rules      Rules     Rules
            │
            ▼
      Finding Generator
            │
            ▼
      Security Knowledge Base
            │
            ▼
          Reports
```

---

# 3. Scanner Design Principles

Every scanner module must:

- Be independent
- Perform passive analysis only
- Produce evidence
- Return structured findings
- Support rescan
- Be testable
- Avoid duplicate requests

---

# 4. Scanner Execution Priority

| Priority | Module |
|----------|--------|
| 1 | DNS |
| 2 | SSL/TLS |
| 3 | HTTP |
| 4 | Redirect Analysis |
| 5 | Security Headers |
| 6 | Cookies |
| 7 | Server Fingerprinting |
| 8 | WordPress Detection |
| 9 | WordPress Security |
| 10 | Information Disclosure |
| 11 | Best Practice Validation |

---

# 5. HTTP Scanner

Purpose

Analyze HTTP responses.

Checks

- HTTP Status Code
- Redirect Chain
- HTTP Methods
- Compression
- Cache Headers
- Content Type
- Response Size
- Server Banner
- Keep Alive
- Chunked Encoding

Outputs

- HTTP Metadata
- Response Headers
- Redirect Information

---

# 6. Security Header Scanner

Checks

- Strict-Transport-Security
- Content-Security-Policy
- X-Frame-Options
- X-Content-Type-Options
- Referrer-Policy
- Permissions-Policy
- Cross-Origin-Resource-Policy
- Cross-Origin-Embedder-Policy
- Cross-Origin-Opener-Policy

Severity

Medium to High

Evidence

Header values

---

# 7. SSL/TLS Scanner

Checks

- HTTPS Enabled
- Certificate Validity
- Expiration Date
- Self Signed Certificate
- Weak Cipher Support
- TLS Version
- Mixed Content Detection
- Certificate Chain
- HSTS Compatibility

Outputs

SSL Summary

---

# 8. DNS Scanner

Checks

- A Record
- AAAA Record
- CNAME
- MX Record
- TXT Record
- SPF
- DKIM
- DMARC
- NS Records
- DNSSEC

Outputs

DNS Information

---

# 9. Cookie Scanner

Checks

- Secure Flag
- HttpOnly Flag
- SameSite
- Cookie Lifetime
- Sensitive Cookies
- Duplicate Cookies

Outputs

Cookie Security Report

---

# 10. Server Fingerprint Scanner

Checks

- Server Software
- PHP Exposure
- ASP.NET Exposure
- Reverse Proxy Detection
- CDN Detection
- WAF Detection
- Hosting Provider Detection

Outputs

Infrastructure Summary

---

# 11. WordPress Detection Scanner

Checks

- WordPress Detection
- WordPress Version
- Theme Detection
- Active Theme Version
- Login URL Discovery
- XML-RPC
- REST API
- Generator Meta Tag

Outputs

WordPress Summary

---

# 12. WordPress Security Scanner

Checks

- readme.html Exposure
- License File Exposure
- wp-config Backup Files
- Debug Log Exposure
- Install.php Exposure
- Upgrade.php Exposure
- Directory Listing
- Upload Directory Listing
- Version Leakage
- User Enumeration
- Author Archive Enumeration
- Feed Version Leakage

Outputs

WordPress Security Findings

---

# 13. robots.txt Scanner

Checks

- robots.txt Exists
- Sensitive Paths
- Disallowed Directories
- Sitemap Presence

Outputs

robots.txt Analysis

---

# 14. Sitemap Scanner

Checks

- sitemap.xml Exists
- Multiple Sitemaps
- Sensitive URLs
- Sitemap Index

Outputs

Sitemap Summary

---

# 15. Backup Exposure Scanner

Checks

- .zip
- .bak
- .old
- .backup
- .tar
- .gz
- .sql

Common backup naming patterns

Outputs

Backup Exposure Findings

---

# 16. Directory Listing Scanner

Checks

Auto-index enabled

Sensitive folders

Common directories

Outputs

Directory Listing Findings

---

# 17. Information Disclosure Scanner

Checks

- PHP Version Exposure
- Apache Version
- nginx Version
- IIS Version
- Framework Headers
- Internal IP Leakage
- Email Exposure
- Generator Meta Tags

Outputs

Information Disclosure Summary

---

# 18. Redirect Scanner

Checks

- HTTP → HTTPS
- Redirect Loops
- Temporary Redirects
- Canonical Redirects

Outputs

Redirect Summary

---

# 19. Security Best Practices Scanner

Checks

- HTTPS Enforcement
- HSTS Best Practices
- Secure Cookies
- CSP Configuration
- Referrer Policy
- Modern TLS
- Security Header Completeness

Outputs

Best Practice Score

---

# 20. Performance Metadata Scanner

Purpose

Collect metadata that improves reporting without acting as a performance audit.

Checks

- HTTP Version
- Brotli/Gzip Support
- Cache Headers
- CDN Presence
- Compression Status

Outputs

Infrastructure Metadata

---

# 21. Scan Outputs

Every scanner produces:

- Findings
- Evidence
- Metadata
- Execution Time
- Confidence
- Errors (if any)

---

# 22. Rescan Support

Every module supports:

## Full Scan

Execute all rules.

## Verification Scan

Execute only rules related to selected findings.

---

# 23. Knowledge Base Mapping

Every rule maps to exactly one Knowledge Base entry.

Example

```
missing_hsts

↓

KB-0001
```

No rule may exist without a corresponding Knowledge Base entry.

---

# 24. Testing Requirements

Every scanner module must include:

- Unit Tests
- Mock Responses
- Positive Cases
- Negative Cases
- Edge Cases
- Regression Tests

---

# 25. Phase 1 Deliverables

The initial release includes:

| Module | Status |
|---------|--------|
| HTTP | ✅ |
| Security Headers | ✅ |
| SSL/TLS | ✅ |
| DNS | ✅ |
| Cookies | ✅ |
| Server Fingerprinting | ✅ |
| WordPress Detection | ✅ |
| WordPress Security | ✅ |
| robots.txt | ✅ |
| Sitemap | ✅ |
| Backup Exposure | ✅ |
| Directory Listing | ✅ |
| Information Disclosure | ✅ |
| Redirect Analysis | ✅ |
| Security Best Practices | ✅ |
| Performance Metadata | ✅ |

---

# 26. Phase 2 Modules

Reserved for future releases.

- WordPress Plugin Deep Scan
- File Integrity Monitoring
- Malware Detection
- Database Security
- File Permissions
- Plugin Vulnerability Correlation
- Scheduled Monitoring
- Continuous Security Monitoring

---

# 27. Summary

The Scanner Modules document defines the complete inspection capability of InspectWP.

Every security check must belong to one scanner module, follow the Rule Engine contract, produce evidence, and integrate with the Security Knowledge Base.

This modular architecture allows InspectWP to expand over time while maintaining a consistent and predictable scanning framework.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Scanner Modules Specification |