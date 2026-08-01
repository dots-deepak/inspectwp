# InspectWP - CI Pipeline

**Project:** InspectWP  
**Document:** Continuous Integration Pipeline  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Every gate defined across this folder and `../08_SECURITY/` runs here. This document specifies the stages, their triggers, their budgets, and — the part that determines whether any of it works — the distinction between a gate and a warning.

`TEST_STRATEGY.md` §7.2 states it: **a gate blocks; there is no soft-fail category.** A warning is read for two weeks and then filtered.

The pipeline has one hard constraint that shapes its structure. A pull request check must complete in **under twelve minutes**, because a forty-minute check changes behaviour — people batch changes, stop waiting for green, and merge on optimism. Everything about parallelization in §9 exists to hold that number.

`../10_DEPLOYMENT/CI_CD.md` covers what happens after this pipeline passes.

---

# 2. Scope

## In Scope

- Trigger model
- Stage definitions and ordering
- Pre-commit hooks
- Linting, formatting, and type checking
- Static analysis gates
- Test stages
- Coverage gates
- Security scanning
- Build validation
- Deployment gates
- Parallelization and budgets
- Caching
- Artifacts
- Flake handling

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| What is tested | The per-level documents |
| Coverage thresholds | `COVERAGE.md` |
| Security assertion content | `../08_SECURITY/VERIFICATION.md` |
| Deployment mechanics | `../10_DEPLOYMENT/CI_CD.md` |
| Release procedure | `../10_DEPLOYMENT/RELEASE_PROCESS.md` |

---

# 3. Triggers

| Trigger | Runs |
|---------|------|
| Pre-commit, local | Lint, format, secret scan |
| Push to a branch | Fast stages only |
| Pull request | The full gating suite — §5 |
| Merge to `main` | The gating suite plus E2E and security |
| Nightly | Performance, full E2E matrix, dependency scan |
| Weekly | Load tests |
| Release tag | Everything, plus the self-scan |
| Manual | Any stage, on demand |

## 3.1 Push and Pull Request Differ

A push to a feature branch runs lint, type check, and unit tests — under five minutes, enough to catch obvious breakage.

The full suite runs on pull request, because that is where a merge decision is made. Running everything on every push to every branch would multiply CI cost for no additional decision quality.

## 3.2 Nightly Exists Because Some Checks Are Too Slow to Gate

Performance benchmarks take fifteen minutes and the full browser matrix another eight. `TEST_STRATEGY.md` §6.1 places both nightly.

A regression is then attributable to at most one day of merges, which is narrow enough to identify without paying the cost per push.

## 3.3 Daily Dependency Scanning Runs Independently of Code Changes

`../08_SECURITY/VERIFICATION.md` §10.3. A dependency becomes vulnerable when a disclosure is published, not when the code changes.

The nightly run therefore scans regardless of whether anything merged that day, which is the case that per-push scanning structurally cannot cover.

---

# 4. Pre-Commit

## 4.1 Under Ten Seconds

| Hook | Purpose |
|------|---------|
| Formatter | Consistent formatting |
| Linter, fast rules only | Obvious defects |
| Secret scan on staged files | `../08_SECURITY/SECRETS_MANAGEMENT.md` §6 |
| Large file rejection | Accidental artifact commits |
| Merge conflict marker check | — |
| Trailing whitespace and end-of-file | — |

## 4.2 The Time Limit Is the Design Constraint

`TEST_STRATEGY.md` §4.2: a thirty-second hook gets bypassed with `--no-verify`, and a bypassed hook protects nothing.

So tests do not run pre-commit. They run in CI, where slowness is tolerable and bypass is impossible.

## 4.3 Pre-Commit Is Advisory; CI Is Authoritative

Every pre-commit check runs again in CI. A developer without hooks installed, or one who bypassed them, is caught at the pull request.

Treating pre-commit as the enforcement point would make correctness depend on local configuration — which nobody can verify.

---

# 5. Stages

