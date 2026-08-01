# InspectWP - Users Entity

**Project:** InspectWP
**Document:** Users Entity
**Database Table:** users
**Version:** 1.0
**Status:** Approved

---

# 1. Purpose

The `users` entity represents an authenticated account within InspectWP.

A user owns projects, websites, scan history, reports, preferences, and future subscriptions.

This entity is the root of ownership throughout the application.

---

# 2. Responsibilities

The users entity is responsible for:

- Authentication
- Identity
- Ownership
- Account Status
- Subscription Reference
- User Preferences Reference

It is NOT responsible for:

- Scan Data
- Reports
- Findings
- Knowledge Base

---

# 3. Relationships

```

User

├── Profile (1:1)

├── Projects (1:N)

└── API Keys (Future)

```

---

# 4. Attributes

## Identity

- UUID
- Email
- Display Name
- Avatar

---

## Authentication

- Password Hash
- Email Verification
- Last Login
- Login Count

---

## Account

- Status
- Created Date
- Updated Date

---

## Preferences

Reference Profile entity.

---

## Subscription

Reserved for Phase 2.

---

# 5. Business Rules

Email must be unique.

A deleted user cannot authenticate.

A user cannot own another user.

Users always authenticate before scanning.

---

# 6. Validation Rules

Email

- Required
- RFC compliant
- Lowercase

Password

- Minimum length
- Strong password policy

Display Name

- Optional
- Maximum length

---

# 7. Lifecycle

```

Registered

↓

Email Verification

↓

Active

↓

Suspended

↓

Archived

```

---

# 8. Ownership Rules

Users own:

- Projects

Projects own:

- Websites

Users never directly own scan sessions.

Ownership is inherited.

---

# 9. Security

Passwords are never stored.

Only password hashes.

Sessions are handled by JWT.

Email verification required before production usage.

---

# 10. Index Strategy

Unique

- Email

Standard

- Status

- Created Date

---

# 11. API Usage

Used by:

- Login
- Register
- Profile
- Dashboard

---

# 12. Audit

Track:

- Registration
- Login
- Password Reset
- Email Verification

---

# 13. Future Extensions

Phase 2

- MFA
- OAuth
- Teams
- Organizations
- SSO

No redesign required.

---

# 14. Summary

The users entity is the ownership root of InspectWP.

It manages authentication and identity while delegating preferences, projects, and future features to dedicated entities.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Users Entity |