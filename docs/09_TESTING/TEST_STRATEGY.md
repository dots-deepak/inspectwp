# InspectWP - Test Strategy

**Project:** InspectWP  
**Document:** Test Strategy  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the overall testing approach: what is tested at which level, when tests run, which environments exist, what blocks a release, what "done" means, and who owns what.

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §22 sets an 80% coverage minimum and §25–27 provide checklists. This document is the strategy those requirements sit inside.

The governing constraint, from `README.md` §2.1: reliability before velocity. A late feature is a cost; a wrong finding is a breach of the product's central promise.

---

# 2. Scope

## In Scope

- Level selection — what belongs where
- Shift-left practice
- Test environments
- Release gates
- Quality standards
- Definition of Done
- Automation strategy
- Test ownership
- Flaky test policy
- What is not automated

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Per-level practice | `UNIT_TESTING.md`, `INTEGRATION_TESTING.md`, `API_TESTING.md`, `FRONTEND_TESTING.md` |
| Coverage thresholds | `COVERAGE.md` |
| Pipeline configuration | `CI_PIPELINE.md` |
| Security assertion content | `../08_SECURITY/VERIFICATION.md` |
| Deployment | `../10_DEPLOYMENT/CI_CD.md` |

---

# 3. Level Selection

The most consequential decision in day-to-day testing is which level a given behaviour belongs at. Putting it too high makes the suite slow; too low makes it prove nothing.

## 3.1 The Decision

```
What is being verified?
      │
      ├── Pure logic — a rule, a validator, a calculation
      │       └──► UNIT · no I/O, no container, milliseconds
      │
      ├── Behaviour that depends on a real dependency
      │   — a constraint, a lock, a Lua script, a queue
      │       └──► INTEGRATION · real PostgreSQL and Redis
      │
      ├── The HTTP contract — status, shape, headers, codes
      │       └──► API · httpx against the ASGI app
      │
      ├── What a user perceives in one component
      │       └──► FRONTEND COMPONENT · RTL, queried by role
      │
      ├── A multi-step journey across pages and the API
      │       └──► E2E · Playwright, ~30 flows
      │
      ├── A latency or throughput target
      │       └──► PERFORMANCE or LOAD · scheduled, not per-push
      │
      └── A threat control
              └──► SECURITY · at whichever level the control lives
```

## 3.2 The Test That Would Fail

A useful heuristic: write the test at the **lowest level that would fail if the control were removed**.

If deleting a validator breaks a unit test, that is the right level — an E2E test would also fail, and it would take three hundred times as long to tell you. If deleting a row lock breaks nothing until two requests run concurrently against real PostgreSQL, then it is an integration test and no unit test can substitute.

`../04_API/RATE_LIMITING.md` §7.4's quota lock is the canonical case: it has no observable effect in a single-threaded test, so it belongs at integration with genuine concurrency.

## 3.3 Do Not Test the Same Thing Twice at Two Levels

A validation rule tested at unit level does not need a matching API test asserting the same rejection.

What the API test should assert instead is the *contract*: that the rejection produces `422` with the documented error envelope and the correct field name. That is a different property, and it is the one `../04_API/ERROR_HANDLING.md` §4.1 defines.

Duplication across levels inflates the suite and creates two places to update for one change.

---

# 4. Shift Left

```
Author's editor          type checker · lint · format
      │                  seconds
      ▼
Pre-commit hook          lint · format · secret scan
      │                  under 10 seconds
      ▼
Local run                unit tests for changed areas
      │                  under 30 seconds
      ▼
Pull request             full unit · integration · API · frontend
      │                  static analysis gates · coverage
      │                  under 12 minutes — CI_PIPELINE.md §9
      ▼
Merge to main            the above plus E2E
      │                  under 20 minutes
      ▼
Nightly                  performance · dependency scan · full E2E matrix
      │
      ▼
Release candidate        security gates · self-scan · staging assertions
      │                  §7
      ▼
Production
```

## 4.1 The Cheapest Layer Catches the Most

Type checking and lint catch a large share of defects before a test runs, at zero marginal cost.

`../08_SECURITY/VERIFICATION.md` §5 puts eleven security rules at this layer specifically because a gate that fires in the pull request reaches the author while they still hold the context — which is when a fix is cheapest and most likely to be correct.

## 4.2 Pre-Commit Must Stay Under Ten Seconds

A hook that takes thirty seconds gets bypassed with `--no-verify`, and then it protects nothing.

So pre-commit runs lint, format, and secret scanning only. Tests run in CI, where slowness is tolerable. `CI_PIPELINE.md` §4 covers the split.