```
┌─────────────────────────────────────────────────────────────────┐
│ Stage 0 · Setup                                          ~40 s   │
│ Checkout · restore caches · install                              │
└─────────────────────────────────────────────────────────────────┘
                    │
      ┌─────────────┴─────────────┬─────────────┬─────────────┐
      ▼                           ▼             ▼             ▼
┌───────────┐            ┌──────────────┐ ┌──────────┐ ┌──────────┐
│ Stage 1   │            │ Stage 2      │ │ Stage 3  │ │ Stage 4  │
│ Static    │            │ Backend      │ │ Frontend │ │ Contract │
│           │            │              │ │          │ │          │
│ format    │            │ unit    3m   │ │ unit 2m  │ │ openapi  │
│ lint      │            │ integ   5m   │ │ comp 3m  │ │ diff 1m  │
│ types     │            │ api     4m   │ │ a11y 1m  │ │          │
│ 11 gates  │            │              │ │          │ │ route    │
│ secrets   │            │ containers   │ │ jsdom    │ │ parity   │
│      2m   │            │              │ │          │ │          │
└───────────┘            └──────────────┘ └──────────┘ └──────────┘
      │                           │             │             │
      └─────────────┬─────────────┴─────────────┴─────────────┘
                    ▼
┌─────────────────────────────────────────────────────────────────┐
│ Stage 5 · Coverage                                        ~30 s  │
│ Merge reports · per-area gates · diff coverage                   │
└─────────────────────────────────────────────────────────────────┘
                    │
      ┌─────────────┴─────────────┐
      ▼                           ▼
┌───────────────┐        ┌──────────────────┐
│ Stage 6       │        │ Stage 7          │
│ Dependencies  │        │ Build            │
│      2m       │        │      3m          │
└───────────────┘        └──────────────────┘
                    │
                    ▼
        ═══ Pull request complete · ≤12 min ═══
                    │
                    ▼  (merge to main, and release)
┌─────────────────────────────────────────────────────────────────┐
│ Stage 8 · E2E                                              8m    │
├─────────────────────────────────────────────────────────────────┤
│ Stage 9 · Security suite                                   6m    │
└─────────────────────────────────────────────────────────────────┘
                    │
                    ▼  (release only)
┌─────────────────────────────────────────────────────────────────┐
│ Stage 10 · Performance benchmarks                         15m    │
├─────────────────────────────────────────────────────────────────┤
│ Stage 11 · Migration forward and backward                  5m    │
├─────────────────────────────────────────────────────────────────┤
│ Stage 12 · Self-scan against staging                       5m    │
└─────────────────────────────────────────────────────────────────┘
```

## 5.1 Stages 1–4 Run Concurrently

`TEST_STRATEGY.md` §6.2. Wall-clock cost is the slowest branch plus setup, not the sum.

Stage 2 at twelve minutes of internal work is the critical path, and §9.2 subdivides it further to stay inside the budget.

## 5.2 Static Analysis Runs First and Reports Fastest

Two minutes, and it fails on the cheapest class of defect.

`TEST_STRATEGY.md` §4.1: a gate that fires quickly reaches the author while they still hold the context. Running static analysis in parallel with tests rather than before them means a formatting failure and a test failure are both known at the two-minute mark, so an author fixes both in one pass.

## 5.3 Stages 8 and 9 Do Not Gate the Pull Request

E2E and the security suite run on merge to `main` and at release, not on every pull request.

The trade is explicit: a defect they would catch reaches `main` and is caught within twenty minutes rather than being blocked at the pull request. That is acceptable because `main` is not production — `../10_DEPLOYMENT/CI_CD.md` requires a passing `main` build before staging deployment — and it keeps the pull request check inside twelve minutes.

## 5.4 Stage 12 Is the Platform's Own Standard

`../08_SECURITY/VERIFICATION.md` §4 and `TEST_STRATEGY.md` §7.3. InspectWP scans its own staging domains, and a Critical or High finding blocks the release.

It runs last because it requires a deployed candidate.

---

# 6. Static Analysis

## 6.1 Formatting and Linting

