# InspectWP - Websites Entity

**Project:** InspectWP  
**Document:** Websites Entity  
**Database Table:** `websites`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team

---

# 1. Purpose

The `websites` entity represents a single website monitored by InspectWP.

A website is the primary security asset within the platform. Every security scan, finding, report, and security score originates from a website.

Each website belongs to one project and can have multiple scan sessions throughout its lifecycle.

---

# 2. Responsibilities

The `websites` entity is responsible for:

- Website Registration
- Domain Information
- Verification Status
- Scan Configuration
- Website Metadata
- Security Overview

It is **NOT** responsible for:

- Running Security Scans
- Storing Findings
- Report Generation
- Authentication
- Knowledge Base Management

---

# 3. Relationships

```
Project
   │
   │ 1 : N
   ▼
Websites
   │
   │ 1 : N
   ▼
Scan Sessions
```

Each website belongs to one project.

Each website can have many scan sessions.

---

# 4. Business Attributes

## Identity

- Website Name
- Primary URL
- Display URL
- Slug

---

## Ownership

- Project
- Owner (Inherited from Project)

---

## Verification

- Verification Status
- Verification Method
- Verification Date

---

## Website Information

- Domain
- Root URL
- Platform
- CMS
- Hosting Provider (Detected)
- IP Address (Latest)
- Country (Detected)

---

## Current Security Overview

Calculated values

- Latest Security Score
- Latest Scan Date
- Open Findings
- Critical Findings
- High Findings
- Medium Findings
- Low Findings

These values should be derived from the latest completed scan rather than maintained manually.

---

## Scan Configuration

- Auto Scan Enabled
- Default Scan Type
- Scan Frequency (Future)
- Monitoring Enabled (Future)

---

## Status

- Pending Verification
- Verified
- Active
- Archived

---

# 5. Business Rules

A website must belong to exactly one project.

A project may contain multiple websites.

The same URL cannot exist twice for the same user.

Different users may monitor the same public website.

Only verified websites may be scanned in production.

Historical scans remain available even if a website is archived.

A website must always have a valid URL.

---

# 6. Validation Rules

Website Name

- Required
- Maximum application-defined length

---

Primary URL

- Required
- Valid HTTP or HTTPS URL
- Publicly accessible domain
- Normalized before storage

Examples

Valid

```
https://example.com
```

```
https://www.example.com
```

Invalid

```
ftp://example.com
```

```
localhost
```

```
127.0.0.1
```

---

Domain

Automatically extracted from the normalized URL.

---

Slug

- Auto-generated
- URL-safe
- Unique within the project

---

# 7. Verification Strategy

Supported verification methods

### Phase 1

- HTML Meta Tag
- Verification File

### Future

- DNS TXT Record
- WordPress Plugin
- Authenticated API

Verification confirms ownership before production scanning.

---

# 8. Lifecycle

```
Website Added
      │
      ▼
Verification Pending
      │
      ▼
Verified
      │
      ▼
Security Scans
      │
      ▼
Archived
```

Archived websites retain all historical security information.

---

# 9. Ownership Rules

Users own Projects.

Projects own Websites.

Ownership is inherited.

A website cannot be reassigned directly between users.

Future team features may grant shared access without changing ownership.

---

# 10. Security

The system must validate:

- URL Format
- Domain
- Protocol

The system must reject:

- Localhost
- Private IP addresses
- Loopback addresses
- Unsupported protocols

Input must be sanitized to prevent injection attacks.

---

# 11. Soft Delete Policy

Supported.

Recommended lifecycle

```
Active
   │
   ▼
Archived
   │
   ▼
Soft Deleted
```

Historical scans remain preserved.

---

# 12. Index Strategy

Recommended indexes

- project_id
- normalized_domain
- verification_status
- status
- created_at

Unique composite index

```
(project_id, normalized_domain)
```

Optional future index

```
(owner_id, normalized_domain)
```

for faster ownership lookups.

---

# 13. API Usage

Primary endpoints

```
GET    /websites

POST   /websites

GET    /websites/{id}

PUT    /websites/{id}

DELETE /websites/{id}
```

Additional endpoints

```
POST /websites/{id}/verify

POST /websites/{id}/scan

POST /websites/{id}/verify-scan

GET  /websites/{id}/history

GET  /websites/{id}/findings

GET  /websites/{id}/reports
```

---

# 14. Dashboard Usage

Website cards display

- Website Name
- Domain
- Current Security Score
- Last Scan
- Open Findings
- Critical Findings
- Latest Scan Status
- Verification Status

The website serves as the primary navigation point into scan history and findings.

---

# 15. Audit Events

Record the following events

- Website Added
- Website Verified
- Website Updated
- Website Archived
- Website Restored
- Website Deleted
- Scan Started
- Scan Completed

Each audit event should include

- User ID
- Project ID
- Website ID
- Timestamp
- Action
- Metadata

---

# 16. Future Extensions

Phase 2

- Scheduled Scans
- Continuous Monitoring
- Multiple Verification Methods
- Team Access
- Website Tags
- Website Labels

Phase 3

- Production / Staging Relationships
- Website Groups
- Environment Tracking
- Health Monitoring
- SSL Expiration Monitoring
- DNS Monitoring

Phase 4

- WordPress Plugin Agent
- Authenticated Scanning
- Plugin Inventory
- Theme Inventory
- Configuration Synchronization

No redesign of the core entity should be required.

---

# 17. Related Entities

```
projects
```

Parent entity.

---

```
scan_sessions
```

Child entity.

---

```
finding_instances
```

Accessible through Scan Sessions.

---

```
reports
```

Generated from completed Scan Sessions.

---

# 18. Performance Considerations

Frequently accessed values such as:

- Latest Security Score
- Last Scan Date
- Latest Scan Status

should be cached or maintained using background workers instead of recalculating on every dashboard request.

Dashboard queries should avoid joining the entire scan history.

Historical scan data should be paginated.

---

# 19. Summary

The `websites` entity is the core security asset within InspectWP.

It represents the websites users monitor, provides ownership and verification boundaries, and serves as the parent entity for scan sessions, findings, and reports.

Its design supports both the passive scanning architecture of Phase 1 and future enhancements such as continuous monitoring, authenticated scanning, and WordPress agent integration without requiring structural changes.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Websites Entity |