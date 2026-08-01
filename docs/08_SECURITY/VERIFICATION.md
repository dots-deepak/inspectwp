# InspectWP - Security Verification

**Project:** InspectWP  
**Document:** Security Verification  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`README.md` §10.1 states the rule this document implements: **a control without a test is not a control.**

Every other document in this folder ends with a verification table. This document is where those tables become a suite: how the assertions are organized, which are automated and which are not, what blocks a release, and — the section that justifies the document's existence — which controls are *not* testable and what is done about them instead.

`../09_TESTING/` owns the general test strategy. This document owns the security-specific layer, and §3.4 states the division.

---

# 2. Scope

## In Scope

- Verification categories and their placement in the pyramid
- The release gate, including scanning the platform with itself
- Per-document assertion suites and their organization
- Shared adversarial corpora
- Static analysis and lint gates
- Dependency and supply-chain scanning
- Manual procedures with owners and cadence
- Controls that cannot be tested, and the compensating measures

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| General test strategy, tooling, coverage | `../09_TESTING/` |
| CI pipeline mechanics | `../09_TESTING/CI_PIPELINE.md` |
| Test data and factories | `../09_TESTING/TEST_DATA.md` |
| Load and performance testing | `../09_TESTING/LOAD_TESTING.md` |
| Incident procedures | `INCIDENT_RESPONSE.md` |

---

# 3. Verification Categories

```
┌────────────────────────────────────────────────────────────────┐
│ 1 · Static analysis            authoring time                   │
│     Prohibited constructs cannot enter the codebase.            │
│     Fastest feedback. Catches the mistake with context intact.  │
├────────────────────────────────────────────────────────────────┤
│ 2 · Unit assertions            per function                     │
│     Validators, redactors, encoders, hashers.                   │
├────────────────────────────────────────────────────────────────┤
│ 3 · Integration assertions     per boundary                     │
│     Database roles, Redis behaviour, permission enforcement.    │
├────────────────────────────────────────────────────────────────┤
│ 4 · Contract assertions        per endpoint, generated          │
│     Enumerated from the route table. New routes covered free.   │
├────────────────────────────────────────────────────────────────┤
│ 5 · Browser assertions         per rendered surface             │
│     The only layer that proves no script executed.              │
├────────────────────────────────────────────────────────────────┤
│ 6 · Self-scan                  per release                      │
│     InspectWP scans InspectWP. The release gate.                │
├────────────────────────────────────────────────────────────────┤
│ 7 · Manual procedures          scheduled                        │
│     What cannot be automated, with an owner and a cadence.      │
└────────────────────────────────────────────────────────────────┘
```

## 3.1 Layers 1 and 4 Do the Most Work

Static analysis catches a prohibited construct in the pull request, when the author still has context. A test catches it only if someone wrote a test for the new code — which is precisely the case where the mistake is most likely.

Generated contract assertions cover an endpoint the moment it is registered. `AUTHORIZATION.md` §15.1 makes the argument: hand-written cross-tenant tests cover the endpoints someone thought of, and the platform's endpoint set grows.

Both layers share a property the others lack: **they extend to new code without anyone remembering to extend them.**

## 3.2 Layer 5 Is Not Optional for Rendering Surfaces

Asserting that output *contains HTML entities* proves the escaping function ran. It does not prove no script executed.

Double-encoding, SVG-based vectors, and mutation XSS all produce output that looks escaped and executes anyway. `XSS.md` §14.1 requires a real browser and an assertion that no script ran and no network request was made — which tests the property rather than the implementation.

## 3.3 Layer 6 Is the Concrete Form of the Folder's Premise

`README.md` §2.1: a product that reports a missing `Content-Security-Policy` on a customer's site while lacking one has no argument to make.

§4 makes it a gate rather than an intention, because that is the only way it stays true.

## 3.4 Division With `../09_TESTING/`

