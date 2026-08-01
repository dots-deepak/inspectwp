# InspectWP - Knowledge Base Entity

**Project:** InspectWP  
**Document:** Knowledge Base Entity  
**Database Table:** `knowledge_base`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team

---

# 1. Purpose

The `knowledge_base` entity is the authoritative repository of security documentation used throughout InspectWP.

It contains the human-readable information associated with each security issue detected by the scanner, including technical explanations, business impact, remediation guidance, references, and compliance mappings.

Unlike `finding_instances`, which store evidence collected during a scan, the Knowledge Base stores reusable security intelligence that can be referenced by multiple findings across all scan sessions.

The Knowledge Base is intentionally separated from detection logic to allow documentation to evolve independently of scanner rules.

---

# 2. Responsibilities

The `knowledge_base` entity is responsible for:

- Security Issue Documentation
- Technical Explanations
- Business Impact Analysis
- Remediation Guidance
- References
- Compliance Mapping
- Version Management
- AI Context

It is **NOT** responsible for:

- Security Detection
- Evidence Storage
- Scan Results
- Rule Execution
- User Data

---

# 3. Relationships

```
Security Checks
       │
       │ 1 : 1
       ▼
Knowledge Base
       │
       │ 1 : N
       ▼
Finding Instances
```

A Knowledge Base entry belongs to one Security Check.

A Knowledge Base entry may be referenced by many Finding Instances.

Finding Instances store the Knowledge Base version used at the time of the scan.

---

# 4. Business Attributes

## Identity

- Knowledge Base ID
- Rule ID
- Version
- Slug

---

## Overview

- Title
- Short Description
- Summary

---

## Technical Information

- Technical Explanation
- Detection Logic Summary
- Common Causes

---

## Business Impact

- Business Risk
- Security Risk
- User Impact
- Compliance Impact

---

## Remediation

- Fix Description
- Best Practices
- Verification Steps

---

## References

- OWASP
- CWE
- CVSS
- Vendor Documentation
- RFC References
- External Security Resources

---

## Metadata

- Status
- Published Date
- Updated Date
- Author

---

# 5. Business Rules

Every Knowledge Base entry belongs to exactly one Security Check.

Each Security Check should have one active Knowledge Base entry.

Knowledge Base entries are versioned.

Historical findings must continue referencing the version used when they were detected.

Knowledge Base updates must never modify historical reports.

---

# 6. Content Structure

Each Knowledge Base article should contain the following sections.

## Overview

Explain the issue in simple language.

---

## Why It Matters

Describe the business and technical risks.

---

## Technical Details

Explain:

- What was detected
- Why it is insecure
- Typical attack scenarios

---

## Impact

Possible consequences may include:

- Information Disclosure
- Session Hijacking
- Clickjacking
- Man-in-the-Middle Attacks
- Data Leakage
- Compliance Violations

---

## Remediation

Provide practical guidance.

Include:

- Recommended Configuration
- Example Configuration
- Verification Steps
- Common Mistakes

---

## References

Include authoritative sources.

Examples:

- OWASP
- CWE
- CVSS
- RFC Documents
- Vendor Documentation
- Official WordPress Documentation

---

# 7. Versioning

Knowledge Base entries are versioned independently.

Example

```
KB-HDR-001

Version 1.0.0
```

```
KB-HDR-001

Version 1.1.0
```

```
KB-HDR-001

Version 2.0.0
```

Minor versions improve wording or references.

Major versions introduce significant documentation or remediation changes.

Historical findings retain the original Knowledge Base version.

---

# 8. Status

Allowed values

```
Draft

Review

Published

Deprecated

Archived
```

Only Published entries are available to reports and dashboards.

---

# 9. AI Integration

The Knowledge Base is the primary source of truth for AI-generated content.

AI may use Knowledge Base content to generate:

- Executive Summaries
- Technical Explanations
- Business Risk Summaries
- Prioritized Recommendations
- Report Narratives

AI must not invent remediation that contradicts the Knowledge Base.

---

# 10. Compliance Mapping

Each entry may reference:

- OWASP Top 10
- CWE
- CVSS
- PCI DSS
- ISO 27001
- NIST Cybersecurity Framework

These mappings improve enterprise reporting.

---

# 11. Validation Rules

Required

- Knowledge Base ID
- Rule ID
- Version
- Title
- Summary
- Technical Explanation
- Remediation
- Status

Title and Slug must be unique.

---

# 12. Publishing Workflow

```
Draft
   │
   ▼
Review
   │
   ▼
Published
```

If a newer version is created

```
Published

↓

Deprecated

↓

Archived
```

Published entries remain available for historical findings.

---

# 13. Index Strategy

Recommended indexes

- knowledge_base_id
- rule_id
- slug
- version
- status

Unique indexes

```
knowledge_base_id
```

```
(rule_id, version)
```

```
slug
```

---

# 14. Audit Events

Track

- Article Created
- Article Updated
- Version Published
- Article Deprecated
- Article Archived
- References Updated

Each event should record

- Knowledge Base ID
- Version
- User
- Timestamp
- Modified Sections

---

# 15. Performance Considerations

Knowledge Base articles change infrequently.

Frequently accessed entries should be cached.

Reports should avoid repeated database queries for identical articles.

Markdown content may be pre-rendered for improved performance.

---

# 16. Future Extensions

Phase 2

- Rich Markdown
- Code Highlighting
- Images
- Diagrams
- Videos

Phase 3

- Multiple Languages
- Search
- Tags
- Categories
- Related Articles

Phase 4

- AI-assisted Article Generation
- Community Contributions
- Vendor-specific Guidance
- Dynamic Threat Intelligence References

The versioning model supports these enhancements without schema redesign.

---

# 17. Related Entities

```
security_checks
```

Defines the associated detection rule.

---

```
finding_instances
```

References Knowledge Base articles for explanations and remediation.

---

```
reports
```

Uses Knowledge Base content when generating technical and executive reports.

---

```
scan_sessions
```

Indirectly references Knowledge Base content through Finding Instances.

---

# 18. Design Principles

The Knowledge Base is intentionally separated from scanner rules and scan results.

This separation provides:

- Independent documentation updates
- Reliable historical reporting
- Cleaner scanner architecture
- Better maintainability
- AI-ready structured content
- Reusable security intelligence

The Knowledge Base is documentation, not detection logic.

---

# 19. Summary

The `knowledge_base` entity is the documentation foundation of InspectWP.

It stores versioned security intelligence, technical explanations, remediation guidance, compliance mappings, and authoritative references for every supported security check. By separating documentation from detection, InspectWP ensures that scan results remain historically accurate while allowing security guidance to evolve over time.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Knowledge Base Entity |