| Check | Scope |
|-------|-------|
| Python formatting | Enforced, not suggested |
| Python linting | Including import ordering and unused code |
| Type checking | Strict mode; no untyped definitions |
| TypeScript type checking | Strict mode; `noUncheckedIndexedAccess` |
| ESLint | Including the security rules in §6.2 |
| Prettier | Enforced |
| Markdown linting | Documentation consistency |

## 6.2 The Eleven Security Gates

`../08_SECURITY/VERIFICATION.md` §5, implemented per `SECURITY_TESTING.md` §8.

| Gate | Mechanism |
|------|-----------|
| Query interpolation | AST analysis |
| Unannotated `text()` | AST plus comment inspection |
| Unbounded string field | Pydantic introspection |
| Permissive request model | Pydantic introspection |
| `dangerouslySetInnerHTML` on non-literals | ESLint |
| DOM sinks | ESLint |
| Template escape disabling | Pattern match |
| State-changing `GET` | AST analysis |
| Provider reachable from the API | Dependency graph walk |
| Undeclared context source | Decorator introspection |
| Secret patterns | Entropy and pattern scan, full history |

## 6.3 Three Gates Need the Application Loaded

`../08_SECURITY/VERIFICATION.md` §5.3. The Pydantic gates and the provider-reachability gate introspect the assembled application rather than searching source text.

Introspection finds an inherited or dynamically-constructed field that a grep would miss, and finds a provider client reachable through three layers of indirection.

The cost is that these gates need an import of the application, so they run in Stage 1 with dependencies installed rather than as a pure text pass.

## 6.4 Secret Scanning Covers Full History

`../08_SECURITY/SECRETS_MANAGEMENT.md` §6.3. A secret committed and later removed is still retrievable.

A full-history scan is slower and is cached: the scan records the last-verified commit and only scans new history on subsequent runs, with a complete re-scan nightly.

## 6.5 Type Checking Is a Security Gate in Two Places

`../06_AI/AI_ARCHITECTURE.md` §13.2's `RedactedPrompt` and `ValidatedResponse` are enforced by the type checker.

A change that passes an unredacted string to a provider fails type checking, not a test. That makes the type check stage a security gate rather than only a quality one — and it is why strict mode with no untyped definitions is non-negotiable: an untyped function is a hole in that enforcement.

---

# 7. Test and Coverage Stages

## 7.1 Backend Stage Composition

| Sub-stage | Duration | Dependencies |
|-----------|---------:|--------------|
| Unit | 3 min | None |
| Integration | 5 min | PostgreSQL, Redis containers |
| API contract | 4 min | Same containers |

Integration and API share containers within one job to avoid provisioning twice.

## 7.2 Random Test Ordering

`TEST_DATA.md` §11.3. Order is randomized and the seed is printed.

A failure is reproducible with `-p no:randomly --randomly-seed=<n>`, so the flakiness this surfaces is diagnosable rather than merely visible.

## 7.3 Parallel Workers

Backend tests run across four workers, each with its own PostgreSQL schema and Redis prefix — `INTEGRATION_TESTING.md` §4.3.

Tests requiring genuine concurrency across connections — the quota lock, the per-domain ceiling — are marked and run in a serial group, because they need multiple real connections and cannot share the transaction-rollback fixture per `TEST_DATA.md` §10.4.

## 7.4 Coverage Gates

`COVERAGE.md` §5 and §7.

```
Merge backend and frontend coverage reports
      │
      ▼
Per-area branch coverage thresholds        ── any below ──► fail
      │
      ▼
Overall thresholds: backend 85% · frontend 80%  ── below ──► fail
      │
      ▼
Diff coverage ≥90% on changed lines        ── below ──► fail, naming lines
      │
      ▼
Uncovered branches in 95% areas listed in the summary
```

## 7.5 Per-Area Gating Is Configured Explicitly

`COVERAGE.md` §6.1: an overall figure averages critical areas into trivial ones.

The configuration enumerates each area with its threshold rather than applying one global number, and a new source directory without a threshold entry fails the stage — the same forcing pattern as `API_TESTING.md` §11.2's unclassified route.

---

# 8. Gate Policy

## 8.1 Two Categories, Not Three