## 4.3 Shift Left Does Not Mean Shift Everything Left

Running E2E on every commit would make the local loop unusable and would not find more defects — E2E finds integration problems between deployed pieces, which is a merge-time and release-time concern.

The principle is to run each check at the earliest point where it is *informative*, not the earliest point where it is *possible*.

---

# 5. Environments

| Environment | Purpose | Data | Persistence |
|-------------|---------|------|-------------|
| **Local** | Development | Factory-generated | Ephemeral, reset freely |
| **CI** | Automated verification | Factory-generated per run | Destroyed after the run |
| **Staging** | Release validation | Synthetic, seeded | Persistent, resettable |
| **Production** | Live | Customer | Persistent |

## 5.1 Staging Matches Production for Everything the Scanner Observes

`../08_SECURITY/VERIFICATION.md` §4.3 requires it, and the reason is specific: the release gate scans staging with InspectWP itself, so headers, TLS configuration, cookie attributes, and exposed paths must match production exactly.

A staging environment with a self-signed certificate or a relaxed CSP would fail the self-scan for reasons that have nothing to do with the release candidate, and the gate would be disabled within a month.

## 5.2 Production Data Never Leaves Production

`../08_SECURITY/PRIVACY.md` §9. No database copy in staging, none on a developer machine, none in a fixture, none in a screenshot attached to a bug report.

Every control in `../08_SECURITY/` applies to production and none of them applies to a copy someone made for debugging — which would contain customer email addresses and third-party evidence.

## 5.3 CI Uses Real Dependencies, Not Doubles

`testcontainers` provisions PostgreSQL and Redis per run. `INTEGRATION_TESTING.md` §4 covers it and `README.md` §7.1 gives the reasoning.

## 5.4 Staging Is Reset From Seeds, Not From Production

`TEST_DATA.md` §4 defines the seed set: a handful of accounts across plan tiers, projects, verified and unverified websites, completed and failed scans, findings across every severity, and generated reports.

Seeded data is reproducible and safe to discuss in a ticket. A production copy is neither.

---

# 6. Automation Strategy

## 6.1 What Runs When

| Suite | Trigger | Budget | Gates |
|-------|---------|-------:|:-----:|
| Type check and lint | Every push | 2 min | Yes |
| Static analysis gates | Every push | 2 min | Yes |
| Unit — backend | Every push | 3 min | Yes |
| Unit — frontend | Every push | 2 min | Yes |
| Integration | Every push | 5 min | Yes |
| API contract | Every push | 4 min | Yes |
| Frontend component | Every push | 3 min | Yes |
| OpenAPI contract diff | Every push | 1 min | Yes |
| Coverage thresholds | Every push | — | Yes |
| Secret scan | Every push | 1 min | Yes |
| Dependency scan | Every push, plus daily | 2 min | Yes |
| E2E | Merge to main; release | 8 min | Yes |
| Security suite | Merge to main; release | 6 min | Yes |
| Performance benchmarks | Nightly; release | 15 min | Release only |
| Load tests | Weekly; before a capacity change | 45 min | No |
| Self-scan | Release | 5 min | **Yes** |
| Manual procedures | Scheduled | — | Varies |

## 6.2 Parallelization Keeps the Pull Request Under Twelve Minutes

Suites run concurrently rather than sequentially, so the wall-clock cost is the slowest suite plus setup rather than the sum.

`CI_PIPELINE.md` §9 holds the budget. The number matters: a pull request check that takes forty minutes changes behaviour — people batch changes, stop waiting for green, and merge on optimism.

## 6.3 Daily Dependency Scanning Is Separate From Per-Push

A dependency becomes vulnerable when a disclosure is published, not when the code changes.

`../08_SECURITY/VERIFICATION.md` §10.3 makes the argument: per-push scanning finds what was already known, and daily scanning finds what became known since the last commit — which is the more common case for a project between releases.

---

# 7. Release Gates

## 7.1 The Gates

```
Release candidate on staging
      │
      ▼
① Every gating suite green                          ── fail ──► blocked
      │
      ▼
② Coverage thresholds met per area                  ── fail ──► blocked
      │
      ▼
③ No Critical or High dependency vulnerability
   without a documented exception                    ── fail ──► blocked
      │
      ▼
④ Secret scan clean — tree and full history          ── fail ──► blocked
      │
      ▼
⑤ OpenAPI diff shows no unapproved breaking change   ── fail ──► blocked
      │
      ▼
⑥ Performance benchmarks within budget               ── fail ──► blocked
      │
      ▼
⑦ InspectWP self-scan: no Critical or High finding   ── fail ──► blocked
      │
      ▼
⑧ Security review complete for any feature touching
   auth, authz, secrets, crypto, or outbound requests ── fail ──► blocked
      │
      ▼
⑨ Migrations tested forward and backward on a
   production-sized dataset                           ── fail ──► blocked
      │
      ▼
Release approved
```

