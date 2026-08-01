# InspectWP - Development Blueprint

**Project:** InspectWP  
**Document:** Development Blueprint  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team

---

# 1. Purpose

The Development Blueprint defines the engineering standards, implementation guidelines, project organization, and development workflow for InspectWP.

This document ensures every feature is implemented consistently regardless of the developer working on the project.

It acts as the implementation handbook for the engineering team.

---

# 2. Objectives

The blueprint aims to:

- Maintain a clean architecture
- Keep modules loosely coupled
- Improve maintainability
- Standardize coding practices
- Reduce technical debt
- Enable rapid onboarding
- Support long-term scalability

---

# 3. Engineering Principles

InspectWP follows these principles:

- Single Responsibility Principle (SRP)
- Dependency Inversion Principle (DIP)
- SOLID Design Principles
- Composition over Inheritance
- Convention over Configuration
- API First Development
- Documentation First
- Test Driven Mindset
- Security by Default
- Fail Gracefully

---

# 4. Technology Stack

## Frontend

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui

---

## Backend

- Python
- FastAPI
- SQLAlchemy 2
- Alembic

---

## Database

- PostgreSQL

---

## Background Jobs

- Celery
- Redis

---

## AI Layer

Development

- Ollama

Production

- AI Provider Abstraction Layer

---

## Infrastructure

- Docker
- Docker Compose
- Nginx

---

# 5. High-Level Architecture

```
                Browser
                    │
                    ▼
             Next.js Frontend
                    │
             REST API (HTTPS)
                    │
                    ▼
             FastAPI Backend
                    │
      ┌─────────────┼─────────────┐
      ▼             ▼             ▼
 Scanner Engine  Business Logic  AI Layer
      │             │             │
      └─────────────┼─────────────┘
                    ▼
            Repository Layer
                    ▼
             PostgreSQL Database
                    │
                    ▼
             Redis / Celery
```

---

# 6. Project Structure

```
inspectwp/

├── backend/
├── frontend/
├── docs/
├── docker/
├── scripts/
├── tests/
├── reports/
├── .github/
├── docker-compose.yml
├── README.md
└── .env.example
```

---

# 7. Backend Structure

```
backend/

app/

├── api/
├── core/
├── config/
├── models/
├── schemas/
├── repositories/
├── services/
├── scanners/
├── knowledge_base/
├── reports/
├── ai/
├── workers/
├── middleware/
├── utils/
├── dependencies/
├── constants/
└── main.py
```

---

# 8. Frontend Structure

```
frontend/

src/

├── app/
├── components/
├── features/
├── layouts/
├── hooks/
├── services/
├── store/
├── types/
├── lib/
├── utils/
└── styles/
```

---

# 9. Layer Responsibilities

## API Layer

Responsible for:

- HTTP Requests
- Validation
- Authentication
- Response Formatting

Must NOT contain:

- Business Logic
- SQL Queries

---

## Service Layer

Responsible for:

- Business Rules
- Feature Logic
- Workflow
- Orchestration

Must NOT contain:

- SQL
- HTTP Requests

---

## Repository Layer

Responsible for:

- CRUD Operations
- Queries
- Transactions

Must NOT contain:

- Business Logic

---

## Scanner Layer

Responsible for:

- Passive Security Detection
- Evidence Collection
- Rule Execution

Must NOT:

- Write to Database
- Call AI
- Generate Reports

---

## Knowledge Base Layer

Responsible for:

- Security Guidance
- OWASP Mapping
- CWE Mapping
- CVSS Information
- Fix Recommendations

---

## Report Layer

Responsible for:

- HTML Reports
- PDF Reports
- Dashboard Data

---

## AI Layer

Responsible for:

- Natural Language Explanations
- Executive Summaries
- Risk Analysis
- Remediation Guidance

Must NOT:

- Detect Vulnerabilities
- Modify Findings

---

# 10. Dependency Rules

Allowed

```
API
 ↓
Service
 ↓
Repository
 ↓
Database
```

Scanner

```
Scanner
 ↓
Rule
 ↓
Finding
```

Forbidden

```
API
 ↓
Database
```

Forbidden

```
Scanner
 ↓
Repository
```

Forbidden

```
Frontend
 ↓
Database
```

---

# 11. Configuration

All configuration must come from:

```
.env
```

Examples

- Database URL
- Redis URL
- JWT Secret
- SMTP Credentials
- AI Configuration
- Logging Level

Never hardcode configuration values.

---

# 12. Dependency Injection

Use FastAPI dependency injection.

