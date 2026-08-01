# InspectWP - Testing Documentation

**Project:** InspectWP  
**Document:** Testing Documentation Overview  
**Folder:** `docs/09_TESTING`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder defines how InspectWP is tested.

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §22 sets a minimum of 80% coverage. That number is the floor, not the strategy, and it is the least interesting requirement in this folder — a codebase can reach 80% while leaving every property that matters unverified.

The strategy is shaped by what InspectWP is. A security platform's output is a claim about someone's website: *this header is missing, this file is exposed, this configuration is weak.* `../00_OVERVIEW/00_PROJECT_VISION.md` §4 commits the product to never exaggerating and to minimizing false positives. A false positive is not a cosmetic bug here — it is the product telling a customer something untrue about their own infrastructure, and a customer who acts on a wrong finding loses trust that no amount of correct findings recovers.

So the testing priority is **correctness of the claim** first, then correctness of the platform that delivers it.

---

# 2. Testing Philosophy

## 2.1 Reliability Before Velocity

A feature shipped late is a cost. A finding that is wrong is a breach of the product's central promise.

That ordering is not a slogan; it determines specific decisions in this folder. Scanner rules require a fixture corpus covering positive, negative, and ambiguous cases before merge — `UNIT_TESTING.md` §5. The severity mapping and score algorithm are pinned by regression tests, because a silent change to either alters every customer's assessment — `REGRESSION_TESTING.md` §6. And release gates block on security assertions rather than warning — `TEST_STRATEGY.md` §7.

## 2.2 Every Layer Is Testable Independently

`../01_ARCHITECTURE/ARCHITECTURE.md` §4 defines six layers, and `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §10 forbids certain dependencies between them.

Those rules exist for maintainability and they pay off in testing. A rule engine that does not know about HTTP can be tested with a recorded response and no network. A service layer that receives a repository interface can be tested with a fake. A component that receives data as props can be rendered without a server.

Where a layer is hard to test, the usual cause is a dependency that should not exist — so difficulty testing is treated as an architectural signal rather than a testing problem.

## 2.3 Determinism Is Non-Negotiable

A flaky test is worse than no test. It trains the team to re-run rather than to investigate, and the first genuine failure gets re-run too.

`TEST_STRATEGY.md` §11 makes a flaky test a defect with an owner, quarantined within one day and fixed or deleted within a week. `TEST_DATA.md` §9 removes the usual causes: no real clock, no real network, no shared mutable state, no ordering dependence between tests.

## 2.4 Tests Are Part of the Change, Not a Later Phase

A pull request that changes behaviour without changing a test is incomplete. `TEST_STRATEGY.md` §9's Definition of Done makes it explicit.

The reason is not process purity. A test written a week later is written by someone who has forgotten which edge cases were considered, so it tests the happy path and the coverage number rises without the risk falling.

## 2.5 Test the Property, Not the Implementation

The distinction that separates a useful suite from a brittle one.

`../08_SECURITY/XSS.md` §14.1 gives the clearest example: asserting that output *contains HTML entities* proves the escaping function ran, while asserting in a real browser that *no script executed* proves the property. Double-encoding and SVG vectors produce output that looks escaped and executes anyway.

The same reasoning applies broadly. `AUTHORIZATION`-style tests assert that a foreign resource returns `404`, not that a particular predicate appears in a query. Scanner tests assert the finding produced, not the sequence of internal calls.

## 2.6 Automate Everything That Can Be Automated, and Name What Cannot

Some properties resist automation: a backup restore into a clean environment, a credential rotation, whether an on-call engineer can find a runbook.

`../08_SECURITY/VERIFICATION.md` §11 lists those with an owner and a cadence, because a manual procedure without both is an intention. This folder does the same rather than pretending full automation.

---

# 3. The Testing Pyramid

```
                        ┌───────────────┐
                        │   Security    │  cross-cutting · gates the release
                        │  ../08_SECURITY/VERIFICATION.md
                        └───────────────┘
                               ▲
                    ┌──────────────────────┐
                    │   Performance/Load    │  few · scheduled
                    │   PERFORMANCE · LOAD  │
                    └──────────────────────┘
                               ▲
                  ┌───────────────────────────┐
                  │      End-to-End (E2E)      │  ~30 flows
                  │      Playwright            │  slow · high value
                  └───────────────────────────┘
                               ▲
              ┌──────────────────────────────────────┐
              │         Frontend component            │  ~400
              │   Vitest + React Testing Library      │
              └──────────────────────────────────────┘
                               ▲
          ┌──────────────────────────────────────────────┐
          │                API contract                   │  ~600
          │        httpx + FastAPI app · per endpoint      │
          └──────────────────────────────────────────────┘
                               ▲
      ┌──────────────────────────────────────────────────────┐
      │                   Integration                         │  ~350
      │    real PostgreSQL · real Redis · real Celery          │
      └──────────────────────────────────────────────────────┘
                               ▲
  ┌──────────────────────────────────────────────────────────────┐
  │                          Unit                                 │  ~1800
  │   rules · validators · encoders · scoring · pure functions     │
  └──────────────────────────────────────────────────────────────┘