## 7.2 A Gate Blocks; It Does Not Warn

The distinction that determines whether any of this is real.

A warning is read for two weeks and then filtered. A blocked release is fixed. `CI_PIPELINE.md` §8 has no soft-fail category — a check is either gating or informational, and informational checks are explicitly labelled so nobody mistakes one for the other.

## 7.3 Gate ⑦ Is the Platform's Own Standard

`../08_SECURITY/VERIFICATION.md` §4. InspectWP scans its own staging domains using the product's own severity model, and a Critical or High finding blocks the release.

`../08_SECURITY/README.md` §2.1: a product that reports a missing `Content-Security-Policy` on a customer's site while lacking one has no argument to make. Making it a gate rather than an intention is the only way that stays true.

## 7.4 Gate ⑤ Enforces the Contract as a Contract

`ADR-018` commits the OpenAPI document. `../04_API/VERSIONING.md` §7 defines what constitutes a breaking change, and `../04_API/openapi.md` §9 specifies the diff against the committed baseline.

A removed field, a narrowed type, a new required parameter, or a changed status code fails the gate. An approved break requires a version decision, not a merge.

## 7.5 Gate ⑨ Tests Migrations Both Directions

A forward migration that works and a rollback that does not is a deployment with no escape route.

`INTEGRATION_TESTING.md` §5 runs each migration forward, then backward, then forward again against a dataset sized like production — because a migration that is instant on a hundred rows can lock a table for minutes on a million, and that is a production incident rather than a test failure.

## 7.6 Exceptions Require an Owner and a Date

Any gate may be overridden by a documented exception naming who approved it, why, and when it will be revisited.

`../08_SECURITY/VERIFICATION.md` §10.2 applies the same rule to dependency findings. An exception with an owner and a date is a decision; an unexplained override is a gate that no longer exists.

---

# 8. Quality Standards

| Standard | Requirement |
|----------|-------------|
| Backend coverage | ≥80% overall, ≥95% on scanner rules and scoring |
| Frontend coverage | ≥75% overall, ≥90% on hooks and utilities |
| API coverage | Every endpoint has contract tests; every error code is asserted |
| Every scanner rule | Positive, negative, and ambiguous fixtures |
| Every endpoint | Authentication, authorization, validation, and success asserted |
| Every form | Validation, submission, and error rendering asserted |
| Every security control | An assertion or a named manual procedure |
| Flake rate | Under 0.5% of runs |
| Pull request duration | Under 12 minutes |
| Full suite duration | Under 20 minutes |
| Test-to-code ratio | Informational, not enforced |

`COVERAGE.md` §4 holds the per-area thresholds and the reasoning for each.

## 8.1 Coverage Is a Floor With Two Raised Areas

Eighty percent overall, and ninety-five on scanner rules and scoring.

The raised areas are where a defect is a wrong claim about a customer's website rather than a broken feature — `README.md` §8.1. `COVERAGE.md` §5 sets them, and §9 explains why coverage is reported per area rather than as a single number that averages the important parts into the unimportant ones.

## 8.2 Test-to-Code Ratio Is Reported and Not Enforced

A ratio target incentivizes writing many shallow tests. Coverage plus the per-area requirements above already constrain the shape.

---

# 9. Definition of Done

A change is done when all of the following hold.

| Item |
|------|
| The behaviour is implemented |
| Unit tests cover the logic, including edge and error cases |
| Integration tests cover any new dependency interaction |
| API contract tests cover any new or changed endpoint |
| Frontend tests cover any new component, hook, or form |
| A security assertion exists for any new control — `ADR-019` |
| A regression baseline is updated if a pinned output changed, with justification |
| Coverage thresholds still pass |
| The relevant documentation is updated |
| The OpenAPI document is regenerated if the API changed |
| A migration exists and has been tested both directions if the schema changed |
| No new flaky test was introduced |
| A security review is complete if the change touches auth, authz, secrets, crypto, or an outbound request path |

## 9.1 A Change Without a Test Is Not Done

`README.md` §2.4. Not process purity: a test written a week later is written by someone who has forgotten which edge cases were considered, so it covers the happy path and raises coverage without lowering risk.

## 9.2 Changing a Regression Baseline Requires Justification

