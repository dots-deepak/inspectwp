# InspectWP - Profiles Entity

**Project:** InspectWP  
**Document:** Profiles Entity  
**Database Table:** `profiles`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team

---

# 1. Purpose

The `profiles` entity stores user-specific information that is separate from authentication and account ownership.

Separating profile information from the `users` table keeps authentication lightweight while allowing user preferences to evolve independently.

The Profile entity contains personalization settings, UI preferences, and notification preferences.

---

# 2. Responsibilities

The `profiles` entity is responsible for:

- User Profile Information
- Display Preferences
- Localization
- Notification Preferences
- Dashboard Preferences
- User Settings

It is **NOT** responsible for:

- Authentication
- Password Management
- Authorization
- Project Ownership
- Subscription Information

---

# 3. Relationships

```
User
 │
 │ 1 : 1
 ▼
Profile
```

Every user has exactly one profile.

A profile cannot exist without a user.

---

# 4. Business Attributes

## Identity

- Display Name
- First Name
- Last Name
- Avatar URL

---

## Localization

- Time Zone
- Language
- Date Format
- Time Format

---

## Dashboard Preferences

- Default Dashboard
- Default Project
- Default Website
- Preferred Scan View
- Default Report Format

---

## Notification Preferences

- Email Notifications
- Scan Completion Alerts
- Security Alert Notifications
- Weekly Summary
- Monthly Summary

---

## Appearance

- Theme
- Accent Color
- Table Density
- Sidebar State

---

## Accessibility

- High Contrast Mode
- Reduced Motion
- Font Scaling

---

# 5. Business Rules

Every user must have one profile.

Profiles are automatically created during user registration.

Deleting a user removes the associated profile.

Profile updates do not affect authentication.

Changing profile settings must never invalidate user sessions.

---

# 6. Validation Rules

Display Name

- Optional
- Maximum length defined by application
- HTML not allowed

---

Language

- Must be one of the supported languages

---

Time Zone

- Must be a valid IANA time zone

Example

```
Asia/Kolkata
```

---

Theme

Allowed values

- System
- Light
- Dark

---

Notification Preferences

Must contain valid boolean values.

---

# 7. Lifecycle

```
Profile Created
       │
       ▼
User Updates Preferences
       │
       ▼
Profile Maintained
```

Profiles remain active as long as the owning user account exists.

---

# 8. Ownership Rules

User owns Profile.

Profile cannot be transferred.

Profile cannot be shared.

Only the owning user (or administrators) may modify profile information.

---

# 9. Security

Profile information is considered personal data.

The system should:

- Validate all inputs
- Escape user-provided text
- Prevent HTML injection
- Prevent XSS attacks

Sensitive authentication data must never be stored here.

---

# 10. Privacy

The Profile entity should never store:

- Passwords
- Password Hashes
- JWT Tokens
- API Keys
- OAuth Tokens
- Session Information

Those belong to dedicated authentication components.

---

# 11. Default Values

New profiles should receive sensible defaults.

Examples

Theme

```
System
```

Language

```
English
```

Notification Preferences

```
Enabled
```

Dashboard

```
Overview
```

---

# 12. Index Strategy

Recommended indexes

- user_id (Unique)
- language
- timezone

Most profile lookups occur through the associated user.

---

# 13. API Usage

Used by:

- Profile Page
- Settings
- Dashboard
- Notification Settings
- Appearance Settings

---

# 14. Audit Events

Record profile changes for:

- Display Name
- Language
- Theme
- Notification Preferences
- Time Zone

Audit logs should include:

- User ID
- Timestamp
- Changed Fields

---

# 15. Future Extensions

Phase 2

- Team Preferences
- Organization Preferences
- White-label Branding
- Custom Dashboard Layouts

Phase 3

- Multi-profile Support
- Cross-device Preference Sync
- Advanced Notification Rules

No schema redesign should be required.

---

# 16. Related Entities

```
users
```

Parent entity.

---

```
projects
```

Owned indirectly through the user.

---

```
reports
```

Display preferences may influence report generation.

---

# 17. Summary

The `profiles` entity stores personalization and user preferences while keeping authentication concerns isolated in the `users` entity.

This separation improves maintainability, scalability, and security by ensuring identity management and personalization evolve independently.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Profiles Entity |