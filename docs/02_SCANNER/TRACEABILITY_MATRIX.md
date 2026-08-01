# InspectWP - Security Traceability Matrix (STM)

**Project:** InspectWP  
**Document:** Security Traceability Matrix (STM)  
**Version:** 1.0  
**Status:** Living Document  
**Owner:** Product & Engineering Team

---

# 1. Purpose

The Security Traceability Matrix (STM) provides end-to-end traceability for every security feature implemented in InspectWP.

Every security check must be traceable across the entire application lifecycle.

The STM ensures:

- No missing implementations
- No undocumented rules
- No orphan Knowledge Base entries
- No untested features
- Feature parity with competitors
- Easier release management

This document is updated throughout the life of the project.

---

# 2. Traceability Flow

Every feature follows the same lifecycle.

```

Business Requirement

↓

Scanner Module

↓

Security Rule

↓

Knowledge Base

↓

Database

↓

API

↓

Frontend

↓

PDF Report

↓

AI Recommendation

↓

QA Tests

↓

Release

```

No feature is considered complete until every stage is implemented.

---

# 3. Status Definitions

| Status | Meaning |
|----------|---------|
| Planned | Feature approved but not started |
| In Progress | Development has started |
| Ready for QA | Development complete |
| Tested | QA completed |
| Released | Included in production |
| Deprecated | Removed or replaced |

---

# 4. Priority Levels

| Priority | Meaning |
|----------|---------|
| P0 | Critical |
| P1 | High |
| P2 | Medium |
| P3 | Low |

---

# 5. Scanner Module Coverage

| Module | Status | Priority |
|---------|--------|----------|
| HTTP | Planned | P0 |
| Security Headers | Planned | P0 |
| SSL/TLS | Planned | P0 |
| DNS | Planned | P1 |
| Cookies | Planned | P1 |
| Server Fingerprinting | Planned | P1 |
| WordPress Detection | Planned | P0 |
| WordPress Security | Planned | P0 |
| robots.txt | Planned | P2 |
| Sitemap | Planned | P2 |
| Redirect Analysis | Planned | P1 |
| Information Disclosure | Planned | P0 |
| Backup Exposure | Planned | P0 |
| Directory Listing | Planned | P0 |
| Best Practices | Planned | P1 |
| Performance Metadata | Planned | P2 |

---

# 6. Feature Traceability Matrix

Each security check must have a complete implementation record.

| Field | Description |
|--------|-------------|
| Feature ID | Internal feature identifier |
| KB ID | Knowledge Base identifier |
| Scanner Module | Module responsible |
| Rule Slug | Rule identifier |
| Severity | Critical / High / Medium / Low / Info |
| OWASP | Mapping |
| CWE | Mapping |
| API Endpoint | Backend endpoint |
| Database | Tables affected |
| Dashboard | UI implementation |
| PDF | Included in report |
| AI | AI explanation available |
| Tests | Unit + Integration |
| Status | Current progress |

---

# 7. Example Feature

## Missing HSTS Header

| Property | Value |
|-----------|-------|
| Feature ID | F-001 |
| KB ID | KB-0001 |
| Scanner | Security Headers |
| Rule | missing_hsts |
| Severity | Medium |
| OWASP | Security Misconfiguration |
| CWE | CWE-693 |
| API | GET /scan/{id} |
| Dashboard | Yes |
| PDF | Yes |
| AI | Yes |
| Tests | Unit + Integration |
| Status | Planned |

---

# 8. Rule Coverage Matrix

Every implemented rule must appear here.

| Rule | Scanner | KB | Tests | Report | AI | Status |
|------|----------|----|--------|--------|----|--------|
| missing_hsts | Headers | KB-0001 | ☐ | ☐ | ☐ | Planned |
| missing_csp | Headers | KB-0002 | ☐ | ☐ | ☐ | Planned |
| xmlrpc_enabled | WordPress | KB-0003 | ☐ | ☐ | ☐ | Planned |
| wp_version_exposed | WordPress | KB-0004 | ☐ | ☐ | ☐ | Planned |

---

# 9. API Coverage Matrix

Every frontend feature must map to an API.

| Feature | API | Status |
|----------|-----|--------|
| Start Scan | POST /scan | Planned |
| Rescan | POST /scan/{id}/verify | Planned |
| Scan History | GET /scans | Planned |
| Report | GET /report/{id} | Planned |
| Findings | GET /findings | Planned |

---

# 10. Database Coverage Matrix

Every feature must have persistence.

| Feature | Tables |
|----------|--------|
| Scan | scan_sessions |
| Findings | finding_instances |
| Reports | reports |
| Security Rules | security_checks |
| Websites | websites |
| Users | users |

---

# 11. UI Coverage Matrix

Every backend feature must have a corresponding UI.

| Feature | Dashboard | Report | Settings |
|----------|-----------|--------|----------|
| Security Score | ✔ | ✔ | - |
| Findings | ✔ | ✔ | - |
| Evidence | ✔ | ✔ | - |
| Rescan | ✔ | ✔ | - |
| Timeline | ✔ | ✔ | - |

---

# 12. Report Coverage Matrix

Every finding must appear consistently in exported reports.

| Section | Status |
|----------|--------|
| Executive Summary | Planned |
| Score | Planned |
| Findings | Planned |
| Evidence | Planned |
| Recommendations | Planned |
| Verification | Planned |
| AI Summary | Planned |

---

# 13. QA Coverage Matrix

Every feature requires automated testing.

| Test Type | Required |
|------------|----------|
| Unit Tests | ✔ |
| Integration Tests | ✔ |
| API Tests | ✔ |
| Regression Tests | ✔ |
| Report Tests | ✔ |

No feature may be released without passing all required tests.

---

# 14. Competitor Parity Matrix

This section tracks parity with competing products.

| Competitor Feature | InspectWP Status | Notes |
|--------------------|------------------|-------|
| Security Headers | Planned | Phase 1 |
| SSL Analysis | Planned | Phase 1 |
| Cookie Analysis | Planned | Phase 1 |
| WordPress Detection | Planned | Phase 1 |
| Security Score | Planned | Phase 1 |
| PDF Reports | Planned | Phase 1 |
| Rescan | Planned | Enhanced Verification Workflow |
| Scan History | Planned | Timeline View |
| Evidence | Planned | Rich Evidence Model |
| Recommendations | Planned | AI + Knowledge Base |

Additional rows should be added as competitor analysis continues.

---

# 15. Release Checklist

Before a release, verify:

- Scanner implemented
- Rule registered
- Knowledge Base completed
- API implemented
- Database migration complete
- UI complete
- Report updated
- AI prompt verified
- Tests passing
- Documentation updated

---

# 16. Metrics

Track project progress.

| Metric | Target |
|----------|--------|
| Planned Rules | 100% |
| Implemented Rules | 0% |
| Tested Rules | 0% |
| Knowledge Base Coverage | 0% |
| API Coverage | 0% |
| UI Coverage | 0% |

These values are updated throughout development.

---

# 17. Ownership

Every feature should have clear ownership.

| Area | Owner |
|------|-------|
| Product | Product Owner |
| Backend | Backend Engineer |
| Frontend | Frontend Engineer |
| Security Rules | Security Engineer |
| QA | QA Engineer |
| Documentation | Technical Writer |

---

# 18. Maintenance

The STM must be updated whenever:

- A new scanner module is added
- A new rule is introduced
- An API changes
- A report section changes
- A feature is deprecated
- A release is prepared

This document is considered a living artifact and remains synchronized with the codebase throughout the project's lifecycle.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Traceability Matrix |