# InspectWP - Security Knowledge Base (SKB)

**Project:** InspectWP
**Document:** Security Knowledge Base
**Version:** 1.0
**Status:** Draft
**Owner:** Deepak

---

# 1. Purpose

The Security Knowledge Base (SKB) is the intelligence layer of InspectWP.

It acts as the single source of truth for every security finding.

The scanner only detects security issues.

The Knowledge Base explains:

- What the issue is
- Why it matters
- How attackers abuse it
- Risk level
- OWASP mapping
- CWE mapping
- CVSS score
- Remediation
- Hosting-specific fixes
- Verification steps
- References

No recommendation should be hardcoded inside scanner modules.

---

# 2. Why This Exists

Without a Knowledge Base:

```
Scanner

↓

Missing HSTS

↓

Hardcoded Description

↓

Hardcoded Recommendation
```

This creates duplicated code and makes updates difficult.

Instead:

```
Scanner

↓

Issue ID

↓

Knowledge Base

↓

Everything Else
```

This architecture allows:

- Better maintainability
- Easier updates
- Versioning
- AI integration
- Localization
- Premium content
- Future API access

---

# 3. Knowledge Base Structure

Every issue has one record.

Example

```
KB-0001

Missing HSTS Header
```

Scanner modules only return

```
Issue ID

Evidence

Detected Value
```

Everything else comes from the Knowledge Base.

---

# 4. Security Check Structure

Each security check contains:

## Basic Information

- Unique ID
- Slug
- Title
- Short Description
- Long Description

---

## Classification

- Category
- Severity
- CVSS Score
- OWASP Category
- CWE ID
- CAPEC (Future)

---

## Technical Details

- Detection Logic Version
- Detection Method
- Detection Confidence
- False Positive Notes

---

## Business Impact

Examples

- Session Hijacking
- Information Disclosure
- Clickjacking
- Credential Theft
- Data Exposure

---

## Technical Impact

Explain

- How attackers exploit it
- What data is exposed
- Which components are affected

---

## Evidence

Evidence template.

Example

```
Header

Strict-Transport-Security

Not Found
```

---

## Recommendations

Every recommendation should include

### Summary

One sentence.

### Detailed Explanation

Technical explanation.

### Best Practice

Industry recommendation.

---

# 5. Fix Guides

Every issue should have multiple fix guides.

Supported environments

- Apache
- Nginx
- LiteSpeed
- IIS
- Cloudflare
- WP Engine
- Kinsta
- Hostinger
- SiteGround
- cPanel
- Plesk

Example

```
Apache

↓

.htaccess

↓

Configuration

↓

Verification
```

---

# 6. Verification Steps

Every issue includes

How users verify the fix.

Example

```
Add HSTS

↓

Save

↓

Click Verify

↓

Scanner checks only HSTS

↓

Issue Resolved
```

---

# 7. Estimated Fix Time

Examples

```
2 Minutes

10 Minutes

30 Minutes

1 Hour
```

---

# 8. Difficulty

Values

Easy

Medium

Advanced

Expert

---

# 9. Required Skills

Examples

- WordPress Admin
- Hosting Panel
- SSH
- DNS
- Apache
- Nginx
- Cloudflare

---

# 10. References

Support

Official Documentation

OWASP

Mozilla

WordPress.org

RFC

Vendor Documentation

Never rely on unofficial blogs when an official reference exists.

---

# 11. AI Context

The Knowledge Base should provide structured context to AI.

Example

```
Issue

↓

Description

↓

Evidence

↓

Impact

↓

Fix

↓

Verification

↓

AI
```

This improves AI accuracy.

---

# 12. Versioning

Every security check has

```
Version

1.0

↓

1.1

↓

1.2
```

If recommendations change, previous scan reports remain linked to the version used at scan time.

---

# 13. Multi-language Support (Future)

Knowledge Base should support

English

↓

Spanish

↓

French

↓

German

↓

Japanese

↓

Hindi

without redesign.

---

# 14. Search

Users should be able to search

Example

```
HSTS

↓

Missing Header

↓

Security Headers

↓

Clickjacking

↓

CWE-693
```

---

# 15. Tags

Examples

```
Headers

SSL

Authentication

Cookies

WordPress

Server

DNS

Email

Caching

Cloudflare
```

---

# 16. Related Checks

Example

```
Missing HSTS

↓

Related

Missing CSP

↓

Missing XFO

↓

Missing XCTO
```

This helps users improve overall security.

---

# 17. Future Enhancements

The Knowledge Base should support

- Screenshots
- Video tutorials
- Interactive fix wizard
- AI conversations
- Code snippets
- Auto-generated hosting configs
- Community notes
- Version history

---

# 18. Example Knowledge Base Entry

ID

KB-0001

Title

Missing HSTS Header

Category

Security Headers

Severity

Medium

CVSS

5.3

OWASP

Security Misconfiguration

CWE

CWE-693

Detection

Strict-Transport-Security header not present.

Business Impact

Users may be vulnerable to protocol downgrade attacks.

Technical Impact

Browsers may connect over insecure HTTP.

Recommendation

Enable HSTS with an appropriate max-age.

Fix Time

5 Minutes

Difficulty

Easy

Required Skills

Hosting Panel

Verification

Run Header Verification

---

# 19. Database Design

Instead of storing recommendations in findings.

```
security_checks

id

slug

title

severity

category

description

owasp

cwe

cvss

recommendation

verification

difficulty

fix_time
```

```
finding_instances

id

scan_id

security_check_id

status

evidence

detected_value
```

This minimizes duplicated data.

---

# 20. Principles

The Knowledge Base should be

- Accurate
- Versioned
- Searchable
- Modular
- Reusable
- AI Friendly
- Extensible
- Evidence Driven

---

# Version History

| Version | Date | Description |
|----------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Knowledge Base |