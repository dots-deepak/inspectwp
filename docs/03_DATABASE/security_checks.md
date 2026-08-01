# InspectWP - Security Checks Entity

**Project:** InspectWP  
**Document:** Security Checks Entity  
**Database Table:** `security_checks`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team

---

# 1. Purpose

The `security_checks` entity defines every security rule supported by the InspectWP scanning engine.

Unlike `finding_instances`, which represent the results of a scan, `security_checks` represent the static definition of each security rule.

Each rule defines:

- What is being checked
- How it is categorized
- How severe it is
- Which Knowledge Base entry it uses
- Which OWASP and CWE mappings apply

This entity acts as the master catalog of scanner capabilities.

---

# 2. Responsibilities

The `security_checks` entity is responsible for:

- Rule Identification
- Rule Metadata
- Scanner Configuration
- Severity Definition
- Category Classification
- Knowledge Base Mapping
- Rule Versioning

It is **NOT** responsible for:

- Scan Results
- Evidence Collection
- Reports
- AI Explanations
- User Data

---

# 3. Relationships

```
Security Checks
       │
       │ 1 : N
       ▼
Finding Instances
```

```
Security Checks
       │
       │ 1 : 1
       ▼
Knowledge Base
```

One Security Check may generate many findings.

Each Security Check references one Knowledge Base entry.

---

# 4. Business Attributes

## Identity

- Rule ID
- Rule Name
- Rule Slug
- Rule Version

---

## Classification

- Category
- Severity
- Confidence Strategy

---

## Standards

- OWASP Category
- CWE Mapping
- CVSS Base Score

---

## Scanner

- Scanner Module
- Rule Enabled
- Rule Status

---

## References

- Knowledge Base ID
- Documentation URL
- Internal Notes

---

# 5. Rule Categories

Examples

- HTTP Security Headers
- SSL / TLS
- Cookies
- WordPress
- Information Disclosure
- DNS
- Server Configuration
- Files & Directories
- Security Best Practices

Each rule belongs to exactly one primary category.

---

# 6. Severity

Allowed values

```
Critical

High

Medium

Low

Info
```

Severity represents the default risk level assigned by the rule.

Individual findings store their own severity snapshot.

---

# 7. Rule Status

Allowed values

```
Draft

Testing

Production

Deprecated

Disabled
```

Only Production rules are executed during normal scans.

---

# 8. Business Rules

Every rule must have:

- Unique Rule ID
- Unique Slug
- Category
- Severity
- Knowledge Base Mapping

Every rule belongs to one scanner module.

Rules may be disabled without being deleted.

Historical findings continue to reference deprecated rules.

---

# 9. Rule Versioning

Every rule has a version.

Example

```
1.0.0
```

```
1.1.0
```

```
2.0.0
```

Version changes allow:

- Improved detection
- Better evidence collection
- Reduced false positives

Historical findings retain the rule version used during the scan.

---

# 10. Knowledge Base Mapping

Each rule references one Knowledge Base entry.

Example

```
HDR-001

↓

KB-HDR-001
```

Knowledge Base content may evolve independently while maintaining version history.

---

# 11. OWASP Mapping

Each rule should reference one or more OWASP categories.

Example

```
OWASP A05

Security Misconfiguration
```

Mappings should be updated whenever OWASP releases a new version.

---

# 12. CWE Mapping

Each rule should reference one or more Common Weakness Enumeration (CWE) identifiers.

Example

```
CWE-16

Configuration
```

These mappings support reporting and compliance.

---

# 13. CVSS

Every rule stores a default CVSS Base Score.

The score serves as the initial severity recommendation.

Historical findings retain the CVSS value captured during the scan.

---

# 14. Rule Manifest

Every scanner rule includes:

```
manifest.yaml
```

The manifest defines:

- Rule ID
- Name
- Version
- Category
- Severity
- Enabled Status
- Knowledge Base Reference

The manifest is the source of truth for rule metadata.

---

# 15. Rule Directory

Every rule follows the standard structure.

```
rule_name/

├── manifest.yaml
├── detector.py
├── tests.py
└── README.md
```

---

# 16. Rule Execution

Security Checks define **what** should be executed.

The Scanner Engine decides **when** the rule executes.

Rules execute independently.

Rules must never call one another directly.

---

# 17. Validation Rules

Required

- Rule ID
- Rule Name
- Slug
- Version
- Category
- Severity
- Knowledge Base ID

Rule IDs and slugs must be globally unique.

---

# 18. Index Strategy

Recommended indexes

- rule_id
- slug
- category
- severity
- status
- enabled

Unique indexes

```
rule_id
```

```
slug
```

---

# 19. Audit Events

Track:

- Rule Created
- Rule Updated
- Rule Enabled
- Rule Disabled
- Rule Deprecated
- Severity Updated
- Version Updated

Each event includes

- Rule ID
- Timestamp
- Previous Version
- New Version
- User (Administrator)

---

# 20. Performance Considerations

Rules are loaded once during scanner initialization.

Rule metadata should be cached in memory.

Knowledge Base lookups should avoid unnecessary database queries.

Disabled rules should not consume execution resources.

---

# 21. Future Extensions

Phase 2

- Rule Groups
- Custom Rule Sets
- Organization-specific Rules

Phase 3

- Marketplace Rules
- Community Rules
- Rule Dependencies
- Rule Priority Overrides

Phase 4

- AI-generated Detection Rules
- Dynamic Rule Updates
- Threat Intelligence Synchronization

The entity supports these enhancements without structural redesign.

---

# 22. Related Entities

```
finding_instances
```

Generated by Security Checks.

---

```
knowledge_base
```

Provides documentation and remediation.

---

```
scan_sessions
```

Execute Security Checks through the Scanner Engine.

---

```
scanner_catalog
```

Indexes and documents all available rules.

---

# 23. Design Principles

Security Checks represent the static definition of InspectWP's detection capabilities.

They are versioned, reusable, and independent of scan results.

Separating rule metadata from findings ensures:

- Better maintainability
- Cleaner versioning
- Historical accuracy
- Independent Knowledge Base evolution

---

# 24. Summary

The `security_checks` entity is the authoritative catalog of every security rule supported by InspectWP.

It defines rule metadata, severity, standards mappings, and Knowledge Base relationships while remaining independent of scan results. This separation enables a modular scanner architecture, reliable versioning, and long-term scalability.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Checks Entity |