| Question | Owner |
|----------|-------|
| How are tests organized, run, and reported? | `../09_TESTING/` |
| What coverage threshold applies? | `../09_TESTING/COVERAGE.md` |
| Which security assertions exist and why? | This document |
| What blocks a release for security reasons? | This document |
| How is the pipeline configured? | `../09_TESTING/CI_PIPELINE.md` |

Security assertions live in the same test suite and run in the same pipeline. This document specifies *what must be asserted*; `../09_TESTING/` specifies *how testing works*.

---

# 4. The Release Gate

## 4.1 The Blocking Conditions

```
Release candidate
      │
      ▼
① All security assertions pass                      ── fail ──► blocked
      │
      ▼
② Static analysis gates pass                        ── fail ──► blocked
      │
      ▼
③ No Critical or High dependency vulnerability
   without a documented exception                    ── fail ──► blocked
      │
      ▼
④ Secret scanning clean, working tree and history    ── fail ──► blocked
      │
      ▼
⑤ Deploy to staging
      │
      ▼
⑥ InspectWP scans its own staging domains
      │
      ▼
⑦ Any Critical or High finding?                     ── yes ───► blocked
      │
      ▼
⑧ Header, TLS, and CSP assertions against staging   ── fail ──► blocked
      │
      ▼
⑨ Security review complete for any feature
   touching auth, authz, secrets, crypto,
   or an outbound request path — ADR-019             ── fail ──► blocked
      │
      ▼
Release
```

## 4.2 Self-Scanning Uses the Product's Own Severity Model

`../00_OVERVIEW/01_PRD.md` §9 defines the risk levels. A Critical or High finding against InspectWP's own domains blocks a release; Medium and Low are tracked as issues.

The threshold is the same one applied to customers. Holding the platform to a laxer standard than its own recommendations would be the exact failure §3.3 exists to prevent.

## 4.3 The Scan Runs Against Staging, Not Production

Staging runs the release candidate. Production runs the previous release.

Scanning production would verify the last release, which is the wrong question. Staging must therefore be configured identically to production for every setting the scanner observes — headers, TLS, cookies, exposed paths — and `../10_DEPLOYMENT/PRODUCTION_CHECKLIST.md` records that as a requirement of the staging environment rather than a nice-to-have.

## 4.4 Findings Against Ourselves Are Real Findings

They are recorded as findings in the platform, with the same severity, the same knowledge base entry, and the same remediation guidance a customer would receive.

Not a separate report format, not a checklist. The platform's own security posture is tracked by the platform, which means the tooling gets exercised on a case its authors care about.

---

# 5. Static Analysis Gates

## 5.1 The Gates

| Gate | Prohibits | Document |
|------|-----------|----------|
| Query interpolation | An f-string, `%`, `.format()`, or `+` inside a query | `SQL_INJECTION.md` §13.1 |
| Unannotated `text()` | `text()` without an approval comment | `SQL_INJECTION.md` §8.4 |
| Unbounded string field | A Pydantic string without `max_length` | `INPUT_VALIDATION.md` §5.3 |
| Permissive request model | A request model without `extra="forbid"` | `INPUT_VALIDATION.md` §5.4 |
| Dangerous HTML | `dangerouslySetInnerHTML` with non-literal content | `XSS.md` §8.2 |
| DOM sinks | `innerHTML`, `outerHTML`, `document.write`, `eval` | `XSS.md` §8.1 |
| Escape disabling | `\|safe`, `\|raw`, `Markup()` in a template | `XSS.md` §5.4 |
| State-changing `GET` | A write inside a `GET` handler | `CSRF.md` §8.1 |
| Provider reachability | A provider client imported in the API layer | `SECRETS_MANAGEMENT.md` §9.4 |
| Context source declaration | A context builder reading an undeclared source | `../06_AI/CONTEXT_ENGINE.md` |
| Secret scanning | A high-entropy string matching a secret pattern | `SECRETS_MANAGEMENT.md` §6 |

## 5.2 Each Gate Corresponds to a Rule Someone Would Otherwise Have to Remember

The pattern is consistent: wherever a document says "never do X", there is a gate that fails CI on X.

