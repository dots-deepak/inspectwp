# InspectWP - Scan Sessions Entity

**Project:** InspectWP  
**Document:** Scan Sessions Entity  
**Database Table:** `scan_sessions`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team

---

# 1. Purpose

The `scan_sessions` entity represents a single execution of the InspectWP scanning engine against a website.

A Scan Session is an immutable record that captures the complete security assessment performed at a specific point in time.

Every scan generates:

- Security Score
- Findings
- Scan Artifact
- Reports
- AI Summary
- Execution Metadata

Historical scan sessions are never modified after completion.

---

# 2. Responsibilities

The `scan_sessions` entity is responsible for:

- Scan Execution Metadata
- Scan Status
- Security Score
- Execution Timing
- Scan Statistics
- Scanner Version
- Rule Execution Summary

It is **NOT** responsible for:

- Individual Findings
- Knowledge Base Content
- Scanner Rules
- User Authentication

---

# 3. Relationships

```
Website
   │
   │ 1 : N
   ▼
Scan Sessions
   │
   ├───────────────┐
   ▼               ▼
Findings        Reports
   │
   ▼
Scan Artifact
```

Each scan session belongs to exactly one website.

A scan session may contain:

- Multiple findings
- Multiple reports
- One scan artifact

---

# 4. Business Attributes

## Identity

- Scan ID
- Website ID
- Scan Number

---

## Scan Information

- Scan Type
- Scan Status
- Scanner Version
- Rule Set Version

---

## Timing

- Started At
- Completed At
- Duration

---

## Security Results

- Overall Security Score
- Grade
- Risk Level

---

## Statistics

- Rules Executed
- Rules Passed
- Rules Failed
- Findings Count
- Critical Count
- High Count
- Medium Count
- Low Count
- Informational Count

---

## Execution

- Execution Mode
- Retry Count
- Trigger Source

---

## References

- Scan Artifact
- AI Summary
- Generated Reports

---

# 5. Scan Types

Phase 1 supports:

```
FULL_SCAN
```

Complete passive security assessment.

```
VERIFICATION_SCAN
```

Checks whether previously detected findings have been resolved.

Future scan types:

- Scheduled Scan
- Quick Scan
- Authenticated Scan
- Deep Scan

---

# 6. Scan Status

Allowed values

```
Pending

↓

Queued

↓

Running

↓

Completed
```

Failure states

```
Failed

Cancelled

Timed Out
```

Completed scans are immutable.

---

# 7. Business Rules

Every scan belongs to one website.

A scan cannot exist without a website.

Completed scans are immutable.

Failed scans retain execution logs.

Every completed scan produces:

- Finding Instances
- Scan Artifact
- Security Score

Verification scans reference previous completed scans.

---

# 8. Security Score

Each scan generates a score.

Range

```
0 - 100
```

Example

```
95

Excellent
```

```
82

Good
```

```
61

Needs Improvement
```

```
34

High Risk
```

The scoring algorithm is versioned to ensure historical consistency.

---

# 9. Scan Lifecycle

```
Created
    │
    ▼
Queued
    │
    ▼
Running
    │
    ▼
Completed
```

Failure flow

```
Running
    │
    ▼
Failed
```

Cancelled flow

```
Queued
    │
    ▼
Cancelled
```

Completed scans cannot return to previous states.

---

# 10. Trigger Sources

Supported trigger sources

Phase 1

- Manual

Future

- Scheduler
- API
- Webhook
- WordPress Plugin
- Monitoring Engine

---

# 11. Rule Execution Summary

Every scan records:

- Total Rules
- Executed Rules
- Skipped Rules
- Failed Rules
- Execution Duration

This information supports diagnostics and reporting.

---

# 12. Scan Artifact

Each completed scan generates exactly one Scan Artifact.

The artifact contains:

- HTTP Responses
- Response Headers
- SSL Details
- DNS Records
- Technology Detection
- Scanner Metadata
- Raw Evidence

The artifact acts as the canonical snapshot of the scan.

---

# 13. AI Integration

A completed scan may generate:

- Executive Summary
- Risk Summary
- AI Recommendations

AI outputs are generated from the Scan Artifact.

AI must never modify findings.

---

# 14. Report Generation

Reports are generated from completed scan sessions.

Supported reports

- Dashboard
- HTML
- PDF

Reports preserve historical scan context.

Regenerating a report should not change historical findings.

---

# 15. Validation Rules

A scan may only start if:

- Website exists
- Website is verified
- No conflicting scan is running (Phase 1)

Duration must be non-negative.

Completed timestamp must be greater than start timestamp.

---

# 16. Performance Targets

Target execution

Verification Scan

```
<10 seconds
```

Full Scan

```
<30 seconds
```

Future authenticated scans may exceed these limits.

---

# 17. Index Strategy

Recommended indexes

- website_id
- scan_status
- scan_type
- started_at
- completed_at
- security_score

Composite indexes

```
(website_id, started_at DESC)
```

```
(website_id, scan_status)
```

These optimize dashboard and history queries.

---

# 18. Data Retention

Completed scan sessions are permanent.

Historical scans must never be overwritten.

Retention policies may archive older scans but should preserve their integrity.

---

# 19. Audit Events

Record:

- Scan Created
- Scan Queued
- Scan Started
- Scan Completed
- Scan Failed
- Scan Cancelled
- Report Generated

Each event should include

- Scan ID
- Website ID
- User ID
- Timestamp
- Status
- Duration

---

# 20. Future Extensions

Phase 2

- Scheduled Scans
- Parallel Rule Execution
- Incremental Scans
- Scan Queue Priorities

Phase 3

- Multi-region Scanning
- Distributed Workers
- Scan Agents
- Enterprise Scheduling

Phase 4

- Authenticated WordPress Scans
- Plugin Enumeration
- Theme Enumeration
- File Integrity Analysis
- Configuration Analysis

The entity is designed to support these enhancements without schema redesign.

---

# 21. Related Entities

```
websites
```

Parent entity.

---

```
finding_instances
```

Stores individual findings detected during the scan.

---

```
reports
```

Generated from the completed scan.

---

```
security_checks
```

Rules executed during the scan.

---

```
knowledge_base
```

Referenced indirectly through findings.

---

# 22. Design Principles

The Scan Session is the central execution record within InspectWP.

It is:

- Immutable
- Auditable
- Versioned
- Reproducible
- Independent of future Knowledge Base updates

Every security assessment should be reproducible from its associated Scan Artifact.

---

# 23. Summary

The `scan_sessions` entity represents the execution lifecycle of InspectWP's passive security scanner.

It provides an immutable historical record of every scan, including execution metadata, security scores, findings, reports, and scan artifacts. This design enables historical comparisons, verification scans, auditing, reporting, and future scalability while preserving the integrity of every security assessment.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Scan Sessions Entity |