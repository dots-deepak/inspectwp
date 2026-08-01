# InspectWP - Rule Engine & Scanner Framework

**Project:** InspectWP  
**Document:** Rule Engine & Scanner Framework  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Deepak

---

# 1. Purpose

The Rule Engine is the execution framework responsible for discovering, loading, executing and managing all security rules.

It is the heart of the scanning system.

The Rule Engine must be:

- Modular
- Fast
- Extensible
- Testable
- Stateless
- Asynchronous
- Evidence Driven

The Rule Engine should never know how reports are generated, how AI works, or how the frontend displays results.

Its responsibility ends after producing verified findings.

---

# 2. Design Goals

The Rule Engine is designed around the following principles:

- Every security check is independent.
- Rules must never depend on other rules.
- Rules must be deterministic.
- Rules must never modify the target website.
- Only passive scanning is allowed.
- Every finding must contain evidence.
- Every rule must be individually testable.
- Rules should be reusable across future products.

---

# 3. High Level Architecture

```
                  Website URL
                       │
                       ▼
               Scan Orchestrator
                       │
                       ▼
                Rule Registry
                       │
         ┌─────────────┼──────────────┐
         ▼             ▼              ▼
 Header Rules     SSL Rules      WP Rules
         ▼             ▼              ▼
        Findings + Evidence Collection
                       │
                       ▼
               Finding Validator
                       │
                       ▼
              Security Knowledge Base
                       │
                       ▼
                 Score Calculator
                       │
                       ▼
                 Scan Artifact
```

---

# 4. Responsibilities

The Rule Engine is responsible for:

- Registering rules
- Loading manifests
- Executing rules
- Handling execution errors
- Collecting findings
- Collecting evidence
- Returning standardized results

The Rule Engine is NOT responsible for:

- Authentication
- Database operations
- AI generation
- Report rendering
- Notifications
- Billing

---

# 5. Scan Lifecycle

```
User Starts Scan
        │
        ▼
Validate URL
        │
        ▼
Normalize Target
        │
        ▼
Create Scan Session
        │
        ▼
Register Rules
        │
        ▼
Execute Rules
        │
        ▼
Collect Findings
        │
        ▼
Validate Findings
        │
        ▼
Calculate Score
        │
        ▼
Generate Scan Artifact
        │
        ▼
Save Results
```

---

# 6. Rule Discovery

Every rule lives inside its own directory.

```
scanner/

rules/

missing_hsts/

missing_csp/

x_frame_options/

xmlrpc_enabled/

wp_version/

directory_listing/

...
```

Every rule must contain:

```
manifest.yaml

detector.py

README.md

tests.py
```

---

# 7. Rule Manifest

Every rule must expose metadata.

Example:

```yaml
id: KB-0001

slug: missing_hsts

name: Missing HSTS Header

category: Security Headers

severity: Medium

enabled: true

version: 1.0.0
```

Future fields can be added without changing the engine.

---

# 8. Rule Registry

The Rule Registry automatically discovers every enabled rule.

Responsibilities:

- Read manifests
- Validate manifests
- Register rules
- Skip disabled rules
- Detect duplicate IDs
- Detect duplicate slugs

---

# 9. Rule Interface

Every detector must expose the same interface.

```
detect(context)
```

Output:

```
Finding

or

None
```

A rule should never throw an unhandled exception.

---

# 10. Scan Context

Every rule receives the same scan context.

The context includes:

- Target URL
- HTTP response
- Redirect chain
- Headers
- Cookies
- HTML
- Robots.txt
- DNS records
- SSL certificate
- Server information
- WordPress fingerprint

Rules may only read this data.

Rules must never modify it.

---

# 11. Rule Categories

Phase 1 categories include:

- HTTP Headers
- SSL/TLS
- DNS
- Cookies
- Server
- WordPress
- XML-RPC
- REST API
- Information Disclosure
- Configuration
- Files & Directories
- Robots
- Security Best Practices

Each category may contain multiple independent rules.

---

# 12. Rule Execution

Execution order should be optimized.

Recommended order:

1. DNS
2. SSL
3. HTTP
4. Redirects
5. Headers
6. Cookies
7. WordPress Detection
8. WordPress Checks
9. Configuration Checks
10. Information Disclosure

This minimizes unnecessary requests.

---

# 13. Parallel Execution

Independent rule groups may execute in parallel.

Example:

```
Headers

SSL

DNS
```

can execute simultaneously.

Dependent checks execute only after prerequisites are complete.

---

# 14. Finding Model

Every finding must contain:

- Rule ID
- Severity
- Status
- Evidence
- Detected Value
- Confidence
- Timestamp

No descriptions are stored here.

Descriptions come from the Knowledge Base.

---

# 15. Evidence Collection

Every finding requires evidence.

Examples:

Header value

```
Strict-Transport-Security

Not Found
```

Cookie

```
PHPSESSID

Secure = False
```

SSL

```
TLS Version

TLS 1.0
```

Evidence should be sufficient for users to verify the finding.

---

# 16. Confidence Levels

Every finding includes a confidence score.

Values:

- High
- Medium
- Low

Examples:

High

Missing HTTP Header

Medium

WordPress Version Detection

Low

Technology Fingerprinting

Confidence helps users understand reliability.

---

# 17. Error Handling

If a rule fails:

- Log the error
- Continue scanning
- Mark the rule as failed
- Do not terminate the scan

A single rule failure must never stop the entire scan.

---

# 18. Rescan Workflow

The Rule Engine supports two scan types.

## Full Scan

Runs every enabled rule.

## Verification Scan

Runs only the rules associated with selected findings.

Example:

Missing HSTS

↓

Run only

missing_hsts

↓

Resolved

or

Still Exists

Verification scans should complete within seconds whenever possible.

---

# 19. Scan Artifact

Every completed scan produces a Scan Artifact.

Contents:

- Metadata
- Scan Information
- HTTP Data
- SSL Data
- DNS Data
- Findings
- Evidence
- Score
- AI Summary Reference

The Scan Artifact becomes the single source of truth for reporting.

---

# 20. Performance Targets

Target goals:

- Average website scan: < 30 seconds
- Rule initialization: < 100 ms
- Rule execution overhead: minimal
- Verification scan: < 10 seconds

Performance should never compromise accuracy.

---

# 21. Rule Development Standards

Every rule must:

- Be deterministic
- Be passive
- Return evidence
- Include tests
- Include documentation
- Reference a Knowledge Base ID
- Avoid duplicate HTTP requests when possible

---

# 22. Logging

Every rule execution should log:

- Rule ID
- Start Time
- End Time
- Duration
- Result
- Error (if any)

These logs help diagnose scanner performance and failures.

---

# 23. Testing Requirements

Each rule must include:

- Unit tests
- Positive detection tests
- Negative detection tests
- Edge case tests
- Mock response fixtures

No rule should be added without automated tests.

---

# 24. Extensibility

The Rule Engine must allow:

- New rule categories
- New detection methods
- Additional metadata
- Future deep-scan rules

without modifying the core execution engine.

---

# 25. Rule Development Checklist

Before merging a new rule:

- Manifest validated
- Detector implemented
- Knowledge Base entry created
- Unit tests passing
- Documentation completed
- Performance reviewed
- False positives evaluated

---

# 26. Summary

The Rule Engine is the execution layer of InspectWP.

It is responsible for transforming a website into structured, evidence-based security findings while remaining modular, scalable and independent from reporting, AI and storage layers.

Every future security capability should integrate through this framework rather than modifying the engine itself.

---

# Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Rule Engine & Scanner Framework |