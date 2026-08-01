# InspectWP - Entity Relationships

**Project:** InspectWP  
**Document:** Entity Relationships  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Architecture Team

---

# 1. Purpose

This document defines the relationships between all core database entities within InspectWP.

The relationship model follows a hierarchical ownership structure designed to provide:

- Clear ownership boundaries
- Historical data preservation
- Scalable architecture
- Immutable scan history
- Future enterprise expansion

The database is intentionally normalized to separate ownership, scanning, detection, documentation, and reporting responsibilities.

---

# 2. High-Level Entity Relationship Diagram

```text
                         +----------------+
                         |     Users      |
                         +----------------+
                                │
                            1 : 1
                                │
                                ▼
                         +----------------+
                         |    Profiles    |
                         +----------------+

                                │
                            1 : N
                                │
                                ▼
                         +----------------+
                         |    Projects    |
                         +----------------+
                                │
                            1 : N
                                │
                                ▼
                         +----------------+
                         |    Websites    |
                         +----------------+
                                │
                            1 : N
                                │
                                ▼
                      +----------------------+
                      |    Scan Sessions     |
                      +----------------------+
                         │      │        │
              1:N        │      │1:N     │1:N
                         ▼      ▼        ▼
                +---------------+   +-----------+
                | Finding        |   | Reports   |
                | Instances      |   +-----------+
                +---------------+
                         │
                  N : 1  │
                         ▼
                +------------------+
                | Security Checks  |
                +------------------+
                         │
                    1 : 1
                         ▼
                +------------------+
                | Knowledge Base   |
                +------------------+
```

---

# 3. Relationship Summary

| Parent | Child | Relationship |
|----------|--------|-------------|
| Users | Profiles | 1 : 1 |
| Users | Projects | 1 : N |
| Projects | Websites | 1 : N |
| Websites | Scan Sessions | 1 : N |
| Scan Sessions | Finding Instances | 1 : N |
| Scan Sessions | Reports | 1 : N |
| Security Checks | Finding Instances | 1 : N |
| Security Checks | Knowledge Base | 1 : 1 |

---

# 4. Users → Profiles

Relationship

```
1 : 1
```

Every user has one profile.

Every profile belongs to one user.

The profile stores preferences and personal settings.

Example

```
John

↓

Profile
```

---

# 5. Users → Projects

Relationship

```
1 : N
```

A user may create multiple projects.

Each project belongs to exactly one user.

Example

```
John

├── Client A

├── Client B

└── Personal Websites
```

---

# 6. Projects → Websites

Relationship

```
1 : N
```

A project contains one or more websites.

Each website belongs to one project.

Example

```
Client A

├── example.com

├── api.example.com

└── blog.example.com
```

---

# 7. Websites → Scan Sessions

Relationship

```
1 : N
```

Every website may have unlimited scan sessions.

Each scan session represents one immutable execution of the scanner.

Example

```
example.com

├── Scan #1

├── Scan #2

├── Scan #3

└── Verification Scan
```

---

# 8. Scan Sessions → Finding Instances

Relationship

```
1 : N
```

A completed scan produces zero or more findings.

Every finding belongs to one scan session.

Example

```
Scan #25

├── Missing HSTS

├── Missing CSP

├── XML-RPC Enabled

└── Directory Listing Enabled
```

---

# 9. Scan Sessions → Reports

Relationship

```
1 : N
```

A completed scan may generate multiple report formats.

Example

```
Scan #25

├── HTML Report

├── PDF Report

└── JSON Report
```

---

# 10. Security Checks → Finding Instances

Relationship

```
1 : N
```

A security rule may detect findings across thousands of websites.

Example

```
HDR-001

↓

Missing HSTS

↓

10,000 Finding Instances
```

The rule is reusable.

The findings are unique.

---

# 11. Security Checks → Knowledge Base

Relationship

```
1 : 1
```

Each rule has one primary Knowledge Base article.

Example

```
HDR-001

↓

KB-HDR-001
```

The Knowledge Base may have multiple versions.

