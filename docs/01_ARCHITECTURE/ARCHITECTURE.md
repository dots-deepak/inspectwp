# InspectWP - Software Architecture Document

**Project:** InspectWP  
**Document:** Software Architecture  
**Version:** 1.0  
**Status:** Draft  
**Owner:** Deepak  
**Last Updated:** 31 July 2026

---

# 1. Architecture Overview

InspectWP follows a **Modular Monolithic Architecture**.

The application is deployed as a single system during the MVP while keeping each major module independent.

This architecture allows rapid development while remaining easy to scale into microservices if required in the future.

---

# 2. Why Modular Monolith?

Advantages

✓ Easier Development

✓ Easier Debugging

✓ Lower Infrastructure Cost

✓ Faster Development

✓ Easier Testing

✓ Easier Deployment

✓ Future Microservice Ready

---

# 3. High Level Architecture

```
                    User

                     │

             Next.js Frontend

                     │

        REST API (FastAPI Backend)

                     │

        ┌────────────┼─────────────┐
        │            │             │
        │            │             │
 Authentication   Scan Engine   Report Engine
        │            │             │
        └────────────┼─────────────┘
                     │
             Recommendation Engine
                     │
               AI Provider Layer
                     │
                 Ollama / OpenAI
                     │
               PostgreSQL Database
                     │
                    Redis
                     │
               Celery Background Jobs
```

---

# 4. System Components

The application consists of six major layers.

### Presentation Layer

Responsible for

- User Interface
- Dashboard
- Reports
- Authentication Screens
- Settings

Technology

Next.js

---

### API Layer

Responsible for

- REST APIs
- Validation
- Authentication
- Authorization

Technology

FastAPI

---

### Business Layer

Contains

- Scan Orchestrator
- Recommendation Engine
- Report Generator
- User Services
- Subscription Services

---

### Scanner Layer

Contains

Independent security checks

Each scanner is isolated.

No scanner depends on another scanner.

---

### Infrastructure Layer

Responsible for

- PostgreSQL
- Redis
- Celery
- Storage
- Logging

---

### AI Layer

Responsible only for

Explaining findings

Generating remediation

Providing recommendations

AI never performs detection.

---

# 5. Backend Modules

```
backend/

├── api/
├── auth/
├── users/
├── scanner/
├── findings/
├── reports/
├── ai/
├── scoring/
├── notifications/
├── subscriptions/
├── common/
├── core/
├── config/
└── utils/
```

Every module should own:

- Models
- Schemas
- Services
- Routes
- Tests

---

# 6. Frontend Modules

```
frontend/

├── app/
├── components/
├── layouts/
├── hooks/
├── services/
├── store/
├── types/
├── lib/
├── styles/
└── utils/
```

---

# 7. Scanner Architecture

The scanner is composed of independent modules.

```
scanner/

├── engine/
│
├── checks/
│   ├── headers/
│   ├── ssl/
│   ├── cookies/
│   ├── dns/
│   ├── wordpress/
│   ├── xmlrpc/
│   ├── rest_api/
│   ├── robots/
│   ├── directory_listing/
│   ├── backup_files/
│   ├── server/
│   ├── waf/
│   ├── hosting/
│   └── ...
│
├── scoring/
├── recommendation/
├── registry/
└── reports/
```

Each check must be completely independent.

---

# 8. Scanner Flow

```
Website URL

↓

Validation

↓

Normalize URL

↓

Technology Detection

↓

WordPress Verification

↓

Queue Checks

↓

Run Checks

↓

Collect Evidence

↓

Generate Findings

↓

Calculate Score

↓

Store Results

↓

AI Recommendation

↓

Dashboard

↓

PDF Report
```

---

# 9. Rule Engine

Every scanner registers itself.

Example

```
Header Scanner

↓

Register

↓

Engine discovers scanner

↓

Execute

↓

Return Findings
```

The engine should never know scanner implementation details.

This follows the Open/Closed Principle.

---

# 10. Scan Execution

```
Scan Requested

↓

Create Job

↓

Queue Job

↓

Worker Picks Job

↓

Execute Checks

↓

Save Findings

↓

Generate Score

↓

Generate Report

↓

Notify User
```

---

# 11. Data Flow

```
User

↓

Frontend

↓

FastAPI

↓

Validation

↓

Database

↓

Queue

↓

Worker

↓

Scanner

↓

Database

↓

API

↓

Frontend
```

---

# 12. Design Principles

The application should follow

- SOLID Principles

- Clean Architecture

- Dependency Injection

- Repository Pattern

- Service Layer Pattern

- Factory Pattern

- Strategy Pattern

- Adapter Pattern

- Singleton (where appropriate)

---

# 13. Communication Rules

Modules never communicate directly.

```
Wrong

Module A

↓

Module B


Correct

Module A

↓

Service Layer

↓

Module B
```

---

# 14. Error Handling

Errors should be categorized.

Validation

Business

Scanner

Infrastructure

Database

AI

Authentication

Authorization

External Services

Every error must have

- Code

- Message

- Context

- Timestamp

- Correlation ID

---

# 15. Logging Strategy

Centralized logging.

Every request receives

Request ID

Scan ID

User ID

Timestamp

Execution Time

Severity

Module

---

# 16. Security Principles

Never trust user input.

Always validate URLs.

Never expose stack traces.

Encrypt sensitive data.

Store secrets securely.

Use JWT securely.

Hash passwords.

Protect against rate abuse.

---

# 17. Scalability

The architecture must support

Horizontal Workers

Multiple API Instances

Load Balancer

Distributed Redis

Distributed PostgreSQL

Independent Scanner Workers

Future Kubernetes deployment

---

# 18. Performance Strategy

Asynchronous scanning

Redis caching

Connection pooling

Background jobs

Parallel security checks

Lazy loading

Database indexing

Pagination

---

# 19. Future Evolution

Current

Modular Monolith

↓

Future

Microservices

Possible future services

Authentication Service

Scanner Service

AI Service

Billing Service

Notification Service

Report Service

Plugin Service

---

# 20. Architecture Principles

Every new feature must satisfy

✓ Modular

✓ Testable

✓ Reusable

✓ Independent

✓ Documented

✓ Observable

✓ Secure

✓ Performant

✓ Scalable

✓ Maintainable

---

# 21. Architecture Decisions

| Decision | Reason |
|-----------|--------|
| FastAPI | High-performance async backend |
| Next.js | Modern SaaS frontend |
| PostgreSQL | Reliable relational database |
| SQLAlchemy | Mature ORM |
| Redis | Queue and caching |
| Celery | Background scanning |
| Docker | Portable development and deployment |
| Ollama | Free local AI for development |
| Modular Monolith | Simpler MVP with future scalability |

---

# 22. Future Plugin Architecture

Phase 2 introduces a WordPress plugin.

```
WordPress Plugin

↓

Secure API

↓

InspectWP Backend

↓

Deep Scan

↓

Unified Report
```

The backend architecture should not require changes to support this future enhancement.

---

# 23. Version History

| Version | Date | Description |
|----------|------|-------------|
| 1.0 | 31 July 2026 | Initial Software Architecture |