| Category | Behaviour |
|----------|-----------|
| **Gate** | Fails the build |
| **Informational** | Reported, labelled, never fails |

There is no soft-fail, no warning-that-should-be-fixed, no "known failure" list.

## 8.2 Why Three Categories Collapse Into Two

A middle category is where checks go to be ignored. A warning that nobody must act on is read until it becomes familiar, and then it is not read at all — at which point it consumes CI time and provides nothing.

Anything worth checking is either worth blocking on or worth reporting without pretending it is urgent.

## 8.3 The Informational Set

| Check | Why Not a Gate |
|-------|----------------|
| Bundle size trend | Absolute size is gated; the trend is context |
| Test count and duration trends | Diagnostic |
| p99 latency | p95 gates; p99 is diagnostic |
| Provider latency | Outside our control |
| AI grounding accuracy | Provider-dependent; a trend |
| Coverage in areas above threshold | The threshold gates |
| Dependency findings below High | Tracked, not blocking |

## 8.4 Exceptions Are Recorded, Never Configured Away

`TEST_STRATEGY.md` §7.6. A gate override requires a pull request comment naming who approved it, why, and when it will be revisited.

The override is not a configuration change. Adding an ignore rule to a configuration file makes the exception permanent and invisible; a recorded override is visible in the pull request and expires with it.

## 8.5 Repeated Overrides Are a Signal

If the same gate is overridden three times in a quarter, either the gate is wrong or the codebase has a systemic problem.

Reviewed monthly with the dependency exception list — `TEST_STRATEGY.md` §10.

---

# 9. Budgets and Parallelization

## 9.1 The Budgets

| Trigger | Budget | Consequence of Exceeding |
|---------|-------:|--------------------------|
| Pre-commit | 10 s | Hooks get bypassed |
| Push | 5 min | Feedback loop degrades |
| **Pull request** | **12 min** | Batching, merging on optimism |
| Merge to `main` | 20 min | Slower defect attribution |
| Nightly | 60 min | Overlaps the working day |
| Release | 45 min | Release friction |

## 9.2 Holding Twelve Minutes

```
Setup                  40 s   ── cached
      │
      ├── Static        2 min  ──┐
      ├── Backend       9 min  ──┤ concurrent
      ├── Frontend      4 min  ──┤
      └── Contract      1 min  ──┘
                        │
                        ▼  max = 9 min
Coverage                30 s
                        │
      ├── Dependencies  2 min ──┐ concurrent
      └── Build         3 min ──┘
                        │
                        ▼  max = 3 min
                     ≈ 13 min
```

Thirteen exceeds the budget, so the backend stage splits further: unit tests in one job, integration and API in another. Backend wall-clock drops to five minutes and the total to roughly nine.

The point is that the budget drives the job topology, not the reverse.

## 9.3 Caching

| Cached | Key |
|--------|-----|
| Python dependencies | Lock file hash |
| Node dependencies | Lock file hash |
| Playwright browsers | Version |
| Docker layers | Dockerfile plus lock file hashes |
| Next.js build cache | Lock file plus source hash |
| Container images | Version tags |
| Secret scan history | Last-verified commit |

## 9.4 A Cache Miss Must Not Break the Budget

A cold cache adds roughly three minutes. That takes a nine-minute run to twelve, which is at the limit rather than over it.

Designing for the warm case only means the first run after a dependency update blows the budget, and that is precisely when the pull request is most likely to need iteration.

## 9.5 Container Images Are Pinned by Digest

`INTEGRATION_TESTING.md` §4.5 requires version parity with production.

Pinning by digest rather than by tag means a tag being repointed upstream cannot silently change the database version under the test suite — which would produce a test failure with no corresponding code change and no obvious cause.

---

# 10. Artifacts

| Artifact | Retention | Purpose |
|----------|----------:|---------|
| Test results, JUnit XML | 30 days | History and flake tracking |
| Coverage HTML | 30 days | Investigation |
| Coverage XML | 30 days | Tooling |
| Playwright traces on failure | 14 days | E2E diagnosis |
| Playwright screenshots and video on failure | 14 days | Same |
| Benchmark results | 1 year | Trend analysis |
| Dependency scan reports | 90 days | Audit trail |
| The generated OpenAPI document | Per commit | Contract history |
| Self-scan findings | Permanent, in the platform | §11.3 |
| Build logs | 30 days | — |

