# InspectWP - Product Requirements Document (PRD)

**Project:** InspectWP  
**Document:** Product Requirements Document (PRD)  
**Version:** 1.0  
**Status:** Draft  
**Owner:** Deepak  
**Last Updated:** 31 July 2026

---

# 1. Introduction

InspectWP is a SaaS-based WordPress Security Audit Platform that performs passive security assessments using only a publicly accessible website URL.

The platform identifies security weaknesses, prioritizes risks, and provides actionable remediation guidance through a clean, professional dashboard and downloadable reports.

The MVP focuses exclusively on passive scanning. No WordPress plugin installation is required.

---

# 2. Problem Statement

Most existing security scanners suffer from one or more of the following problems:

- Reports are overly technical.
- Users don't know how to fix findings.
- Reports are cluttered and difficult to navigate.
- Generic scanners don't understand WordPress.
- Results are not prioritized.
- Little or no guidance is provided.

InspectWP aims to solve these problems.

---

# 3. Goals

Primary Goals

- Scan WordPress websites using only a URL.
- Detect common security issues.
- Explain every finding clearly.
- Provide step-by-step remediation.
- Generate professional reports.
- Deliver an excellent user experience.

Business Goals

- Build a commercial SaaS product.
- Support subscription plans.
- Support agencies managing multiple websites.
- Scale to enterprise customers.

---

# 4. Non Goals (MVP)

The MVP will NOT include:

- Active exploitation
- Malware removal
- Login brute force
- SQL Injection attacks
- XSS exploitation
- File upload testing
- Authenticated scanning
- WordPress plugin installation
- Automatic security patching

These features may be considered in future phases.

---

# 5. Target Audience

Primary

- WordPress Developers
- Freelancers
- Digital Agencies

Secondary

- WooCommerce Store Owners
- Bloggers
- Website Owners

Future

- Hosting Providers
- Enterprise Organizations
- Security Consultants

---

# 6. User Roles

### Guest

Can

- Visit landing page
- View product features
- Register
- Login

Cannot

- Run scans
- View reports
- Export reports

---

### Free User

Can

- Scan limited websites
- View dashboard
- View findings
- View remediation
- Download basic report

Limitations

- Monthly scan limit
- Limited scan history
- Limited report customization

---

### Premium User

Can

- Unlimited scans
- Scheduled scans (Future)
- White-label reports (Future)
- Priority queue
- Advanced reporting
- Multiple projects
- Team access (Future)

---

### Administrator

Can

- Manage users
- Manage subscriptions
- Manage scan rules
- View analytics
- Monitor jobs
- Configure AI providers
- Configure system settings

---

# 7. Functional Requirements

## Authentication

- User Registration
- User Login
- JWT Authentication
- Password Reset
- Email Verification
- Profile Management

---

## Dashboard

- Security Score
- Recent Scans
- Scan History
- Security Trend
- Critical Findings
- Scan Statistics

---

## Website Scan

Input

Website URL

Output

Complete security assessment

Features

- Scan Queue
- Background Processing
- Progress Indicator
- Scan Status
- Scan Logs

---

## Findings

Every finding must include

- Title
- Severity
- Description
- Evidence
- Risk
- Recommendation
- Technical Details
- References
- Verification Steps

---

## Reports

Generate

- Dashboard Report
- PDF Report
- JSON Export

---

## AI Assistant

Provide

- Plain English explanation
- Technical explanation
- Fix recommendation
- Hosting-specific guidance
- Best practices

AI should never determine whether an issue exists.

AI only explains verified findings.

---

# 8. Security Categories

The scanner should support:

- Security Headers
- SSL/TLS
- HTTP Configuration
- Cookie Security
- WordPress Detection
- WordPress Version
- Theme Detection
- Plugin Detection
- XML-RPC
- REST API
- Robots.txt
- Sitemap
- User Enumeration
- Directory Listing
- Backup Files
- Debug Information
- Readme Exposure
- Login Security
- Server Fingerprinting
- DNS
- Email Security
- WAF Detection
- Hosting Detection
- CDN Detection
- Cache Detection

Additional categories can be added through the modular scanner architecture.

---

# 9. Risk Levels

Critical

Immediate action required.

High

Should be resolved as soon as possible.

Medium

Security improvement recommended.

Low

Minor improvement.

Informational

No immediate risk.

Passed

No issue detected.

---

# 10. Scan Workflow

User enters URL

↓

Validation

↓

Queue Scan

↓

Scanner Engine

↓

Detection Rules

↓

Evidence Collection

↓

Risk Scoring

↓

Recommendations

↓

AI Explanation

↓

Store Results

↓

Dashboard

↓

PDF Report

---

# 11. Security Score

Overall score

0–100

Categories contribute weighted scores.

Critical issues reduce the score more than medium or low issues.

The scoring algorithm should remain configurable.

---

# 12. Non Functional Requirements

Performance

- Fast scans
- Responsive dashboard
- Background jobs

Reliability

- Retry failed scans
- Job recovery
- Error logging

Scalability

- Horizontal workers
- Modular checks
- Independent scan modules

Maintainability

- Clean architecture
- SOLID principles
- Modular codebase

Security

- Secure authentication
- Rate limiting
- Input validation
- Secure secrets
- Encryption

Usability

- Minimal UI
- Mobile responsive
- Accessibility

---

# 13. Integrations (Future)

Cloudflare

WordPress Plugin

Slack

Microsoft Teams

Email Notifications

GitHub

GitLab

API

Zapier

Webhook Support

---

# 14. MVP Deliverables

Frontend

- Landing Page
- Login
- Dashboard
- Scan Screen
- Findings Screen
- Reports
- Profile

Backend

- Authentication
- Scan API
- Background Queue
- Report Engine
- AI Service
- Admin API

Infrastructure

- PostgreSQL
- Redis
- Docker
- FastAPI
- Next.js

---

# 15. Acceptance Criteria

The MVP is considered complete when:

✓ Users can register.

✓ Users can log in.

✓ Users can submit a URL.

✓ Background scan starts.

✓ Findings are generated.

✓ Security score is calculated.

✓ AI recommendations are displayed.

✓ Reports are downloadable.

✓ Scan history is available.

✓ Dashboard is responsive.

✓ System is fully dockerized.

---

# 16. Constraints

- Passive scanning only.
- Public websites only.
- No destructive testing.
- No exploitation.
- No credential attacks.
- No malware execution.
- URL-based scanning only.

---

# 17. Future Roadmap

Phase 2

- WordPress Plugin (Deep Scan)
- Scheduled Scans
- Team Management
- White-label Reports
- Scan Scheduling
- Email Alerts

Phase 3

- Malware Detection
- Plugin Vulnerability Database
- Compliance Reports
- Public API
- Multi-site Dashboard
- Enterprise Features

---

# 18. Success Metrics

Technical

- Average scan duration
- Detection accuracy
- False positive rate
- System uptime

Business

- User registrations
- Daily active users
- Scan completion rate
- Free-to-paid conversion
- Customer retention

---

# 19. Open Questions

These items will be finalized during architecture design:

- Scan concurrency limits
- Pricing plans
- Worker scaling strategy
- AI model selection
- Report branding
- Subscription tiers
- API rate limits
- Multi-region deployment

---

# 20. Version History

| Version | Date | Description |
|----------|------|-------------|
| 1.0 | 31 July 2026 | Initial PRD |