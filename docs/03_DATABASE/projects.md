# InspectWP - Projects Entity

**Project:** InspectWP  
**Document:** Projects Entity  
**Database Table:** `projects`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team

---

# 1. Purpose

The `projects` entity provides a logical container for one or more websites owned by a user.

Projects allow users to organize websites based on clients, business units, environments, or personal categories without affecting scan functionality.

The Project entity is the primary organizational layer within InspectWP.

---

# 2. Responsibilities

The `projects` entity is responsible for:

- Organizing Websites
- Website Ownership
- Project Metadata
- Project Status
- Project-Level Statistics

It is **NOT** responsible for:

- Running Scans
- Storing Findings
- Managing Reports
- Authentication
- Knowledge Base Information

---

# 3. Relationships

```
User
 │
 │ 1 : N
 ▼
Projects
 │
 │ 1 : N
 ▼
Websites
```

Each project belongs to exactly one user.

A project can contain multiple websites.

A website belongs to one project.

---

# 4. Business Attributes

## Identity

- Project Name
- Description
- Slug

---

## Ownership

- Owner
- Created Date
- Updated Date

---

## Status

- Active
- Archived

---

## Statistics

Calculated values only

- Website Count
- Total Scan Count
- Open Findings
- Last Scan Date
- Average Security Score

These values should be computed or cached rather than manually maintained whenever possible.

---

# 5. Business Rules

A project must belong to one user.

Project names must be unique per user.

Different users may use the same project name.

A project may exist without websites.

A website cannot exist without a project.

Archived projects cannot accept new websites until restored.

Deleting a project must not immediately delete historical scan data.

---

# 6. Validation Rules

Project Name

- Required
- Trim leading/trailing whitespace
- Maximum length defined by application
- Unique per user

Description

- Optional
- Plain text or sanitized markdown
- HTML not permitted

Slug

- Auto-generated
- URL-safe
- Unique per user

---

# 7. Lifecycle

```
Project Created
        │
        ▼
 Websites Added
        │
        ▼
 Security Scans
        │
        ▼
 Archived
```

Projects may be restored after being archived.

---

# 8. Ownership Rules

Projects are owned by a single user.

Ownership cannot be shared in Phase 1.

Future team support will extend permissions without changing ownership.

Only the project owner may:

- Edit Project
- Archive Project
- Delete Project
- Add Websites
- Remove Websites

---

# 9. Security

Project names and descriptions must be:

- Input validated
- Length validated
- HTML escaped
- Protected against XSS

Authorization checks are required before:

- Viewing
- Editing
- Deleting
- Archiving

---

# 10. Soft Delete Policy

Projects support soft deletion.

Recommended lifecycle:

```
Active
   │
   ▼
Archived
   │
   ▼
Soft Deleted
```

Historical scan data remains available unless permanently removed by an administrator.

---

# 11. Index Strategy

Recommended indexes:

- owner_id
- slug
- status
- created_at

Unique composite index:

```
(owner_id, slug)
```

or

```
(owner_id, project_name)
```

depending on implementation.

---

# 12. API Usage

Primary endpoints:

```
GET    /projects

POST   /projects

GET    /projects/{id}

PUT    /projects/{id}

DELETE /projects/{id}
```

Additional endpoints:

```
GET /projects/{id}/websites

GET /projects/{id}/summary

GET /projects/{id}/statistics
```

---

# 13. Dashboard Usage

Projects are used to display:

- Website Count
- Security Overview
- Scan Activity
- Recent Findings
- Risk Summary
- Security Score Trends

Projects act as the top-level dashboard grouping.

---

# 14. Audit Events

Record the following events:

- Project Created
- Project Updated
- Project Archived
- Project Restored
- Project Deleted
- Website Added
- Website Removed

Each audit event should include:

- User ID
- Project ID
- Timestamp
- Action
- Changed Fields

---

# 15. Future Extensions

Phase 2

- Teams
- Shared Projects
- Project Invitations
- Project Roles
- White-label Branding

Phase 3

- Organizations
- Departments
- Client Portals
- Multi-tenant Access Control

The schema should support these features without redesigning the core ownership model.

---

# 16. Related Entities

```
users
```

Owns Projects.

---

```
websites
```

Contained within Projects.

---

```
scan_sessions
```

Accessible through Websites.

---

```
reports
```

Aggregated from Website scan history.

---

# 17. Performance Considerations

Projects should avoid storing derived values permanently.

Metrics such as:

- Total Findings
- Security Score
- Last Scan

should be calculated using optimized queries or refreshed through background jobs when necessary.

Pagination should be supported for users with large numbers of projects.

---

# 18. Summary

The `projects` entity is the organizational foundation of InspectWP.

It groups websites into meaningful collections, provides project-level reporting and dashboards, and serves as the ownership boundary between users and their monitored websites.

Its design supports future collaboration features while keeping Phase 1 simple, secure, and scalable.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Projects Entity |