## 10.1 Playwright Traces Only on Failure

A trace is large. Retaining one per test per run would consume storage for no benefit, since a passing test's trace is never examined.

On failure a trace contains the full DOM, network activity, and console output at each step — which is usually enough to diagnose without reproducing locally.

## 10.2 Benchmark Results Are Retained for a Year

`PERFORMANCE_TESTING.md` §11.5: the trend matters more than any single run, and a gradual drift needs many data points to detect.

Thirty days would not span enough releases to see it.

## 10.3 Self-Scan Findings Live in the Platform, Not in CI

`../08_SECURITY/VERIFICATION.md` §4.4. They are recorded as findings with the same severity, knowledge base entry, and remediation guidance a customer receives.

Which means they persist beyond CI artifact retention and appear in the same interface engineers use for customer support — exercising the tooling on a case its authors care about.

---

# 11. Deployment Gates

## 11.1 The Handoff

```
Pull request green
      │
      ▼
Merge to main
      │
      ▼
Main build: gating suite + E2E + security suite
      │
      ├── fail ──► main is broken · deployments blocked · fix first
      │
      ▼ pass
Eligible for staging deployment
      │
      ▼
── ../10_DEPLOYMENT/CI_CD.md takes over ──
      │
      ▼
Deploy to staging
      │
      ▼
Release gates: benchmarks · migrations · self-scan
      │
      ▼
Production approval
```

## 11.2 A Broken `main` Blocks All Deployments

Not only the commit that broke it.

`../10_DEPLOYMENT/RELEASE_PROCESS.md` covers the fix-forward policy. The reason for blocking everything is that a broken `main` means the last known-good state is unclear, and deploying from an unclear state is how a rollback target becomes unavailable.

## 11.3 Release Gates Require a Deployed Candidate

Migration testing needs a production-sized dataset; the self-scan needs a running deployment. Neither can run before staging exists.

`TEST_STRATEGY.md` §7's gate list is therefore split across this pipeline and the deployment pipeline, and §11.1 is the handoff point.

## 11.4 Production Approval Is Human

Every automated gate passing makes a release *eligible*, not approved.

`../10_DEPLOYMENT/RELEASE_PROCESS.md` §6 requires a named approver. The gates establish that nothing known is broken; they cannot establish that this is a good moment to deploy.

---

# 12. Flake Handling

## 12.1 Detection

A test that fails and then passes on an identical commit is flaky. The pipeline records it automatically rather than relying on someone noticing.

## 12.2 No Automatic Retries in the Gating Path

The pipeline does **not** retry failed tests to obtain a green result.

`TEST_STRATEGY.md` §11.1: automatic retries make flakiness invisible, and the team stops investigating. The first genuine intermittent failure — a race condition, a real concurrency defect — is then retried away.

A single retry is permitted only to *classify* a failure as flaky, and it always fails the build regardless of the retry's outcome.

## 12.3 The Policy in the Pipeline

| Step | Timeline | Mechanism |
|------|----------|-----------|
| Detected | Immediately | Automatic |
| Recorded with output | Same day | Automatic issue |
| Quarantined | Within 1 day | Marked; runs and reports, does not gate |
| Fixed or deleted | Within 1 week | Weekly rotation, `TEST_STRATEGY.md` §10.2 |

## 12.4 Quarantined Tests Are Visible

Reported prominently in every run summary with an age, and the flake rate is tracked against the 0.5% target in `TEST_STRATEGY.md` §8.

A quarantine that disappears from view becomes permanent, and then a test that appears in the count while verifying nothing.

## 12.5 Deletion Is Recorded

`TEST_STRATEGY.md` §11.3 permits deleting an unfixable flaky test and requires recording what is now unverified.

`COVERAGE.md` §11.1's distinction applies: deleting a test that cannot be made deterministic is acceptable, and deleting a test that is legitimately failing is not.

