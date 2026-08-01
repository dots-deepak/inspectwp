# InspectWP - Architecture Decision Record (ADR)

**Project:** InspectWP  
**Document:** Architecture Decisions  
**File:** `DECISIONS.md`  
**Version:** 1.0  
**Status:** Living Document  
**Owner:** Engineering Team

---

# Purpose

This document records all significant architectural, technical, and product decisions made during the development of InspectWP.

Each decision includes:

- Context
- Decision
- Rationale
- Consequences
- Status

The goal is to preserve engineering knowledge and avoid repeatedly revisiting previously agreed decisions.

---

# Decision Status

Possible statuses:

- Proposed
- Accepted
- Superseded
- Deprecated
- Rejected

---

# ADR-001

## Title

Use a Modular Monolith Architecture

### Status

Accepted

### Context

InspectWP is initially being developed by a small engineering team. The platform requires clear module separation without the operational complexity of microservices.

### Decision

Implement the backend as a Modular Monolith.

### Rationale

Benefits include:

- Faster development
- Easier debugging
- Simpler deployment
- Shared database
- Lower infrastructure costs
- Clear module boundaries

### Consequences

Positive

- Easy to maintain
- Simple deployment
- Future migration to microservices remains possible

Negative

- Requires disciplined module boundaries

---

# ADR-002

## Title

Backend Technology

### Status

Accepted

### Decision

Use:

- Python
- FastAPI
- SQLAlchemy 2
- Alembic

### Rationale

FastAPI provides:

- High performance
- Automatic OpenAPI documentation
- Excellent typing support
- Strong ecosystem

---

# ADR-003

## Title

Frontend Technology

### Status

Accepted

### Decision

Use:

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui

### Rationale

Provides:

- Modern UI
- Server-side rendering
- Excellent developer experience
- Component-based architecture

---

# ADR-004

## Title

Database

### Status

Accepted

### Decision

Use PostgreSQL.

### Rationale

- Mature ecosystem
- JSONB support
- Strong indexing
- Excellent SQLAlchemy compatibility
- Scalable for future growth

---

# ADR-005

## Title

Primary Keys

### Status

Accepted

### Decision

Use UUIDs as primary keys.

### Rationale

Advantages

- Difficult to enumerate
- Better API design
- Easier future distributed systems
- Better data migration support

---

# ADR-006

## Title

Scanner Philosophy

### Status

Accepted

### Decision

The scanner performs passive security analysis only.

### Rationale

InspectWP is designed as a security auditing platform rather than a penetration testing tool.

Passive scanning provides:

- Safe execution
- No website modification
- No exploitation
- Lower legal risk

---

# ADR-007

## Title

Rule-Based Scanner

### Status

Accepted

### Decision

Every security check is implemented as an independent rule.

Each rule contains:

- manifest.yaml
- detector.py
- tests.py
- README.md

### Rationale

Benefits:

- Modular
- Testable
- Easy to extend
- Independent execution

---

# ADR-008

## Title

Security Knowledge Base

### Status

Accepted

### Decision

Scanner rules detect issues only.

Issue descriptions are stored separately inside the Knowledge Base.

### Rationale

Separating detection from documentation improves:

- Maintainability
- Versioning
- Localization
- AI integration

---

# ADR-009

## Title

Finding Storage

### Status

Accepted

### Decision

Findings reference Knowledge Base entries rather than duplicating descriptions.

### Rationale

Reduces duplication and enables independent Knowledge Base updates.

---

# ADR-010

## Title

Historical Scan Preservation

### Status

Accepted

### Decision

Completed scans are immutable.

Historical findings must never be modified.

### Rationale

Ensures:

- Auditability
- Accurate reporting
- Historical comparisons

---

# ADR-011

## Title

Scan Artifact

### Status

Accepted

### Decision

Every completed scan generates a Scan Artifact.

### Purpose

Stores:

- Raw scan data
- Metadata
- Evidence
- Technology detection
- SSL information
- HTTP headers
- AI references

### Rationale

Provides a single canonical representation of every scan.

---

# ADR-012

## Title

Rescan Strategy

### Status

Accepted

### Decision

Support two scan types:

- Full Scan
- Verification Scan

### Rationale

Verification scans allow users to confirm fixes without running a complete audit.

---

# ADR-013

## Title

Finding Lifecycle

### Status

Accepted

### Decision

Finding states:

```
Detected

↓

Acknowledged

↓

In Progress

↓

Verification

↓

Resolved

↓

Closed
```

### Rationale

Allows users to track remediation progress.

---

# ADR-014

## Title

Project Structure

### Status

Accepted

### Decision

Separate the project into:

- Backend
- Frontend
- Documentation
- Docker
- Tests
- Reports

### Rationale

Clear separation of responsibilities.

---

# ADR-015

## Title

AI Integration

### Status

Accepted

### Decision

Use an abstraction layer for AI providers.

Development:

- Ollama

Production:

- Provider abstraction supporting multiple LLMs.

### Rationale

Avoid vendor lock-in.

---

# ADR-016

## Title

Background Processing

### Status

Accepted

### Decision

Use:

- Celery
- Redis

### Rationale

Long-running scans should execute asynchronously.

---

# ADR-017

## Title

Authentication

### Status

Accepted

### Decision

Use JWT authentication.

Passwords stored only as secure hashes.

### Rationale

Industry standard authentication approach.

---

# ADR-018

## Title

Documentation-First Development

### Status

Accepted

### Decision

Major architectural decisions and feature specifications are documented before implementation begins.

### Rationale

Improves consistency, planning, onboarding, and AI-assisted development.

---

# ADR-019

## Title

Security-First Engineering

### Status

Accepted

### Decision

Every new feature must undergo a security review before release.

### Requirements

- Input validation
- Output encoding
- Secure secrets handling
- Authentication
- Authorization
- Logging review

---

# ADR-020

## Title

Phase-Based Product Development

### Status

Accepted

### Decision

Development will proceed through planned phases.

- Phase 1 — Minimum Sellable Product (MSP)
- Phase 2 — Professional Features
- Phase 3 — Enterprise Platform
- Phase 4 — Advanced Security Platform
- Phase 5 — AI Security Platform

### Rationale

Allows iterative delivery while maintaining a scalable architecture.

---

# Decision Review Process

Every architectural decision should answer:

- Why was this decision made?
- What alternatives were considered?
- What trade-offs were accepted?
- What are the long-term consequences?

If a decision changes in the future:

- Do not overwrite the existing ADR.
- Create a new ADR that supersedes the previous one.
- Reference the superseded ADR for historical context.

---

# ADR Template

```markdown
# ADR-XXX

## Title

### Status

Proposed | Accepted | Superseded | Deprecated | Rejected

### Context

Why is this decision needed?

### Decision

What has been decided?

### Alternatives Considered

- Option A
- Option B
- Option C

### Rationale

Why was this option selected?

### Consequences

Positive

-

Negative

-

### Related Documents

-
```

---

# Related Documentation

- `00_PROJECT_VISION.md`
- `01_PRD.md`
- `02_ROADMAP.md`
- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `DEVELOPMENT_BLUEPRINT.md`
- `DATA_MODEL.md`
- `DATABASE_SCHEMA.md`
- `RULE_ENGINE.md`
- `SCANNER_MODULES.md`
- `SECURITY_KNOWLEDGE_BASE.md`
- `SECURITY_TRACEABILITY_MATRIX.md`

---

# Summary

The Architecture Decision Record (ADR) captures the key engineering and product decisions that shape InspectWP.

It provides historical context, documents design rationale, and ensures future contributors understand why specific architectural choices were made. New decisions should be appended rather than replacing existing records, creating a transparent and auditable history of the project's evolution.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Architecture Decision Record |