```

## 3.1 Counts Are Targets, Not Quotas

The figures indicate proportion. A layer far off its expected share is a signal worth investigating — 2,000 E2E tests would mean the suite is slow and brittle; 200 unit tests would mean logic is only exercised through HTTP.

`COVERAGE.md` §4 sets the thresholds that actually gate.

## 3.2 Security Sits Beside the Pyramid, Not on Top

Security tests are not a layer above E2E. They exist at every level: unit tests for validators and redactors, integration tests for database role restrictions, contract tests generated across the route table, browser tests for escaping.

`SECURITY_TESTING.md` §3 explains the placement. `../08_SECURITY/VERIFICATION.md` owns which assertions exist and why; this folder owns how they run.

## 3.3 The API Layer Is Unusually Wide Here

Six hundred contract tests is a large middle band. It is deliberate: `../04_API/` is the platform's entire external surface, and `ADR-018` makes the OpenAPI document a committed contract with a CI diff gate.

`API_TESTING.md` §11 also generates assertions from the route table, so this band grows automatically with the endpoint set rather than by anyone remembering to extend it.

---

# 4. Test Stack

| Concern | Tool | Rationale |
|---------|------|-----------|
| Backend test runner | **pytest** | Fixture model matches FastAPI dependency injection |
| Async support | **pytest-asyncio** | SQLAlchemy 2.x and httpx are async throughout |
| HTTP client | **httpx** | Same client the application uses; ASGI transport needs no server |
| Coverage | **coverage.py** | Branch coverage, not only line |
| Fixtures | **factory_boy** | Declarative, composable, relationship-aware |
| Containers | **testcontainers** | Real PostgreSQL and Redis per run |
| Frontend runner | **Vitest** | Shares the Vite config; no second build pipeline |
| Component testing | **React Testing Library** | Queries by accessible role, which tests what users perceive |
| Browser and E2E | **Playwright** | Multi-browser, and the only way to assert no-script-executed |
| Load | **k6** | Scriptable, CI-friendly, useful thresholds |
| Scenario load | **Locust** | Python; shares fixtures with the backend suite |
| CI | **GitHub Actions** | `CI_PIPELINE.md` |

## 4.1 `httpx` With ASGI Transport, Not a Live Server

`API_TESTING.md` §4 covers it. Requests are dispatched into the ASGI application in-process — no port binding, no startup wait, no flakiness from a server that was not ready.

The application's own outbound calls use `httpx` too, so the same transport mocking applies to both directions.

## 4.2 React Testing Library Queries by Role

Not by class name, not by test identifier where a role exists.

`../05_FRONTEND/ACCESSIBILITY.md` §5 requires accessible roles and labels throughout. Querying by role means a component that loses its accessible name fails a functional test rather than only an accessibility audit — the two concerns reinforce each other, which is why `FRONTEND_TESTING.md` §7 makes it the default.

## 4.3 Playwright Is Required, Not Preferred

Three properties can only be asserted in a real browser: that no injected script executed, that the CSP blocks what it claims to, and that a `SameSite=Strict` cookie is withheld on a cross-site navigation.

`SECURITY_TESTING.md` §7 and `../08_SECURITY/VERIFICATION.md` §3.2 both depend on it.

---

# 5. Folder Structure

```
docs/09_TESTING/