A rule enforced only by review holds until the reviewer is busy, new, or looking at a 900-line diff. `README.md` §2.4's preference for structural controls applies to process as much as to code.

## 5.3 Three Gates Are Introspection Rather Than Grep

The unbounded-string, permissive-model, and provider-reachability gates inspect the *loaded application* rather than its source text.

Introspecting Pydantic models finds every field regardless of how it was declared — inherited, generated, or constructed dynamically. Walking the FastAPI dependency graph finds a provider client reachable through three layers of indirection that a grep would miss.

The general lesson: where the property is about the assembled system rather than the text, assert against the assembled system.

---

# 6. Shared Adversarial Corpora

## 6.1 Three Corpora

| Corpus | Contents | Applied At |
|--------|----------|-----------|
| **URL** | Schemes, private ranges, metadata endpoints, encodings, IPv4-mapped IPv6, redirect chains | Website registration, verification, scan re-validation, webhook registration |
| **Injection** | Script tags, event handlers, `javascript:` URLs, entity and double encodings, SVG vectors, CRLF, formula prefixes, delimiters, null bytes | All nine output destinations |
| **SQL** | Quote breaks, comment terminators, union attempts, boolean conditions, stacked statements | Every filter value, sort field, cursor, search term |

## 6.2 One Corpus Per Class, Applied Everywhere

`INPUT_VALIDATION.md` §12.1 and `OUTPUT_ENCODING.md` §15.1 both make the argument: a bypass discovered anywhere is added once, and every entry point is immediately tested against it.

Separate corpora per entry point is how one path acquires a gap the others do not have — and the path that acquires it is usually the newest one, which is the one nobody has thought about adversarially yet.

## 6.3 Corpora Grow and Never Shrink

An entry is added when:

| Trigger |
|---------|
| A bypass is discovered internally |
| A bypass is reported externally |
| A published technique appears against a comparable system |
| An incident involves a payload not already covered |

Entries are never removed. A payload that no longer works is a regression test proving it still does not.

## 6.4 The Injection Corpus Is Asserted Through a Browser

Per §3.2. Nine destinations, and the report HTML and application UI assertions run in a real browser with a listener that fails the test if any script executes or any network request is attempted.

---

# 7. Authentication Suite

`AUTHENTICATION.md` §13 and `PASSWORD_POLICY.md` §12 hold the assertion lists. The organization:

| Group | Focus |
|-------|-------|
| Timing uniformity | Known versus unknown email latency indistinguishable |
| Response uniformity | Reset, resend, and login bodies byte-identical |
| Refresh rotation | Reuse revokes the family and emits the event |
| Token type | A refresh token presented as a Bearer token is rejected |
| Revocation | Logout, suspension, password change, and role change all take effect |
| Cookie attributes | All four present; absent on non-auth paths |
| Credential changes | Current password required; all sessions revoked |
| Hashing | Parameters, floor enforcement, thread-pool execution, upgrade on login |
| Log hygiene | No token, hash, or password in a full-flow capture |

## 7.1 Timing Assertions Need Statistical Treatment

A single-sample latency comparison is noise. The assertion collects many samples for each path and compares distributions with a tolerance calibrated to CI variance.

A test that fails intermittently gets disabled, which is worse than not having it. `../09_TESTING/CI_PIPELINE.md` covers flake handling; the security requirement is that this assertion be statistically sound rather than merely present.

## 7.2 The Dummy Hash Parameter Assertion

`AUTHENTICATION.md` §4.4's second-order leak: if Argon2 parameters are raised without regenerating the dummy hash, the known and unknown paths diverge in cost again.

The assertion compares the dummy hash's encoded parameters against current configuration. Because the hash is generated at startup from that configuration, this should always pass — and it is asserted precisely because a future refactor could cache it across a parameter change.

---

# 8. Authorization Suite

`AUTHORIZATION.md` §15 holds the list.

## 8.1 The Cross-Tenant Sweep Is Generated

Every tenant-scoped route is enumerated from the FastAPI application. For each, the suite creates two tenants, creates a resource under the first, and asserts the second receives `404`.