`REGRESSION_TESTING.md` §4. A pinned baseline — a severity mapping, a score for a known input, a report structure — changes only with a stated reason recorded in the pull request.

Otherwise a baseline update becomes the reflexive fix for a failing test, and the pin stops meaning anything. Which is the whole value of pinning it.

## 9.3 Documentation Is Part of Done

`ADR-020`'s documentation-first principle. A behaviour change that contradicts `../04_API/` or `../02_SCANNER/` leaves the documentation wrong, and the documentation is the source of truth for the next person.

---

# 10. Ownership

| Area | Owner | Reviewer |
|------|-------|----------|
| Scanner rule tests | The rule's author | Scanner maintainer |
| Backend unit and integration | The change's author | Backend maintainer |
| API contract | The endpoint's author | API maintainer |
| Frontend component and E2E | The change's author | Frontend maintainer |
| Security assertions | The control's author | Security engineering |
| Performance benchmarks | Whoever changes a hot path | Backend maintainer |
| Load tests | Infrastructure | Engineering lead |
| Test infrastructure and fixtures | Engineering lead | — |
| Flaky test triage | Weekly rotation | — |
| Manual procedures | Named per procedure | Security engineering |

## 10.1 The Author Owns the Test

Not a separate QA function. The person who wrote the behaviour knows which edge cases exist and which shortcuts were taken.

A test written by someone else covers the specification; a test written by the author covers the specification *and* the parts they were unsure about — which is where defects live.

## 10.2 Flaky Triage Rotates

A weekly rotation, because unowned flakiness accumulates until the suite is untrustworthy.

The rotation makes it one person's explicit job for one week, which is enough to keep the flake rate near zero and small enough not to be a burden.

## 10.3 Security Assertions Are Reviewed by Security Engineering

The control's author writes the assertion; security engineering reviews whether it tests the property or the implementation.

`README.md` §2.5's distinction is easy to get wrong from inside the implementation, and `../08_SECURITY/XSS.md` §14.1 is the standing example.

---

# 11. Flaky Tests

## 11.1 A Flaky Test Is a Defect

Not an annoyance to re-run around.

`README.md` §2.3: flakiness teaches the team to re-run rather than investigate, and then the first genuine failure gets re-run too. That failure mode is silent and it removes the suite's value entirely.

## 11.2 The Policy

| Step | Timeline |
|------|----------|
| Detected — a failure that passes on retry | Immediately |
| Recorded with the failing output | Same day |
| Quarantined — excluded from gating, still run and reported | Within 1 day |
| Root-caused and fixed, or deleted | Within 1 week |

## 11.3 Deletion Is an Acceptable Outcome

A test nobody can make deterministic within a week is providing less value than the noise it generates.

Deleting it and recording what is now unverified is more honest than a permanently quarantined test that everybody ignores while it appears in the count.

## 11.4 The Common Causes Are Removed Structurally

`TEST_DATA.md` §9:

| Cause | Removal |
|-------|---------|
| Real clock | An injected clock; `../04_API/API_GUIDELINES.md` timestamps are provided |
| Real network | All outbound calls stubbed |
| Shared mutable state | Transaction rollback per test |
| Ordering dependence | Random test order in CI |
| Unawaited async work | Explicit waits, never sleeps |
| Container startup races | Readiness probes before the first test |

Random ordering in CI is the one that finds ordering dependence rather than tolerating it.

---

# 12. What Is Not Automated

Stated explicitly, because an unnamed manual step is an unperformed one.

| Procedure | Cadence | Owner |
|-----------|---------|-------|
| Backup restore into an isolated environment | Quarterly | Infrastructure |
| The backup key is absent from the backup host | Quarterly | Infrastructure |
| Storage credentials cannot list the bucket | Quarterly | Infrastructure |
| Signing key rotation, end to end | Quarterly | Security |
| Storage key rotation via rewrapping | Annually | Security |
| Staging and production secret fingerprints differ | Per deployment | Release |
| Argon2 parameter review against current hardware | Annually | Security |
| Threat model review | Semi-annually | Security |
| Incident response tabletop | Semi-annually | Security |
| Production access review | Quarterly | Security |
| Exploratory testing of a new feature | Per feature | The author |
| Visual review of report output | Per report change | Frontend |
| Screen reader pass on a new page | Per page | Frontend |

`../08_SECURITY/VERIFICATION.md` §11 holds the security subset; this table is the full list.

## 12.1 Visual and Screen Reader Passes Resist Automation

`FRONTEND_TESTING.md` §9 automates what can be automated — axe-core catches roughly a third of accessibility defects, and snapshot tests catch structural regressions.

