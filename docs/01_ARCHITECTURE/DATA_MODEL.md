# InspectWP - Data Model

**Project:** InspectWP  
**Document:** Data Model  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team

---

# 1. Purpose

This document defines the logical business entities used throughout InspectWP.

It is independent of PostgreSQL, SQLAlchemy, or any storage technology.

The objective is to identify:

- Core business objects
- Relationships
- Ownership
- Lifecycle
- Cardinality
- Business rules

The Database Schema document will implement this model.

---

# 2. Core Domain Model

```
User
 │
 ├──────────────┐
 │              │
 ▼              ▼
Project      Profile
 │
 ▼
Website
 │
 ▼
Scan Session
 │
 ├──────────────┐
 ▼              ▼
Finding      Scan Artifact
 │              │
 ▼              ▼
Knowledge Base  Report
```

---

# 3. Primary Entities

InspectWP consists of the following primary entities:

- User
- Profile
- Project
- Website
- Scan Session
- Finding
- Security Check
- Knowledge Base Entry
- Scan Artifact
- Report

Each entity has a single responsibility.

---

# 4. User

Represents an authenticated account.

Responsibilities

- Authentication
- Ownership
- Subscription
- Preferences

Relationships

```
One User

↓

Many Projects
```

---

# 5. Profile

Stores user-specific settings.

Examples

- Display Name
- Timezone
- Language
- Notification Preferences

One-to-One

```
User

↓

Profile
```

---

# 6. Project

A logical container.

Examples

Agency

```
Client A
```

Company

```
Production
```

Personal

```
My Blog
```

One Project

↓

Many Websites

---

# 7. Website

Represents one website.

Attributes

- URL
- Name
- Platform
- Status
- Created Date

Relationships

```
Website

↓

Many Scan Sessions
```

---

# 8. Scan Session

Represents one execution of the scanner.

Examples

```
31 July 2026
```

```
Rescan
```

```
Verification Scan
```

Each scan is immutable.

Never edit historical scans.

---

# 9. Finding

Represents one detected issue.

Contains

- Rule ID
- Evidence
- Detected Value
- Confidence
- Status

Never store:

- Description
- Recommendation

Those belong to the Knowledge Base.

---

# 10. Security Check

Represents a scanner rule.

Examples

```
missing_hsts
```

```
xmlrpc_enabled
```

```
directory_listing
```

Responsibilities

- Rule Metadata
- Severity
- Category

No scan-specific data is stored here.

---

# 11. Knowledge Base Entry

Represents the explanation of a security issue.

Contains

- Description
- Impact
- Fix
- Verification
- References
- OWASP
- CWE
- CVSS

One Security Check

↓

One Knowledge Base Entry

---

# 12. Scan Artifact

Represents the complete output of a scan.

Contains

- Metadata
- HTTP Information
- SSL Information
- DNS Information
- Findings
- Score
- AI Summary Reference

Acts as the canonical scan snapshot.

---

# 13. Report

Represents generated reports.

Supported Types

- Dashboard
- HTML
- PDF

Reports are generated from the Scan Artifact.

---

# 14. Relationships

```
User

↓

Project

↓

Website

↓

Scan Session

↓

Finding

↓

Knowledge Base
```

---

# 15. Entity Cardinality

| Parent | Child | Relationship |
|---------|-------|--------------|
| User | Project | One-to-Many |
| User | Profile | One-to-One |
| Project | Website | One-to-Many |
| Website | Scan Session | One-to-Many |
| Scan Session | Finding | One-to-Many |
| Scan Session | Report | One-to-Many |
| Security Check | Knowledge Base | One-to-One |
| Security Check | Finding | One-to-Many |

---

# 16. Entity Lifecycle

## Website

```
Created

↓

Verified

↓

Scanned

↓

Archived
```

---

## Scan

```
Created

↓

Queued

↓

Running

↓

Completed

↓

Archived
```

---

## Finding

```
Detected

↓

Open

↓

In Progress

↓

Verification

↓

Resolved

↓

Closed
```

---

# 17. Ownership Rules

Users own Projects.

Projects own Websites.

Websites own Scan Sessions.

Scan Sessions own Findings.

Findings reference Security Checks.

Security Checks reference Knowledge Base Entries.

Reports belong to Scan Sessions.

---

# 18. Business Rules

### Rule 1

A Scan Session can never exist without a Website.

---

### Rule 2

A Finding can never exist without a Scan Session.

---

### Rule 3

A Security Check can exist before it is ever detected.

---

### Rule 4

Knowledge Base entries are versioned independently.

---

### Rule 5

Historical scan results are immutable.

---

### Rule 6

A Report is always generated from a completed Scan Session.

---

# 19. State Transitions

## Scan

```
Pending

↓

Queued

↓

Running

↓

Completed

↓

Failed
```

---

## Finding

```
Detected

↓

Verified

↓

Resolved

↓

Closed
```

---

# 20. Aggregate Boundaries

Aggregate Root

User

Contains

- Profile
- Projects

---

Aggregate Root

Project

Contains

- Websites

---

Aggregate Root

Website

Contains

- Scan Sessions

---

Aggregate Root

Scan Session

Contains

- Findings
- Reports
- Scan Artifact

---

# 21. Future Entities (Phase 2)

Reserved entities

- Team
- Organization
- Billing
- Subscription
- Scheduled Scan
- Notification
- Deep Scan
- WordPress Agent
- API Key
- Audit Log

These are intentionally excluded from Phase 1 but the model supports adding them later.

---

# 22. Domain Events

Important events

- User Registered
- Website Added
- Scan Started
- Scan Completed
- Finding Detected
- Report Generated
- Verification Completed

These events may later drive notifications, automation, and integrations.

---

# 23. Summary

The Data Model defines the logical structure of InspectWP.

It establishes the business entities, relationships, ownership, and lifecycle that every implementation must follow.

The physical PostgreSQL schema will be derived directly from this model.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Data Model |