├── README.md                   ← this document
│
│   ── Strategy ──
├── TEST_STRATEGY.md
│
│   ── Levels ──
├── UNIT_TESTING.md
├── INTEGRATION_TESTING.md
├── API_TESTING.md
├── FRONTEND_TESTING.md
│
│   ── Cross-cutting ──
├── SECURITY_TESTING.md
├── PERFORMANCE_TESTING.md
├── LOAD_TESTING.md
├── REGRESSION_TESTING.md
│
│   ── Infrastructure ──
├── TEST_DATA.md
├── CI_PIPELINE.md
└── COVERAGE.md
```

---

# 6. Document Index

| Document | Defines |
|----------|---------|
| `TEST_STRATEGY.md` | The pyramid, shift-left, environments, release gates, quality standards, Definition of Done, ownership |
| `UNIT_TESTING.md` | Backend and frontend unit practice, scanner rule testing, mocking, fixtures, isolation |
| `INTEGRATION_TESTING.md` | Database, Redis, Celery, scanner, AI, and report integration with real dependencies |
| `API_TESTING.md` | Per-endpoint contract testing, authentication, authorization, validation, pagination, OpenAPI validation |
| `FRONTEND_TESTING.md` | Components, hooks, forms, accessibility, routing, auth flow, responsive, Playwright E2E |
| `SECURITY_TESTING.md` | How `../08_SECURITY/VERIFICATION.md`'s assertions are implemented and run |
| `PERFORMANCE_TESTING.md` | Performance targets and the benchmarks that hold them |
| `LOAD_TESTING.md` | Concurrency, queue behaviour, worker scaling, capacity planning |
| `REGRESSION_TESTING.md` | What must never change silently, and the pinned baselines that enforce it |
| `TEST_DATA.md` | Factories, seeds, scanner fixtures, AI fixtures, database reset |
| `CI_PIPELINE.md` | Stages, gates, parallelization, artifacts, timing budgets |
| `COVERAGE.md` | Thresholds per area, measurement, exclusions, reporting |

---

# 7. Design Principles

| Principle | Concrete Expression |
|-----------|--------------------|
| **Test the property** | Browser-level XSS assertions, not entity-presence checks |
| **Determinism** | Injected clock, no network, no shared state, no ordering dependence |
| **Realism where it matters** | Real PostgreSQL and Redis; never SQLite or a fake |
| **Isolation** | Every test owns its data; transaction rollback per test |
| **Generated over enumerated** | Cross-tenant and contract sweeps derive from the route table |
| **Fast feedback first** | Static analysis, then unit, then integration, then E2E |
| **Fixtures over setup code** | `factory_boy`; a test states what differs, not what exists |
| **Assertions live with reasoning** | Security assertions stay in `../08_SECURITY/` |
| **A gate blocks, a warning is ignored** | `CI_PIPELINE.md` §8 |
| **Name what is not automated** | `TEST_STRATEGY.md` §12 |

## 7.1 Real PostgreSQL, Never SQLite

The most consequential tooling decision in this folder.

`../03_DATABASE/DATABASE_SCHEMA.md` uses JSONB, `CHECK` constraints, partial indexes, `SELECT … FOR UPDATE` row locks, and PostgreSQL-specific types. SQLite supports none of that faithfully.

A suite passing against SQLite proves the ORM calls are syntactically valid. It cannot verify that the quota row lock in `../04_API/RATE_LIMITING.md` §7.4 prevents the concurrency race, that a `CHECK` constraint rejects an invalid severity, or that a keyset pagination query uses the intended index. Those are the properties worth testing, and they are exactly the ones a substitute database hides.

`INTEGRATION_TESTING.md` §4 uses `testcontainers` for a real instance per run.

## 7.2 Generated Sweeps Are the Only Coverage Model That Survives Growth

Hand-written per-endpoint security tests cover the endpoints someone thought of. The endpoint set grows; the set someone thought of does not.

`API_TESTING.md` §11 and `../08_SECURITY/VERIFICATION.md` §8.1 enumerate routes from the FastAPI application and assert per route. A new endpoint is covered on registration, and a route the sweep cannot classify fails the build — because an unclassifiable route is one nobody has decided about.

---

# 8. What Is Distinctive About Testing This Platform

## 8.1 The Output Is a Claim About Someone Else's System

A scanner rule that fires incorrectly tells a customer their site has a weakness it does not have. `../00_OVERVIEW/01_PRD.md` §7 and `../02_SCANNER/RULE_ENGINE.md` §16's confidence levels exist because that error is the expensive one.

`UNIT_TESTING.md` §5 therefore requires each rule to be tested against positive fixtures, negative fixtures, and **ambiguous** fixtures — cases where the correct answer is a lower confidence or no finding at all. The third category is the one that catches over-eager rules.

## 8.2 Immutability Makes Some Tests Structural

`ADR-010` means completed scans and findings cannot be modified, enforced by endpoints that do not exist.

So `API_TESTING.md` §7 asserts `405` on `PATCH /findings/{id}` — testing for the *absence* of a capability. That is unusual and it is the correct form: a test that a mutation endpoint returns `405` fails loudly if someone adds one.

## 8.3 The Scanner Is Never Tested Against a Live Site

`ADR-006`'s passive-only constraint and `../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical commitments apply to the test suite as much as to production.

`TEST_DATA.md` §6 uses recorded HTTP responses from purpose-built fixtures. A test suite that scanned real websites would direct traffic at third parties on every CI run, which is precisely what the platform's per-domain limits exist to prevent.

## 8.4 AI Output Is Non-Deterministic, So Tests Assert the Contract

`../06_AI/` produces model output that varies between runs. A test asserting exact text would fail constantly.

`INTEGRATION_TESTING.md` §8 asserts the *contract*: the output validates against its schema, contains no fabricated CVE, references only findings present in the input, and stays within length bounds. `TEST_DATA.md` §8 uses recorded responses for deterministic paths and a live provider only in a separate, non-gating evaluation suite.