## 8.2 A New Route Is Covered on Registration

The property that makes this suite hold as the surface grows. There is no per-endpoint test to write and therefore none to forget.

The complementary assertion: a route the sweep cannot classify as tenant-scoped or not fails the build. An unclassifiable route is one nobody has decided about.

## 8.3 The Administrator Assertion Is Explicit

`AUTHORIZATION.md` §11.4: an administrator requesting another user's finding receives `404`.

Asserted directly rather than inferred from the absence of a role branch, because it is the rule most likely to erode — a future contributor adding an administrative debugging capability would break it, and this assertion is what tells them.

## 8.4 Property-Based Listing Assertions

Rather than enumerating filter combinations, the suite generates random valid combinations and asserts that no listing ever returns a row belonging to another tenant.

`AUTHORIZATION.md` §9.1's invariant — filters narrow, never widen — is a property, and property-based testing is the technique that matches it. An enumerated set of combinations tests the ones someone imagined.

---

# 9. Interface Suite

`API_SECURITY.md` §15, `HEADERS.md` §11, `CSRF.md` §10, `RATE_LIMITING.md` §13.

| Group | Focus |
|-------|-------|
| Transport | Cleartext rejected on the API domain; HSTS present including on a proxy-generated `502` |
| CORS | Unlisted origins receive no header; suffix and prefix confusions rejected |
| Methods | `405` on absent mutations; `TRACE` rejected; `HEAD` mirrors `GET` authorization |
| Content type | `415` on non-JSON; multipart rejected on every endpoint |
| Bounds | Body, nesting, string, page size |
| Idempotency | Replay returns the original; changed body is `409`; keys are user-scoped |
| Errors | Fixed `500`; no internals in any response; no resolved IP in a blocked-URL error |
| Headers | Full set on both surfaces; nonce varies per request |
| Rate limits | Per-domain ceiling holds under coordinated accounts; fail-open logged |

## 9.1 Coordinated-Domain Testing Requires Concurrency

`RATE_LIMITING.md` §7.3's threat is twenty accounts targeting one domain. Asserting it needs twenty concurrent requests, not twenty sequential ones — a sequential test passes even with a broken atomic counter.

The same applies to the quota race in `AUTHORIZATION.md` §6.5. Both assertions are concurrency tests, and a sequential version of either is a test that cannot fail for the reason it exists.

## 9.2 Trusted Proxy Resolution Is Asserted Against a Synthetic Chain

`API_SECURITY.md` §12.4: a misconfigured trusted set produces no error and no symptom.

The assertion constructs an `X-Forwarded-For` chain with an attacker-supplied leading value and asserts the resolved client IP is the proxy-observed address. This is the highest-value assertion in the interface suite, because it is the only signal that the control works at all.

## 9.3 HSTS on a Proxy-Generated Error

`HEADERS.md` §9.1: when the application returns `502`, Nginx generates the response and application headers are absent.

The assertion stops the application and requests through the proxy. Easy to omit, and the gap it covers is a browser that never learns the HSTS policy because it only ever saw an outage.

---

# 10. Dependency and Supply Chain

## 10.1 Scanning

| Scope | Tool Class | Cadence |
|-------|-----------|---------|
| Python dependencies | Vulnerability database scan | Every push, plus daily |
| Node dependencies | Same | Every push, plus daily |
| Container base images | Image scan | Every build, plus weekly |
| Transitive dependencies | Included in both | Same |

## 10.2 The Gate

A Critical or High vulnerability blocks a release unless an exception is documented: why it does not apply, who approved it, and when it will be revisited.

An exception with an owner and a date is a decision. An unexplained suppression is an unpatched vulnerability with a checkbox.

## 10.3 Daily Scanning Matters More Than Per-Push

A dependency does not become vulnerable when the code changes; it becomes vulnerable when a disclosure is published.

Per-push scanning finds what was already known. Daily scanning finds what became known since the last release, which is the more common case for a project between releases.

