# InspectWP - System Design Document

**Project:** InspectWP  
**Document:** System Design (HLD & LLD)  
**Version:** 1.0  
**Status:** Draft  
**Owner:** Deepak

---

# 1. Purpose

This document defines the complete technical workflow of InspectWP.

It explains how every major component communicates and how data flows through the system.

This document is implementation independent.

No programming language specific details are included.

---

# 2. High Level System Design

```
                        Internet
                            │
                            │
                     Website Owner
                            │
                            ▼
                  Next.js Web Application
                            │
                            ▼
                     FastAPI Backend API
                            │
     ┌───────────────┬───────────────┬────────────────┐
     │               │               │                │
     ▼               ▼               ▼                ▼
Authentication   Scan Manager   Report Engine   Admin Module
     │               │               │
     └───────────────┼───────────────┘
                     ▼
              Scan Queue (Redis)
                     ▼
             Celery Worker Cluster
                     ▼
            Scan Orchestrator Engine
                     ▼
        ┌────────────┼────────────┐
        ▼            ▼            ▼
 HTTP Scanner   DNS Scanner   SSL Scanner
        ▼            ▼            ▼
 Header Scanner Cookie Scanner WP Scanner
        ▼
 Rule Engine
        ▼
 Security Knowledge Base
        ▼
 Finding Generator
        ▼
 Score Engine
        ▼
 AI Recommendation Engine
        ▼
 PostgreSQL
        ▼
 Dashboard + Reports
```

---

# 3. User Journey

```
User Login

↓

Dashboard

↓

Enter Website URL

↓

Start Scan

↓

Scan Progress

↓

Scan Completed

↓

View Report

↓

Fix Issues

↓

Rescan

↓

Compare Results

↓

Export PDF
```

---

# 4. Scan Lifecycle

```
Website

↓

Create Scan Session

↓

Queue Job

↓

Worker Assigned

↓

Execute Checks

↓

Collect Evidence

↓

Generate Findings

↓

Calculate Security Score

↓

Store Findings

↓

Generate Report

↓

Notify User
```

---

# 5. Scan Engine Flow

```
Website URL

↓

Normalize URL

↓

DNS Resolution

↓

HTTP Request

↓

HTTPS Analysis

↓

Technology Detection

↓

WordPress Detection

↓

Register Required Checks

↓

Execute Checks

↓

Collect Evidence

↓

Validate Findings

↓

Calculate Severity

↓

Generate Recommendations

↓

Save Results
```

---

# 6. Rule Engine

```
Scanner Module

↓

Register Rule

↓

Rule Registry

↓

Execution Queue

↓

Run Rule

↓

Finding

↓

Knowledge Base Lookup

↓

Recommendation
```

Every rule is independent.

No scanner knows another scanner exists.

---

# 7. Security Knowledge Base

```
Rule ID

↓

Issue Metadata

↓

OWASP Mapping

↓

CWE Mapping

↓

CVSS Score

↓

Description

↓

Business Impact

↓

Technical Impact

↓

Recommendations

↓

Hosting Specific Fixes

↓

References
```

The Knowledge Base is the heart of InspectWP.

Scanner modules only detect.

The Knowledge Base explains.

---

# 8. AI Workflow

```
Verified Finding

↓

Knowledge Base

↓

AI Context Builder

↓

AI Provider

↓

Human Friendly Explanation

↓

Store Response
```

Important

AI never performs detection.

AI only explains verified findings.

---

# 9. Finding Lifecycle

```
Detected

↓

Open

↓

Acknowledged

↓

Fix In Progress

↓

Rescan

↓

Resolved

↓

Closed
```

Alternative

```
Detected

↓

Rescan

↓

Still Exists
```

---

# 10. Rescan Workflow

Full Scan

```
Website

↓

Run All Rules

↓

Generate New Report

↓

Compare Previous Scan
```

Issue Verification

```
Finding

↓

Verify Fix

↓

Execute Only Related Rule

↓

Resolved

or

Still Exists
```

This allows rescans to finish in seconds instead of minutes.

---

# 11. Score Calculation

```
Finding

↓

Severity Weight

↓

Category Weight

↓

Overall Score

↓

Letter Grade

↓

Dashboard
```

Future

Trend Analysis

↓

Historical Comparison

↓

Security Health Timeline

---

# 12. Background Job Flow

```
Create Scan

↓

Redis Queue

↓

Celery Worker

↓

Scanner Engine

↓

Store Results

↓

Update Progress

↓

Complete
```

Multiple workers can scan different websites simultaneously.

---

# 13. API Flow

```
Frontend

↓

REST API

↓

Validation

↓

Business Layer

↓

Repository

↓

Database
```

Controllers never access the database directly.

---

# 14. Database Flow

```
User

↓

Project

↓

Website

↓

Scan Session

↓

Finding Instances

↓

Reports

↓

History
```

All historical scans remain immutable.

---

# 15. Report Generation

```
Findings

↓

Knowledge Base

↓

Recommendations

↓

AI Summary

↓

Generate HTML

↓

Generate PDF

↓

Store

↓

Download
```

---

# 16. Dashboard Flow

```
Dashboard

↓

Latest Scan

↓

Security Score

↓

Top Issues

↓

Progress

↓

History

↓

Recommendations
```

---

# 17. Error Handling

```
Exception

↓

Logger

↓

Error Handler

↓

Response Builder

↓

Client
```

Every error has

- Error Code
- Timestamp
- Module
- Request ID
- Scan ID
- Stack Trace (Internal Only)

---

# 18. Deployment Architecture

```
Docker Compose

│

├── Frontend

├── Backend

├── PostgreSQL

├── Redis

├── Celery Worker

├── Ollama

└── Nginx
```

Future

Docker Swarm

↓

Kubernetes

---

# 19. Future Deep Scan

```
WordPress Plugin

↓

Secure API

↓

InspectWP

↓

Merge Results

↓

Unified Dashboard
```

The Deep Scan architecture must not require redesign of existing modules.

---

# 20. Design Principles

Every component should satisfy:

- Single Responsibility
- Loose Coupling
- High Cohesion
- Modular Design
- Async Processing
- Immutable Scan History
- Extensible Rule Engine
- Knowledge Base Driven
- AI Provider Independent
- Testable Architecture

---

# 21. System Design Summary

InspectWP consists of six independent subsystems:

1. User Management
2. Scanner Engine
3. Security Knowledge Base
4. AI Recommendation Engine
5. Reporting Engine
6. Dashboard & Analytics

Each subsystem communicates through well-defined interfaces and can evolve independently.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial System Design |