Historical findings reference the version used during detection.

---

# 12. Complete Ownership Hierarchy

```text
User

↓

Project

↓

Website

↓

Scan Session

↓

Finding Instance
```

Ownership always flows downward.

Permissions are inherited.

---

# 13. Data Flow

The scanner operates in the following sequence.

```text
Website

↓

Create Scan Session

↓

Execute Security Checks

↓

Generate Findings

↓

Reference Knowledge Base

↓

Generate Reports

↓

Display Dashboard
```

---

# 14. Entity Dependencies

| Entity | Depends On |
|----------|------------|
| Profiles | Users |
| Projects | Users |
| Websites | Projects |
| Scan Sessions | Websites |
| Finding Instances | Scan Sessions, Security Checks |
| Reports | Scan Sessions |
| Knowledge Base | Security Checks |

---

# 15. Cascade Rules

Recommended behavior

## Users

Deleting a user should soft delete:

- Profile
- Projects

---

## Projects

Deleting a project should archive:

- Websites

Historical scan data should remain intact.

---

## Websites

Deleting a website should never remove:

- Scan Sessions
- Findings
- Reports

The website becomes archived.

---

## Scan Sessions

Completed scans are immutable.

Never cascade delete:

- Findings
- Reports

---

## Security Checks

Rules should never be physically deleted.

Use

```
Deprecated
```

or

```
Disabled
```

instead.

---

## Knowledge Base

Knowledge Base articles are versioned.

Older versions should remain available for historical findings.

---

# 16. Foreign Key Overview

| Table | Foreign Key |
|---------|------------|
| profiles | user_id |
| projects | user_id |
| websites | project_id |
| scan_sessions | website_id |
| finding_instances | scan_session_id |
| finding_instances | security_check_id |
| finding_instances | knowledge_base_id |
| reports | scan_session_id |
| knowledge_base | security_check_id |

---

# 17. Entity Cardinality

```text
Users
    │
    ├────── 1 Profile

    └────── N Projects

Projects
    └────── N Websites

Websites
    └────── N Scan Sessions

Scan Sessions
    ├────── N Findings
    └────── N Reports

Security Checks
    ├────── N Findings
    └────── 1 Knowledge Base
```

---

# 18. Historical Integrity

InspectWP is designed around immutable historical records.

This means:

- Scan Sessions are never modified after completion.
- Findings preserve the exact evidence collected.
- Reports preserve the scan state at generation time.
- Knowledge Base entries are versioned.
- Security Check versions are stored with findings.

This guarantees reproducible security assessments and accurate historical reporting.

---

# 19. Future Relationships

The relationship model supports future expansion without breaking existing data.

## Phase 2

- Teams → Projects
- Project Members
- Scheduled Scans
- Notifications

## Phase 3

- Organizations
- Departments
- Compliance Frameworks
- Asset Groups

## Phase 4

- WordPress Agents
- Continuous Monitoring
- Threat Intelligence
- Plugin Inventory
- Theme Inventory

These entities can be introduced using foreign keys without redesigning the existing ownership hierarchy.

---

# 20. Design Principles

The InspectWP relationship model follows these principles:

- Ownership flows from **User → Project → Website**.
- Scanning is isolated within **Scan Sessions**.
- Findings are immutable evidence records.
- Security rules are independent of scan results.
- Knowledge Base content is independent of detection logic.
- Reports are generated artifacts and never modify scan data.
- Historical accuracy takes precedence over convenience.

---

# 21. Summary

The InspectWP data model is organized around a clear ownership hierarchy and immutable security records.

The relationships ensure that:

- Users organize websites through projects.
- Websites accumulate a complete history of scan sessions.
- Each scan produces immutable findings and reports.
- Findings are linked to reusable security rules and versioned Knowledge Base articles.
- Historical data remains accurate even as scanner rules and documentation evolve.

This architecture provides a scalable foundation for future enterprise capabilities while maintaining simplicity, auditability, and long-term maintainability.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Entity Relationships document |