## 10.4 Pinning and Lock Files

`../05_FRONTEND/ARCHITECTURE.md` §12 pins frontend dependencies; the backend uses a lock file.

Reproducible builds are the prerequisite for meaningful scanning: a scan of a floating dependency range tells you about a version that may not be what deploys.

## 10.5 `strict-dynamic` Makes This the Primary Supply-Chain Control

`HEADERS.md` §5.3 and `XSS.md` §8.3 both note that `strict-dynamic` lets a nonce-bearing script load any script it chooses — so CSP does not protect against a compromised dependency.

Pinning and scanning are therefore the control, not a supplement to CSP. Stating the dependency between the two documents matters, because someone reading only the CSP section might conclude the policy covers this.

---

# 11. Manual Procedures

Not everything is automatable. Each entry has an owner and a cadence, because a manual procedure without both is an intention.

| Procedure | Cadence | Owner |
|-----------|---------|-------|
| Storage credentials cannot list the bucket | Quarterly | Infrastructure |
| Backup restore into an isolated environment | Quarterly | Infrastructure |
| The backup key is absent from the backup host | Quarterly | Infrastructure |
| Signing key rotation, full procedure | Quarterly | Security |
| Storage key rotation via rewrapping | Annually | Security |
| Database and Redis credential rotation | Quarterly | Infrastructure |
| Staging and production secret fingerprints differ | Per deployment | Release |
| Argon2 parameter review against current hardware | Annually | Security |
| Threat model review | Semi-annually | Security |
| Corpus review against published techniques | Quarterly | Security |
| Incident response tabletop exercise | Semi-annually | Security |
| Access review — who holds production access | Quarterly | Security |
| Dependency exception review | Monthly | Engineering |

## 11.1 Rotation Procedures Are Practised, Not Just Documented

`JWT.md` §8.5 and `SECRETS_MANAGEMENT.md` §12.2 make the same point: a 256-bit key does not weaken in three months.

Quarterly rotation exists so the procedure is exercised while nothing is wrong. An emergency rotation performed for the first time during an incident is untested, and `INCIDENT_RESPONSE.md` §11 requires containment steps to be practised.

## 11.2 The Tabletop Exercise Is the Only Test of the Human Path

Every automated assertion tests a technical control. None tests whether the on-call engineer can find the runbook, whether the escalation contact answers, or whether the containment steps work under time pressure.

`INCIDENT_RESPONSE.md` §11 specifies the exercises. This is the procedure most likely to be skipped and the one whose absence is discovered at the worst moment.

## 11.3 The Access Review Closes a Gap Automation Cannot

Quarterly, the list of people with production configuration access is reviewed against the list of people who should have it.

`SECRETS_MANAGEMENT.md` §12.1 requires rotation within 24 hours of a departure. The review catches the case where that did not happen — which is what makes it a control rather than a formality.

---

# 12. Controls That Cannot Be Fully Verified

The section that justifies this document. Each of these is a real limit, and each has a compensating measure rather than a test.

## 12.1 Type-Level Gates Prove Execution, Not Quality

`../06_AI/AI_ARCHITECTURE.md` §13.3 states it: `ValidatedResponse` proves validation ran, not that the output is true.

| Compensating Measure |
|---------------------|
| An ongoing evaluation suite measuring grounding accuracy — `../06_AI/HALLUCINATION_PREVENTION.md` §11 |
| Alerting on a rising grounding-failure rate |
| The structural exclusion of findings and severities from AI schemas, which bounds the consequence |

## 12.2 DNS Rebinding Cannot Be Fully Closed

`INPUT_VALIDATION.md` §6.6: the window between the worker's resolution and the HTTP client's own resolution cannot be eliminated without breaking TLS SNI and virtual hosting.

| Compensating Measure |
|---------------------|
| The window is narrowed to milliseconds |
| Worker egress is network-restricted, so winning the race reaches nothing |
| `scan.target_now_private` alerts on any occurrence |

The network segmentation is verified by an integration assertion that a worker cannot reach an internal service — which tests the control that actually contains the gap, rather than the gap itself.