---

# 13. Rules

| Rule |
|------|
| Two gate categories only: gate and informational |
| A gate blocks; there is no soft-fail |
| Pre-commit stays under 10 seconds |
| Pre-commit is advisory; CI is authoritative |
| Pull request checks stay under 12 minutes |
| The budget drives the job topology |
| Cold-cache runs must stay within budget |
| Stages 1–4 run concurrently |
| Static analysis reports at the two-minute mark |
| Type checking runs in strict mode with no untyped definitions |
| The eleven security gates run in the pull request |
| Three gates introspect the loaded application |
| Secret scanning covers full history, cached, with a nightly full re-scan |
| Test order is randomized and the seed is printed |
| Concurrency-dependent tests run in a serial group |
| Coverage gates per area, plus overall, plus diff |
| A source directory without a coverage threshold fails the stage |
| Container images are pinned by digest |
| Gate exceptions are recorded in the pull request, never configured away |
| Repeated overrides are reviewed monthly |
| **No automatic retries in the gating path** |
| A retry may classify a flake and never produces a green build |
| Quarantined tests are visible with an age in every summary |
| Playwright traces are retained on failure only |
| Benchmark results are retained for one year |
| Self-scan findings are recorded in the platform, not as CI artifacts |
| A broken `main` blocks all deployments |
| Production approval is human |

---

# 14. Summary

The pipeline is organized around two constraints, and both are about human behaviour rather than about correctness. A pull request check must finish in under twelve minutes, because a forty-minute check makes people batch changes and merge on optimism — so the budget drives the job topology rather than the reverse, and when the arithmetic lands at thirteen minutes the backend stage splits until it fits. And pre-commit stays under ten seconds, because a thirty-second hook gets bypassed with `--no-verify` and then protects nothing.

There are exactly two gate categories. A middle "warning" tier is where checks go to be ignored: a warning nobody must act on is read until it becomes familiar and then not read at all, consuming CI time and providing nothing. Anything worth checking is either worth blocking on or worth reporting without pretending it is urgent. Exceptions are permitted and are recorded in the pull request rather than added to a configuration file, because a configured ignore rule makes the exception permanent and invisible while a recorded override expires with the pull request.

The most consequential policy is **no automatic retries in the gating path**. Retrying to obtain a green result makes flakiness invisible and trains the team to stop investigating — and the first genuine intermittent failure, a race condition or a real concurrency defect, gets retried away. A single retry is permitted only to *classify* a failure as flaky, and it always fails the build regardless of outcome.

Two details are easy to overlook and matter. Type checking in strict mode is a **security gate**, not only a quality one: the `RedactedPrompt` and `ValidatedResponse` boundaries are enforced by the type checker, so a change passing an unredacted string to a provider fails type checking rather than a test — which makes an untyped function a hole in that enforcement. And container images are pinned by digest rather than tag, because a tag repointed upstream would silently change the database version under the suite, producing a failure with no corresponding code change and no obvious cause.

The pipeline is also designed for the cold case. A cache miss adds roughly three minutes, and the topology absorbs it — designing for the warm case only means the first run after a dependency update blows the budget, which is exactly when a pull request most needs iteration.

Finally, three gates cannot run here at all. Migration testing needs a production-sized dataset and the self-scan needs a deployed candidate, so the release gate list is split between this pipeline and the deployment pipeline, with a passing `main` build as the handoff. And every automated gate passing makes a release *eligible* rather than approved — the gates establish that nothing known is broken, and they cannot establish that this is a good moment to deploy.

---

# 15. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `UNIT_TESTING.md`
- `INTEGRATION_TESTING.md`
- `API_TESTING.md`
- `FRONTEND_TESTING.md`
- `SECURITY_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `LOAD_TESTING.md`
- `REGRESSION_TESTING.md`
- `COVERAGE.md`
- `../04_API/openapi.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../10_DEPLOYMENT/CI_CD.md`
- `../10_DEPLOYMENT/RELEASE_PROCESS.md`
- `../10_DEPLOYMENT/PRODUCTION_CHECKLIST.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial CI Pipeline specification |
