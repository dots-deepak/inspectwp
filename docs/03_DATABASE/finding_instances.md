# InspectWP - Finding Instances Entity

**Project:** InspectWP  
**Document:** Finding Instances Entity  
**Database Table:** `finding_instances`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team

---

# 1. Purpose

The `finding_instances` entity represents an individual security finding detected during a specific scan session.

A finding is an immutable record of what the scanner observed at a particular point in time.

It contains:

- Detection Result
- Evidence
- Confidence
- Severity Snapshot
- Resolution Status
- Knowledge Base Reference

A finding does **not** contain the security explanation itself. That information is provided by the Knowledge Base.

---

# 2. Responsibilities

The `finding_instances` entity is responsible for:

- Recording Security Findings
- Storing Evidence
- Tracking Finding Status
- Recording Detection Confidence
- Preserving Historical Results
- Supporting Verification Scans

It is **NOT** responsible for:

- Vulnerability Descriptions
- Remediation Instructions
- Rule Definitions
- AI Explanations

---

# 3. Relationships

```
Scan Session
      │
      │ 1 : N
      ▼
Finding Instances
      │
      ├──────────────┐
      ▼              ▼
Security Check   Knowledge Base
```

Each finding belongs to one scan session.

Each finding references one security check.

Each finding references one version of the Knowledge Base.

---

# 4. Business Attributes

## Identity

- Finding ID
- Scan Session ID
- Website ID

---

## Detection

- Rule ID
- Rule Version
- Detection Timestamp

---

## Severity Snapshot

- Severity
- Risk Level
- CVSS Score

Severity is copied into the finding to preserve historical accuracy.

---

## Confidence

- High
- Medium
- Low

---

## Evidence

Examples

- Response Headers
- HTTP Status Code
- HTML Snippet
- Cookie Details
- SSL Information
- DNS Records
- Response URL

Evidence must be sufficient for independent verification.

---

## Knowledge Base Reference

- Knowledge Base ID
- Knowledge Base Version

This guarantees that historical reports remain accurate even if the Knowledge Base changes later.

---

## Resolution Status

- Detected
- Acknowledged
- In Progress
- Verification
- Resolved
- Closed
- False Positive

---

## Verification

- Verified By
- Verified At
- Verification Notes

---

# 5. Business Rules

Every finding belongs to exactly one scan session.

Every finding references one security rule.

Every finding references one Knowledge Base entry.

Findings are immutable after scan completion except for lifecycle status fields.

Evidence captured during the scan must never be modified.

---

# 6. Severity Levels

Allowed values

```
Critical

High

Medium

Low

Info
```

Severity reflects the risk at the time of detection.

Future rule updates must not change historical severity.

---

# 7. Confidence Levels

Allowed values

```
High

Medium

Low
```

Confidence represents how certain the scanner is that the issue exists.

Example

High

```
Missing HSTS header detected directly.
```

Medium

```
Server fingerprint suggests a configuration issue.
```

Low

```
Heuristic detection with limited evidence.
```

---

# 8. Finding Lifecycle

```
Detected
     │
     ▼
Acknowledged
     │
     ▼
In Progress
     │
     ▼
Verification
     │
     ▼
Resolved
     │
     ▼
Closed
```

Alternative path

```
Detected
     │
     ▼
False Positive
```

Lifecycle changes do not alter the original evidence.

---

# 9. Verification Scans

Verification scans compare previous findings with current scan results.

Possible outcomes

```
Still Exists
```

```
Resolved
```

```
Reappeared
```

Historical findings remain unchanged.

Verification creates a new scan session and updates the lifecycle of related findings where appropriate.

---

# 10. Evidence Requirements

Evidence should be:

- Reproducible
- Timestamped
- Machine-readable where possible
- Human-readable when necessary

Examples

HTTP Header

```
Strict-Transport-Security

Missing
```

Cookie

```
Secure Attribute

False
```

SSL

```
TLS Version

1.0
```

---

# 11. Risk Snapshot

Each finding stores the risk information that existed during the scan.

Includes

- Severity
- CVSS
- Risk Level

Historical reports must always display the stored snapshot rather than recalculating risk using newer rules.

---

# 12. AI Integration

AI may generate

- Explanation
- Business Impact Summary
- Technical Summary
- Suggested Priorities

AI output is supplemental.

It must never modify:

- Evidence
- Severity
- Rule ID
- Knowledge Base Reference

---

# 13. Reporting

Finding Instances are the primary source for:

- Technical Reports
- Executive Reports
- Dashboard Widgets
- Security Timelines
- Risk Trends

Reports should always use immutable finding data.

---

# 14. Validation Rules

Required

- Scan Session
- Rule ID
- Knowledge Base ID
- Severity
- Confidence

Evidence should not be empty for findings classified as Medium, High, or Critical unless the rule explicitly allows it.

---

# 15. Index Strategy

Recommended indexes

- scan_session_id
- website_id
- rule_id
- severity
- status
- confidence
- detected_at

Composite indexes

```
(scan_session_id, severity)
```

```
(scan_session_id, status)
```

```
(website_id, rule_id)
```

These optimize reporting and scan comparison queries.

---

# 16. Audit Events

Record

- Finding Created
- Finding Acknowledged
- Finding Assigned (Future)
- Verification Started
- Verification Completed
- Finding Resolved
- False Positive Marked

Each event should include

- Finding ID
- User ID
- Timestamp
- Previous Status
- New Status

---

# 17. Performance Considerations

Finding queries are expected to be the most frequently executed operations after dashboard requests.

The system should optimize for

- Filtering by severity
- Filtering by status
- Filtering by website
- Historical comparisons
- Report generation

Pagination is mandatory for websites with large finding histories.

---

# 18. Future Extensions

Phase 2

- Finding Assignment
- Comments
- Tags
- Remediation Tracking
- SLA Tracking

Phase 3

- Team Ownership
- Approval Workflow
- Risk Acceptance
- Compliance Mapping

Phase 4

- AI Root Cause Analysis
- Automated Verification
- Related Finding Correlation
- Threat Intelligence Correlation

The entity should support these enhancements without redesign.

---

# 19. Related Entities

```
scan_sessions
```

Parent entity.

---

```
security_checks
```

Defines the detection rule.

---

```
knowledge_base
```

Provides vulnerability documentation.

---

```
reports
```

Uses findings to generate security reports.

---

# 20. Design Principles

Finding Instances are immutable security records.

They preserve exactly what the scanner observed at a specific moment.

Business logic, AI, and future Knowledge Base updates must never alter the original detection evidence.

This guarantees reproducible scans, trustworthy reports, and accurate historical comparisons.

---

# 21. Summary

The `finding_instances` entity is the core evidence repository of InspectWP.

It records every detected security issue together with its evidence, severity, confidence, lifecycle, and Knowledge Base reference. By preserving immutable historical findings while allowing remediation tracking, it forms the foundation for reporting, verification scans, trend analysis, and future enterprise security workflows.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Finding Instances Entity |