## 12.3 Credential Stuffing Is Detectable, Not Preventable

`AUTHENTICATION.md` §4.3 and `RATE_LIMITING.md` §6.3, until MFA ships in Phase 3.

| Compensating Measure |
|---------------------|
| Breached-password rejection narrows the input set |
| Aggregate denial alerting detects the pattern |
| `INCIDENT_RESPONSE.md` §7.2 is the playbook |
| MFA is scheduled, not hypothetical |

## 12.4 CSS Injection Remains Possible

`HEADERS.md` §5.4: `style-src 'unsafe-inline'` is required by the framework and the component libraries.

| Compensating Measure |
|---------------------|
| The residual risk is defacement and narrow-channel leakage, not code execution |
| `img-src` and `connect-src` bound the exfiltration channels |
| Revisited whenever the libraries support nonce-gated styles |

## 12.5 The Report Artifact Permits Inline Script

`XSS.md` §10.3: a nonce is meaningless in a file with no server.

| Compensating Measure |
|---------------------|
| `connect-src 'none'` and `img-src data:` leave an injection with nowhere to send data |
| Three independent escaping layers precede it |
| Browser-level assertions confirm no script runs and no request is made |

## 12.6 Redaction Is Pattern-Based

`PRIVACY.md` §6.6 and `../04_API/findings.md` §6.5: a credential in an unanticipated form may not match.

| Compensating Measure |
|---------------------|
| Two independent redaction passes |
| A 4 KiB evidence bound limits what is captured |
| Retention tied to the account |
| Access controls on evidence |
| The corpus grows as new secret formats are encountered |

## 12.7 No Audit Trail of Secret Access in Phase 1

`SECRETS_MANAGEMENT.md` §14.3: environment variables cannot provide it.

| Compensating Measure |
|---------------------|
| The access review in §11.3 |
| Rotation on departure within 24 hours |
| Startup fingerprint logging confirms which secret is loaded where |
| A secret manager in Phase 3 |

## 12.8 Stating Limits Is Itself a Control

A folder that claimed complete coverage would invite a false sense of security, and the first real incident would land on a team that believed the controls were exhaustive.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment not to exaggerate applies to InspectWP's assessment of its own security as much as to its findings about customer websites. §12 is that commitment discharged.

---

# 13. Rules

| Rule |
|------|
| Every control in this folder has an automated assertion or a manual procedure with an owner and a cadence |
| Rules stated as "never do X" have a static analysis gate that fails CI on X |
| Cross-tenant assertions are generated from the route table, not hand-written |
| A route the sweep cannot classify fails the build |
| Rendering-surface assertions run in a real browser |
| One corpus per attack class, applied at every relevant entry point |
| Corpora grow and never shrink |
| Concurrency-dependent controls are asserted with concurrent requests |
| Timing assertions are statistically sound, not single-sample |
| Properties are asserted with property-based tests, not enumerated cases |
| Where the property concerns the assembled system, assert against the assembled system |
| A Critical or High dependency vulnerability blocks a release absent a documented exception |
| Dependency scanning runs daily, not only on push |
| InspectWP scans its own staging domains before every release |
| A Critical or High self-scan finding blocks the release |
| Self-scan findings are recorded as findings in the platform |
| Staging matches production for every setting the scanner observes |
| Rotation procedures are practised on schedule |
| Incident response is exercised semi-annually |
| Production access is reviewed quarterly |
| Controls that cannot be verified are documented with compensating measures |

---

# 14. Assertion Index

Where each document's assertions live.