Neither catches a heading order that is technically valid and incomprehensible, or a focus order that jumps across a form. `../05_FRONTEND/ACCESSIBILITY.md` §12.2 makes the same point about contrast: manual verification happens once and then decays, so it needs a cadence rather than a good intention.

## 12.2 Exploratory Testing Finds a Different Class of Defect

Automated tests verify what someone thought to assert. Exploratory testing finds what nobody thought about.

It is required per feature and is not a gate, because gating on an open-ended activity produces a checkbox rather than an investigation.

---

# 13. Rules

| Rule |
|------|
| Write a test at the lowest level that would fail if the control were removed |
| Do not verify the same behaviour at two levels; verify different properties |
| Pre-commit stays under 10 seconds |
| Pull request checks stay under 12 minutes |
| Run each check at the earliest point where it is informative |
| CI uses real PostgreSQL and real Redis |
| Staging matches production for everything the self-scan observes |
| Staging is reset from seeds, never from a production copy |
| Production data never leaves production |
| A gate blocks; there is no soft-fail category |
| Every gate exception names an owner, a reason, and a revisit date |
| Migrations are tested forward and backward on a production-sized dataset |
| Coverage is reported per area, not as one number |
| A change without a test is not done |
| A regression baseline change requires a recorded justification |
| Documentation is part of Done |
| The author owns the test |
| Security assertions are reviewed by security engineering |
| A flaky test is a defect: quarantined in 1 day, resolved in 1 week |
| Deleting an unfixable flaky test is acceptable and is recorded |
| CI runs tests in random order |
| Manual procedures have a named owner and a cadence |

---

# 14. Summary

The strategy rests on one decision made repeatedly: which level a behaviour belongs at. The heuristic is to write the test at the **lowest level that would fail if the control were removed** — deleting a validator breaks a unit test, so an E2E test for it is three hundred times slower and no more informative. The corollary matters just as much: do not verify the same behaviour twice at two levels. A validation rule tested at unit level should be joined by an API test asserting the *contract* — `422` with the documented envelope and field name — not the same rejection again.

Shift-left is applied with a limit. Type checking and eleven static analysis gates run in the pull request because they reach the author while the context is still fresh, which is when a fix is cheapest and most likely to be right. But E2E does not run on every commit: the principle is to run each check at the earliest point where it is *informative*, not the earliest point where it is *possible*. And pre-commit stays under ten seconds, because a thirty-second hook gets bypassed with `--no-verify` and then protects nothing.

Nine release gates, and two are worth naming. The self-scan gate points InspectWP at its own staging domains using the product's own severity model, which is the concrete form of the claim that a security product must follow its own advice — and it forces staging to match production for every observable setting, or the gate fails for irrelevant reasons and gets disabled within a month. The migration gate tests forward *and* backward on a production-sized dataset, because a migration that is instant on a hundred rows can lock a table for minutes on a million, and a forward migration without a working rollback is a deployment with no escape route.

The single structural rule that makes any of it real is that a gate blocks rather than warns. There is no soft-fail category, because a warning is read for two weeks and then filtered. Exceptions are permitted and must name an owner, a reason, and a revisit date — an exception with those three things is a decision, and one without them is a gate that no longer exists.

Two ownership choices follow from where knowledge lives. The author owns the test, not a separate QA function, because a test written by someone else covers the specification while a test written by the author also covers the parts they were unsure about — which is where defects are. And security assertions get a second review from security engineering, because the property-versus-implementation distinction is genuinely hard to see from inside the code you just wrote.

Finally, flakiness is treated as a defect with a one-day quarantine and a one-week resolution, and deletion is an acceptable resolution. A permanently quarantined test that everyone ignores while it appears in the count is less honest than removing it and recording what is now unverified. The same honesty applies to §12's list of thirteen procedures nobody automates: an unnamed manual step is an unperformed one.

---

# 15. Related Documents

- `README.md`
- `UNIT_TESTING.md`
- `INTEGRATION_TESTING.md`
- `API_TESTING.md`
- `FRONTEND_TESTING.md`
- `SECURITY_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `LOAD_TESTING.md`
- `REGRESSION_TESTING.md`
- `TEST_DATA.md`
- `CI_PIPELINE.md`
- `COVERAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/VERSIONING.md`
- `../04_API/openapi.md`
- `../05_FRONTEND/ACCESSIBILITY.md`
- `../08_SECURITY/README.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/XSS.md`
- `../10_DEPLOYMENT/CI_CD.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Test Strategy |