## 8.5 Evidence Contains Hostile Content by Design

`../08_SECURITY/XSS.md` §4 describes the chain: an attacker publishes hostile content on their own site and waits for someone to scan it.

The test corpus therefore includes evidence that carries script tags, formula prefixes, CRLF sequences, and delimiter collisions — and asserts it survives storage byte-identically while rendering inert at all nine output destinations. `SECURITY_TESTING.md` §6 covers it.

---

# 9. Related Documentation

| Document | What Testing Must Respect |
|----------|--------------------------|
| `../00_OVERVIEW/00_PROJECT_VISION.md` | No exaggeration; minimize false positives; ethical limits apply to tests |
| `../00_OVERVIEW/01_PRD.md` | Functional requirements, risk levels, NFRs |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | Layer boundaries, error categories, logging fields |
| `../01_ARCHITECTURE/DECISIONS.md` | `ADR-006`, `ADR-010`, `ADR-016`, `ADR-018`, `ADR-019` |
| `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` | §21 performance targets, §22 coverage, §25–27 checklists |
| `../02_SCANNER/RULE_ENGINE.md` | §25 rule checklist, confidence levels, failure isolation |
| `../02_SCANNER/SCANNER_CATALOG.md` | The rule set each fixture corpus must cover |
| `../03_DATABASE/DATABASE_SCHEMA.md` | Constraints, indexes, transactions that tests must exercise |
| `../04_API/` | The contract every API test asserts |
| `../05_FRONTEND/` | Component structure, accessibility, state management |
| `../06_AI/` | Determinism limits, grounding gates, provider abstraction |
| `../07_REPORTS/` | Report determinism and reproducibility |
| `../08_SECURITY/VERIFICATION.md` | The security assertions this folder implements |
| `../10_DEPLOYMENT/CI_CD.md` | Where the pipeline hands off to deployment |

---

# 10. Reading Order

```
1.  TEST_STRATEGY.md         ← the pyramid, gates, and Definition of Done
        │
2.  TEST_DATA.md             ← factories and fixtures everything else uses
        │
3.  UNIT_TESTING.md
4.  INTEGRATION_TESTING.md
5.  API_TESTING.md
6.  FRONTEND_TESTING.md      ← the four levels
        │
7.  SECURITY_TESTING.md
8.  REGRESSION_TESTING.md    ← cross-cutting correctness
        │
9.  PERFORMANCE_TESTING.md
10. LOAD_TESTING.md          ← cross-cutting capacity
        │
11. COVERAGE.md
12. CI_PIPELINE.md           ← measurement and execution
```

`TEST_DATA.md` is second because every other document references its factories. Reading `UNIT_TESTING.md` first means encountering fixtures with no definition.

---

# 11. Summary

This folder treats the 80% coverage floor in the Development Blueprint as the least interesting requirement it has to meet, because a codebase can reach that number while leaving every property that matters unverified. What shapes the strategy instead is what InspectWP produces: a claim about someone else's website. A false positive is the product telling a customer something untrue about their own infrastructure, and the trust that costs is not recovered by subsequent correct findings — so correctness of the claim is tested before correctness of the platform delivering it.

The organizing principle is to test the property rather than the implementation. Asserting that escaped output contains HTML entities proves a function ran; asserting in a real browser that no script executed proves the property, and double-encoding and SVG vectors produce output that satisfies the first check while failing the second. The same reasoning makes Playwright a requirement rather than a preference, since three properties — no-script-executed, CSP actually blocking, and a `SameSite=Strict` cookie being withheld — cannot be observed anywhere else.

Two tooling decisions carry more weight than they appear to. Real PostgreSQL rather than SQLite, because the schema uses JSONB, `CHECK` constraints, partial indexes, and row locks, and a suite passing against a substitute proves only that the ORM calls parse — it cannot verify that the quota row lock actually prevents the concurrency race, which is exactly the property worth testing. And generated sweeps rather than enumerated per-endpoint tests, because hand-written coverage tracks the endpoints someone thought of while the endpoint set keeps growing.

Four things about this platform make its testing unusual. Scanner rules need ambiguous fixtures, not just positive and negative ones, because over-eager rules are caught by the cases where the correct answer is lower confidence or no finding. Immutability means some tests assert the *absence* of a capability — `405` on a finding mutation — which fails loudly if someone adds one. The scanner is never pointed at a live website even in CI, because the ethical commitments and per-domain limits apply to the test suite too. And AI output is non-deterministic, so tests assert its contract — schema validity, no fabricated CVE, references only to findings present in the input — rather than its text.

Finally, determinism is treated as non-negotiable because a flaky test is worse than no test: it teaches the team to re-run rather than investigate, and the first genuine failure gets re-run too. A flaky test is a defect with an owner, quarantined in a day and fixed or deleted within a week.

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Testing Documentation Overview |