| Document | Section | Count |
|----------|---------|------:|
| `AUTHENTICATION.md` | §13 | 15 |
| `AUTHORIZATION.md` | §15 | 14 |
| `PASSWORD_POLICY.md` | §12 | 19 |
| `JWT.md` | §12 | 24 |
| `API_SECURITY.md` | §15 | 26 |
| `RATE_LIMITING.md` | §13 | 20 |
| `INPUT_VALIDATION.md` | §12 | 32 |
| `OUTPUT_ENCODING.md` | §15 | 20 |
| `SQL_INJECTION.md` | §13 | 19 |
| `XSS.md` | §14 | 21 |
| `CSRF.md` | §10 | 12 |
| `HEADERS.md` | §11 | 18 |
| `SECRETS_MANAGEMENT.md` | §16 | 24 |
| `ENCRYPTION.md` | §12 | 25 |
| `AUDIT_LOGGING.md` | §13 | 20 |
| `PRIVACY.md` | §14 | 27 |

## 14.1 Assertions Live With Their Reasoning

Each document holds its own assertions rather than centralizing them here.

An assertion separated from the threat it addresses becomes a test nobody understands, and a test nobody understands is deleted when it fails inconveniently. Keeping the assertion adjacent to the reasoning means the person who breaks it can see why it exists.

---

# 15. Summary

This document turns sixteen per-document verification tables into a suite, and organizes them across seven layers. Two of those layers do disproportionate work, and they share the property the others lack: they extend to new code without anyone remembering to extend them. Static analysis catches a prohibited construct in the pull request while the author still has context; generated contract assertions cover an endpoint the moment it is registered. Hand-written tests cover the cases someone thought of, which is exactly the wrong coverage model for a surface that grows.

Several assertions would pass for the wrong reason if written naively, and the document is specific about them. Timing uniformity needs distributions rather than single samples, or it becomes a flaky test that gets disabled — which is worse than absent. The per-domain ceiling and the quota boundary need genuinely concurrent requests, because a sequential version of either passes even with a broken atomic counter. Escaping needs a real browser and a listener that fails on any script execution, because double-encoding and SVG vectors produce output that looks escaped and runs anyway. And filter safety is a property — filters narrow, never widen — so it is asserted with generated combinations rather than an enumerated list someone imagined.

The release gate makes the folder's premise concrete. InspectWP scans its own staging domains before every release, using the product's own severity model, and a Critical or High finding blocks the release. The findings are recorded as findings in the platform with the same knowledge base entries a customer would get. That has a consequence for infrastructure: staging must match production for every setting the scanner observes, which becomes a requirement of the staging environment rather than a preference.

One dependency between documents is worth surfacing explicitly. `strict-dynamic` in the CSP means a nonce-bearing script can load any script it chooses, so the policy does not protect against a compromised dependency — which makes pinning and daily vulnerability scanning the primary supply-chain control rather than a supplement to CSP. Daily matters more than per-push, because a dependency becomes vulnerable when a disclosure is published, not when the code changes.

Finally, §12 exists because a folder claiming complete coverage would invite a false sense of security, and the first real incident would land on a team that believed the controls were exhaustive. Seven controls cannot be fully verified: type-level gates prove a check ran rather than that it was good enough; DNS rebinding cannot be closed without breaking TLS SNI; credential stuffing is detectable and not preventable until MFA; CSS injection remains possible; the report artifact permits inline script; redaction is pattern-based; and Phase 1 has no audit trail of secret access. Each has a compensating measure, and in the rebinding case the compensating measure — network segmentation — is what gets asserted, because it is the control that actually contains the gap. Stating these limits is the same no-exaggeration commitment the product applies to customer findings, turned on itself.

---

# 16. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `PASSWORD_POLICY.md`
- `JWT.md`
- `API_SECURITY.md`
- `RATE_LIMITING.md`
- `INPUT_VALIDATION.md`
- `OUTPUT_ENCODING.md`
- `SQL_INJECTION.md`
- `XSS.md`
- `CSRF.md`
- `HEADERS.md`
- `SECRETS_MANAGEMENT.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/findings.md`
- `../05_FRONTEND/ARCHITECTURE.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/CONTEXT_ENGINE.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../09_TESTING/CI_PIPELINE.md`
- `../09_TESTING/COVERAGE.md`
- `../09_TESTING/TEST_DATA.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../10_DEPLOYMENT/PRODUCTION_CHECKLIST.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Verification specification |