Inject:

- Database Sessions
- Authentication
- Services
- Configuration
- Current User

Avoid global state.

---

# 13. Coding Standards

## Naming

Folders

```
snake_case
```

Python Files

```
snake_case.py
```

Classes

```
PascalCase
```

Functions

```
snake_case
```

Variables

```
snake_case
```

Constants

```
UPPER_CASE
```

---

# 14. Error Handling

Every API error should include:

- Error Code
- Message
- Timestamp
- Request ID

Scan errors should also include:

- Scan ID
- Rule ID

Never expose stack traces to clients.

---

# 15. Logging Standards

Log Levels

- DEBUG
- INFO
- WARNING
- ERROR
- CRITICAL

Every scan should log:

- Scan Started
- Rule Started
- Rule Completed
- Scan Completed
- Duration
- Errors

Sensitive data must never be logged.

---

# 16. Scanner Development Standards

Every scanner must:

- Be Passive
- Be Independent
- Be Stateless
- Produce Evidence
- Return Structured Findings

Every rule should be testable independently.

---

# 17. Rule Structure

Every rule directory contains:

```
rule_name/

├── manifest.yaml
├── detector.py
├── tests.py
└── README.md
```

---

# 18. Knowledge Base Standards

Each knowledge base entry includes:

- Title
- Description
- Business Impact
- Technical Impact
- Severity
- CVSS
- CWE
- OWASP
- References
- Verification Steps
- Fix Instructions
- Estimated Fix Time
- Difficulty

---

# 19. API Standards

Every endpoint must:

- Validate Requests
- Validate Responses
- Return Consistent JSON
- Use Correct HTTP Status Codes
- Include Pagination (where applicable)

REST naming conventions:

```
GET    /projects
POST   /projects
GET    /projects/{id}
PUT    /projects/{id}
DELETE /projects/{id}
```

---

# 20. Security Standards

Always:

- Validate Input
- Sanitize URLs
- Escape Output
- Rate Limit Authentication
- Hash Passwords
- Encrypt Secrets
- Use HTTPS
- Parameterize Queries

Never:

- Trust Client Input
- Store Plaintext Passwords
- Log JWT Tokens
- Log Secrets

---

# 21. Performance Standards

Target Metrics

| Component | Target |
|-----------|---------|
| API Response | <300 ms |
| Dashboard | <500 ms |
| Rule Startup | <100 ms |
| Full Scan | <30 sec |
| Verify Scan | <10 sec |

Cache reusable data whenever appropriate.

---

# 22. Testing Strategy

Every feature requires:

- Unit Tests
- Integration Tests
- API Tests

Critical scanners require:

- Regression Tests

Target:

Minimum 80% backend code coverage.

---

# 23. Documentation Standards

Every module should include:

- Purpose
- Responsibilities
- Dependencies
- Example Usage

Public APIs must be documented before release.

---

# 24. Git Workflow

Main Branches

```
main
develop
feature/*
release/*
hotfix/*
```

Commit Format

```
feat:
fix:
docs:
refactor:
test:
perf:
chore:
```

---

# 25. Pull Request Checklist

Before merging:

- Code Reviewed
- Tests Passing
- Documentation Updated
- No Hardcoded Secrets
- Logging Reviewed
- Performance Checked
- Security Reviewed

---

# 26. Code Review Checklist

Review for:

- Architecture
- Naming
- Security
- Performance
- Maintainability
- Test Coverage
- Documentation

---

# 27. Definition of Done

A feature is complete only when:

- Development Finished
- Tests Passing
- Documentation Updated
- Knowledge Base Updated
- Security Traceability Matrix Updated
- Code Reviewed
- QA Approved

---

# 28. Development Workflow

```
Requirement
      │
      ▼
Architecture
      │
      ▼
Data Model
      │
      ▼
Database Design
      │
      ▼
API Design
      │
      ▼
Implementation
      │
      ▼
Testing
      │
      ▼
Documentation
      │
      ▼
Release
```

---

# 29. Future Expansion

The architecture is designed to support:

- Team Workspaces
- Organizations
- Billing
- Scheduled Scans
- Notifications
- Public API
- WordPress Plugin
- Deep Scanning
- Enterprise Features

These features should integrate without requiring architectural redesign.

---

# 30. Summary

The Development Blueprint establishes the engineering standards, project organization, coding conventions, and implementation practices for InspectWP.

All contributors—developers, reviewers, QA engineers, and AI coding assistants—should follow this document to ensure a consistent, secure, and maintainable codebase.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Development Blueprint |