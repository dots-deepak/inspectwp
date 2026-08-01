# InspectWP - Database Schema

**Project:** InspectWP  
**Document:** Database Schema  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team

---

# 1. Purpose

This document defines the physical database architecture for InspectWP.

It translates the logical business entities defined in the Data Model into a relational PostgreSQL schema that is secure, scalable, maintainable, and optimized for long-term growth.

This document establishes:

- Database architecture
- Table organization
- Naming conventions
- Primary and foreign key strategy
- Constraints
- Relationships
- Versioning
- Data integrity
- Performance guidelines

Detailed table definitions are documented separately.

---

# 2. Database Technology

| Component | Technology |
|------------|------------|
| Database | PostgreSQL 16+ |
| ORM | SQLAlchemy 2.x |
| Migration | Alembic |
| Driver | psycopg |
| Connection Pool | SQLAlchemy Engine |

---

# 3. Design Principles

The database must be:

- Fully normalized
- ACID compliant
- Secure by default
- Audit-friendly
- Immutable where required
- Optimized for reporting
- Optimized for historical analysis
- Easy to migrate
- Easy to scale

---

# 4. Database Architecture

```
                 PostgreSQL

        Users & Authentication
                  │
                  ▼
            Project Management
                  │
                  ▼
           Website Management
                  │
                  ▼
             Scan Management
                  │
      ┌───────────┴───────────┐
      ▼                       ▼
 Finding Storage         Report Engine
      │
      ▼
Knowledge Base References
```

---

# 5. Schema Organization

InspectWP initially uses a single PostgreSQL schema.

```
public
```

Future enterprise versions may introduce additional schemas such as:

```
audit

analytics

system
```

without affecting existing application logic.

---

# 6. Core Entities

Phase 1 database consists of the following primary entities:

- users
- profiles
- projects
- websites
- scan_sessions
- finding_instances
- security_checks
- knowledge_base
- reports

Future entities include:

- organizations
- teams
- subscriptions
- api_keys
- scheduled_scans
- notifications
- audit_logs

---

# 7. Entity Relationships

```
Users
 │
 ├──────────────┐
 ▼              ▼
Profiles     Projects
                │
                ▼
            Websites
                │
                ▼
         Scan Sessions
           │         │
           ▼         ▼
 Finding Instances  Reports
           │
           ▼
   Security Checks
           │
           ▼
   Knowledge Base
```

---

# 8. Naming Conventions

## Tables

Plural

Example

```
users

projects

scan_sessions
```

---

## Columns

snake_case

Example

```
created_at

updated_at

security_score
```

---

## Foreign Keys

```
user_id

website_id

scan_session_id
```

---

## Index Names

```
idx_users_email

idx_projects_owner

idx_findings_status
```

---

## Constraints

```
pk_users

fk_projects_user

uq_users_email

ck_security_score
```

---

# 9. Primary Key Strategy

Every table uses UUID.

Example

```
id UUID PRIMARY KEY
```

Reasons

- Secure identifiers
- Better APIs
- Easier replication
- Future distributed systems
- Prevent enumeration attacks

---

# 10. Timestamp Standards

Every table includes

```
created_at

updated_at
```

Rules

- UTC
- Timezone aware
- Backend generated
- Never client supplied

---

# 11. Audit Columns

Where appropriate

```
created_by

updated_by
```

Future enterprise editions may extend this with:

```
deleted_by

deleted_at
```

---

# 12. Soft Delete Policy

Allowed

- users
- projects
- websites

Not Allowed

- scan_sessions
- finding_instances
- reports
- security_checks
- knowledge_base

Historical security information must remain immutable.

---

# 13. Data Integrity

The database must enforce:

- Primary Keys
- Foreign Keys
- Unique Constraints
- Check Constraints
- NOT NULL where appropriate

Business rules should never rely solely on application logic.

---

# 14. Enum Strategy

PostgreSQL ENUM types should be used for controlled values.

Examples

Severity

```
critical

high

medium

low

info
```

Scan Status

```
pending

queued

running

completed

failed

cancelled
```

Finding Status

```
detected

acknowledged

in_progress

verification

resolved

closed
```

Confidence

```
high

medium

low
```

---

# 15. JSON Strategy

JSONB should only be used for semi-structured data.

Examples

- HTTP Headers
- SSL Details
- DNS Records
- Technology Detection
- Raw Scan Metadata
- AI Metadata

Avoid storing relational data inside JSON.

---

# 16. Immutable Data

The following records are immutable after creation:

- Scan Sessions
- Findings
- Reports
- Scan Artifacts

Historical data must never be overwritten.

New scans always create new records.

---

# 17. Knowledge Base Versioning

Findings reference:

```
knowledge_base_id

knowledge_base_version
```

This preserves historical report accuracy even if recommendations change later.

---

# 18. Cascade Strategy

Deleting users should never destroy historical scans immediately.

Recommended flow

```
User

↓

Archive

↓

Disable Login

↓

Retain Historical Data
```

Likewise

```
Website

↓

Archive

↓

Retain Scan History
```

---

# 19. Transaction Policy

Transactions are required for:

- User Registration
- Scan Completion
- Report Generation
- Finding Creation
- Verification Scan Updates

Failed transactions must roll back completely.

---

# 20. Indexing Strategy

Indexes should be created for:

Primary Keys

Foreign Keys

Unique Columns

Frequently searched fields

Frequently filtered fields

Frequently joined fields

Examples

- email
- website_id
- scan_status
- severity
- created_at

Composite indexes should be introduced based on production query analysis.

---

# 21. Performance Guidelines

Database should support:

Dashboard

<300ms

Website History

<500ms

Finding Queries

<500ms

Recent Scans

<300ms

Pagination should be mandatory for large datasets.

---

# 22. Data Retention

Historical scans are retained indefinitely unless explicitly removed according to future retention policies.

Knowledge Base entries remain versioned permanently.

Reports generated from historical scans should remain reproducible.

---

# 23. Backup Strategy

Production environment should support:

- Daily Backups
- Point-in-Time Recovery (PITR)
- Backup Verification
- Disaster Recovery Testing

Backup encryption is mandatory.

---

# 24. Security Standards

The database must enforce:

- Least privilege access
- SSL connections
- Parameterized queries
- Encrypted backups
- Secrets outside the database
- No plaintext passwords

Database credentials must never be committed to source control.

---

# 25. Migration Strategy

Schema changes must use Alembic.

Every migration must be:

- Version controlled
- Reversible where practical
- Reviewed
- Tested before deployment

Direct manual schema changes in production are prohibited.

---

# 26. Future Compatibility

The schema is designed to support:

- Organizations
- Teams
- Billing
- API Keys
- Scheduled Scans
- Notifications
- Deep Scanning
- WordPress Agent
- Enterprise Reporting

without requiring major redesign.

---

# 27. Related Documentation

Detailed definitions are maintained separately:

```
database/

├── users.md
├── profiles.md
├── projects.md
├── websites.md
├── scan_sessions.md
├── finding_instances.md
├── security_checks.md
├── knowledge_base.md
├── reports.md
└── relationships.md
```

---

# 28. Summary

The Database Schema defines the physical foundation of InspectWP.

It establishes consistent standards for data modeling, relationships, integrity, security, versioning, and scalability while remaining independent of individual table implementations.

This document serves as the architectural contract for all database development and guides SQLAlchemy models, Alembic migrations, repositories, and future schema evolution.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Database Schema |