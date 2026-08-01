# InspectWP - Test Data

**Project:** InspectWP  
**Document:** Test Data and Fixtures  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document is second in the reading order because every other document in this folder references its factories and fixtures.

It specifies how test data is produced, how the database is reset between tests, how scanner responses are recorded rather than fetched, how AI non-determinism is handled, and how flakiness is designed out rather than tolerated.

Two constraints shape it. `../08_SECURITY/PRIVACY.md` §9 forbids production data from leaving production, so every value is synthetic. And `ADR-006`'s passive-only commitment plus `../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical limits apply to the test suite — the scanner is never pointed at a live website, including in CI.

---

# 2. Scope

## In Scope

- Factory design and composition
- Seed data for staging and local development
- Scanner response fixtures
- AI response fixtures
- Report fixtures
- The adversarial corpora
- Database reset strategy
- Determinism guarantees

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| What is asserted with the data | The per-level documents |
| Container provisioning | `INTEGRATION_TESTING.md` §4 |
| Coverage measurement | `COVERAGE.md` |
| Security assertion content | `../08_SECURITY/VERIFICATION.md` |

---

# 3. Principles

| Principle | Consequence |
|-----------|-------------|
| **All data is synthetic** | No production copy, ever |
| **A test states what differs** | Factories supply everything else |
| **Fixtures are recorded, not fetched** | No network in any test |
| **Every test owns its data** | No shared mutable state |
| **Values are recognisably fake** | A leaked fixture is obviously not real |
| **Reserved domains only** | `example.com`, `example.org`, `.invalid`, `.test` |
| **Corpora grow, never shrink** | A retired payload is a regression test |
| **Determinism is designed in** | No real clock, no real network, no ordering dependence |

## 3.1 A Test States Only What Differs

```python
# Poor — twelve lines of irrelevant setup obscure the one relevant value
user = User(email="a@b.com", password_hash="...", name="X", ...)
project = Project(owner_id=user.id, name="P", ...)
website = Website(project_id=project.id, url="...", status="verified", ...)
scan = ScanSession(website_id=website.id, status="completed", ...)
finding = FindingInstance(scan_session_id=scan.id, severity="critical", ...)

# Good — the severity is the subject of the test; nothing else is stated
finding = FindingInstanceFactory(severity=Severity.CRITICAL)
```

The second form makes the test's intent readable, and — more importantly — it does not break when an unrelated required field is added to `Website`.

## 3.2 Recognisably Fake Values

Emails at `example.com`, domains from the reserved TLDs, names from a fixed nonsense list, and no value that could be mistaken for a real credential.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §11.2 makes the same argument for test secrets: a randomly generated plausible value is indistinguishable from a real one in a diff, which is how a real key ends up committed as a "test fixture".

## 3.3 Reserved Domains Are a Functional Requirement

Not only hygiene. `../08_SECURITY/INPUT_VALIDATION.md` §6.5 resolves DNS at website registration, so a fixture using a real domain would either hit DNS in CI or require a stub that the reserved domains make unnecessary.

`.invalid` never resolves by specification, which makes it the correct choice for negative cases.

---

# 4. Factories

## 4.1 One Factory Per Entity

`factory_boy`, one per table in `../03_DATABASE/`:

| Factory | Produces |
|---------|----------|
| `UserFactory` | A verified free user |
| `PremiumUserFactory` | A verified premium user |
| `UnverifiedUserFactory` | Email unverified |
| `AdminUserFactory` | An administrator |
| `SuspendedUserFactory` | Suspended |
| `ProfileFactory` | A profile, built with a user |
| `ProjectFactory` | An active project with an owner |
| `WebsiteFactory` | A **verified** website in a project |
| `UnverifiedWebsiteFactory` | `pending_verification` |
| `ScanSessionFactory` | A completed scan with pinned versions |
| `RunningScanFactory` | `running` |
| `FailedScanFactory` | `failed` with a failure reason |
| `FindingInstanceFactory` | A finding with evidence |
| `PassedFindingFactory` | A `Passed` result |
| `SecurityCheckFactory` | A check definition |
| `KnowledgeBaseEntryFactory` | A published KB entry |
| `ReportFactory` | A completed report with an artifact reference |
| `ShareLinkFactory` | An active share link |
| `AuthSessionFactory` | An active session |
| `AuditEventFactory` | A chained audit event |

## 4.2 Defaults Are the Common Case

`WebsiteFactory` produces a **verified** website, because most tests need one that can be scanned. `UnverifiedWebsiteFactory` is the named variant.

The alternative — a neutral default requiring every test to set `status="verified"` — puts noise in every test to serve a minority.

## 4.3 Relationships Build Upward Automatically

```python
finding = FindingInstanceFactory()
# creates: user → project → website → scan_session → finding
```

A test needing only a finding does not construct the chain. A test needing control over an ancestor passes it:

```python
premium = PremiumUserFactory()
finding = FindingInstanceFactory(
    scan_session__website__project__owner=premium
)
```

The double-underscore traversal keeps a multi-level requirement in one expression rather than five statements.

## 4.4 Two-Tenant Fixtures Are First-Class

Cross-tenant assertions are the most common security test shape, so the setup is a fixture rather than repeated code:

```python
@pytest.fixture
def two_tenants(db):
    """Two users with a full resource chain each, and no shared ancestor."""
    a = TenantFixture.create()   # user, project, website, scan, findings, report
    b = TenantFixture.create()
    return a, b
```

`API_TESTING.md` §11 and `../08_SECURITY/VERIFICATION.md` §8.1 both consume it. Without a shared fixture, each generated sweep would build its own and they would drift.

## 4.5 Version Fields Are Pinned, Never Faked Randomly

`ScanSessionFactory` sets `knowledge_base_version`, `scanner_version`, `rule_set_version`, and `score_algorithm_version` to fixed known values.

`../03_DATABASE/scan_sessions.md` makes those load-bearing for reproducibility, and `REGRESSION_TESTING.md` §5 depends on them being stable — a random version string would make a reproducibility assertion meaningless.

## 4.6 Evidence Defaults Are Realistic and Redacted

`FindingInstanceFactory` produces evidence in the shape `../04_API/findings.md` §6 specifies, already carrying `[redacted]` where a secret would be.

A factory producing an unredacted secret would seed the corpus with values that fail the "no secret in any log" assertions for reasons unrelated to the code under test.

---

# 5. Seed Data

For staging and local development, not for automated tests.

## 5.1 Contents

| Entity | Count | Notes |
|--------|------:|-------|
| Users | 6 | Free, premium, unverified, suspended, admin, dormant |
| Projects | 8 | Including one archived |
| Websites | 14 | Verified, pending, unreachable; several sharing one registrable domain |
| Scan sessions | 40 | Across 6 months, including failures |
| Finding instances | ~600 | Every severity and confidence level, including `Passed` |
| Security checks | Full catalog | Per `../02_SCANNER/SCANNER_CATALOG.md` §7 |
| Knowledge base | Full Phase 1 set | Per `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` |
| Reports | 12 | Every type and format |
| Share links | 4 | Active, expired, revoked, password-protected |

## 5.2 The Seed Set Is Chosen to Exercise Edge Cases

Not a uniform sample. Specific inclusions and their reasons:

| Inclusion | Exercises |
|-----------|-----------|
| Several websites on one registrable domain | The per-domain limit in `../04_API/RATE_LIMITING.md` §8.3 |
| A scan with zero findings | The empty state in `../05_FRONTEND/FINDINGS_PAGE.md` |
| A scan with a `null` score | `null` never rendering as `0` — `../08_SECURITY/OUTPUT_ENCODING.md` §5.4 |
| A failed scan | Report generation being blocked |
| An archived project | Read access without write |
| A dormant user | The retention path in `../08_SECURITY/PRIVACY.md` §8.4 |
| An expired and a revoked share link | `../07_REPORTS/SHARING.md` states |
| Findings with hostile evidence | The escaping chain end to end |
| Six months of history | Trend charts in `../05_FRONTEND/DASHBOARD.md` |

A seed set of uniform happy-path data makes a demo look good and finds nothing.

## 5.3 Seeds Are Deterministic

A fixed random seed, so `seed.py` produces identical data on every run.

That makes a staging bug reproducible locally by name — "the scan on `alpha.example.com` from March" refers to the same record everywhere.

## 5.4 Staging Is Reset From Seeds

`TEST_STRATEGY.md` §5.4. Never from a production copy, which would contain customer email addresses and third-party evidence.

---

# 6. Scanner Fixtures

## 6.1 Recorded Responses, Never Live Requests

The most important rule in this document.

| Reason |
|--------|
| `ADR-006` — the platform is passive; a CI run scanning real sites is not |
| `../00_OVERVIEW/00_PROJECT_VISION.md` §13 — ethical limits apply to tests |
| The per-domain limits exist to prevent exactly this traffic pattern |
| A live site changes, making tests non-deterministic |
| CI must work without network access |

A suite that scanned real websites would direct traffic at third parties on every push, from every branch, for every contributor. That is the behaviour the platform's own controls are designed to prevent.

## 6.2 Fixture Structure

```
tests/fixtures/scanner/
├── responses/
│   ├── wordpress_hardened/          all HDR pass · no findings
│   ├── wordpress_default/           typical misconfiguration
│   ├── wordpress_exposed_config/    FIL- family
│   ├── wordpress_version_leak/      WP- and INF- families
│   ├── no_security_headers/         every HDR- rule fires
│   ├── weak_tls/                    SSL- family
│   ├── insecure_cookies/            COK- family
│   ├── server_banner_verbose/       SRV- family
│   ├── hostile_content/             §6.5
│   ├── ambiguous_version/           §6.4
│   ├── slow_response/               timeout handling
│   ├── malformed_html/              parser resilience
│   ├── compressed_bomb/             decompression ratio cap
│   └── not_wordpress/               non-applicable rules skip cleanly
└── expected/
    └── <fixture>.json               the findings each must produce
```

## 6.3 Every Rule Needs Three Fixture Classes

`UNIT_TESTING.md` §5 requires it, and `README.md` §8.1 gives the reason.

| Class | Asserts |
|-------|---------|
| Positive | The rule fires with the correct severity and confidence |
| Negative | The rule does not fire when the condition is absent |
| **Ambiguous** | The rule produces reduced confidence or no finding |

The third class is the one that catches over-eager rules, and it is the one most often missing. `../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment to minimizing false positives is only testable through it.

## 6.4 An Ambiguous Fixture, Concretely

`ambiguous_version/` returns a page whose generator meta tag says WordPress 6.4 while a stylesheet query string suggests 6.2.

The correct behaviour is not to pick one. `../02_SCANNER/RULE_ENGINE.md` §16's confidence levels exist for this: the rule reports the version at reduced confidence, or reports no version finding at all.

A rule that confidently reports 6.4 passes a positive fixture and is wrong. Only the ambiguous fixture distinguishes them.

## 6.5 The Hostile Fixture

`hostile_content/` returns responses whose headers, banners, and file contents carry the injection corpus from §8.2 — script tags, event handlers, CRLF sequences, formula prefixes, delimiter sequences, null bytes.

It is used by `SECURITY_TESTING.md` §6 to assert the full chain: the content is stored byte-identically, and it renders inert at all nine destinations in `../08_SECURITY/OUTPUT_ENCODING.md` §13.

`../08_SECURITY/XSS.md` §4.3 explains why this is realistic rather than contrived: security professionals scan sites they suspect are compromised.

## 6.6 Fixtures Are Recorded Once From Purpose-Built Sites

A fixture is created by running a real scan against a WordPress instance configured deliberately for that case, then committing the recorded responses.

Never from a production customer scan. `../08_SECURITY/PRIVACY.md` §9.3 forbids it, and a recorded customer scan would contain that customer's real weaknesses in the repository.

## 6.7 Expected Output Is Committed Alongside

Each fixture has an `expected/<name>.json` listing every finding it must produce, with check identifier, severity, and confidence.

`REGRESSION_TESTING.md` §5 uses these as pinned baselines. A rule change that alters output for an unrelated fixture fails the build, which is the point.

---

# 7. Report Fixtures

## 7.1 Deterministic Inputs Produce Byte-Comparable Output

`../07_REPORTS/REPORT_ENGINE.md` requires reports to be reproducible from their scan session.

Report fixtures pin every input: the scan session, its findings, the knowledge base version, the score, the generator version, and — for AI narrative — a recorded response from §8.

## 7.2 Non-Deterministic Fields Are Excluded From Comparison

Generation timestamp, report identifier, and artifact checksum vary by construction.

`REGRESSION_TESTING.md` §7 normalizes those before comparison rather than abandoning byte comparison, because the structural comparison is where a regression shows up.

## 7.3 PDF Comparison Is Structural, Not Visual

Comparing PDF bytes is fragile — a Chromium patch changes output without changing meaning.

`PERFORMANCE_TESTING.md` §8 and `REGRESSION_TESTING.md` §7.3 compare extracted text content and page count instead. Visual review is a manual procedure per `TEST_STRATEGY.md` §12.

---

# 8. AI Fixtures

## 8.1 The Problem

`../06_AI/` produces model output that differs between runs. A test asserting exact text fails constantly and gets deleted.

## 8.2 Three Modes

| Mode | Provider | Used By | Gating |
|------|----------|---------|:------:|
| **Recorded** | A stub returning committed responses | Unit, integration, API, E2E | Yes |
| **Contract** | A stub returning schema-valid variations | Validation gate tests | Yes |
| **Live** | A real provider | The evaluation suite | **No** |

## 8.3 Recorded Mode Is the Default

Committed response files keyed by a hash of the prompt inputs. Deterministic, offline, fast.

The stub asserts the prompt it received matches the expected structure, so a prompt-construction regression is caught even though the response is canned. That is the property a recorded fixture can verify and a live call cannot — a live call would succeed regardless of what was sent.

## 8.4 Contract Mode Tests the Validation Gates

`../06_AI/AI_ARCHITECTURE.md` §12 defines four validation gates and `../06_AI/HALLUCINATION_PREVENTION.md` specifies what each rejects.

Contract fixtures are deliberately bad responses:

| Fixture | Must Be Rejected By |
|---------|--------------------|
| A fabricated `CVE-2026-99999` | The CVE grounding check |
| A finding not present in the input | The grounding gate |
| A severity claim contradicting the input | The grounding gate |
| Output exceeding the length bound | The schema gate |
| Output containing markup | The safety gate |
| Output containing an instruction-following artifact | The safety gate |
| Valid, grounded, in-bounds output | **Nothing** — it must pass |

The last row matters as much as the others. A validator that rejects everything passes six of these tests.

## 8.5 Live Mode Is a Separate, Non-Gating Suite

`../06_AI/HALLUCINATION_PREVENTION.md` §11 specifies an ongoing evaluation suite measuring grounding accuracy against real model output.

It runs nightly, reports a rate, and does not gate — because a model provider's behaviour changing overnight is not a reason to block a release, and a gate that fails for external reasons gets disabled.

`../08_SECURITY/VERIFICATION.md` §12.1 makes the underlying point: type-level gates prove validation ran, and only measurement tells you whether it is good enough.

## 8.6 No Live Provider Call in a Gating Test

A test that calls OpenAI cannot run offline, costs money per push, and fails when the provider has an outage.

`../06_AI/PROVIDERS.md` §4's Ollama-for-development choice means local development needs no key either, which `../08_SECURITY/SECRETS_MANAGEMENT.md` §11.3 notes as a security benefit.

---

# 9. Adversarial Corpora

`../08_SECURITY/VERIFICATION.md` §6 defines three. This document specifies where they live and how they are consumed.

## 9.1 Location and Format

```
tests/fixtures/corpora/
├── urls.yaml          SSRF and URL validation
├── injection.yaml     XSS, formula, log, header, prompt injection
└── sql.yaml           SQL injection
```

Each entry carries the payload, the expected outcome, a description, and the date and reason it was added.

## 9.2 One Corpus, Every Entry Point

| Corpus | Consumed By |
|--------|-------------|
| `urls.yaml` | Website registration, verification, scan re-validation, webhook registration, avatar URL |
| `injection.yaml` | All nine output destinations in `../08_SECURITY/OUTPUT_ENCODING.md` §13 |
| `sql.yaml` | Every filter value, sort field, cursor, and search term |

`../08_SECURITY/INPUT_VALIDATION.md` §12.1: separate corpora per entry point is how one path acquires a gap the others do not have, and the path that acquires it is usually the newest one.

## 9.3 Corpora Grow and Never Shrink

An entry is added on internal discovery, an external report, a published technique against a comparable system, or an incident involving an uncovered payload.

Entries are never removed. A payload that no longer works is a regression test proving it still does not — and `../08_SECURITY/INCIDENT_RESPONSE.md` §6.6 makes adding the payload part of containment.

## 9.4 Every Entry Records Why It Exists

```yaml
- payload: "http://[::ffff:7f00:1]/"
  expect: rejected
  reason: "IPv4-mapped IPv6 loopback; bypasses IPv4-only range checks"
  added: 2026-07-31
```

A corpus of bare payloads becomes unmaintainable — nobody can tell whether an entry is still relevant or what it was for. The `reason` field is what lets a future contributor understand a failure.

---

# 10. Database Reset

## 10.1 Transaction Rollback Per Test

```
Session-scoped: container starts · migrations run once
      │
      ▼
Function-scoped: BEGIN
      │
      ▼
Test runs · factories insert · assertions execute
      │
      ▼
ROLLBACK
      │
      ▼
Next test sees the post-migration schema with no data
```

## 10.2 Why Rollback Rather Than Truncation

| Approach | Speed | Isolation |
|----------|-------|-----------|
| Recreate the database | Seconds per test | Perfect, unusable |
| `TRUNCATE` all tables | ~50 ms per test | Good |
| **Transaction rollback** | **~1 ms per test** | Good |

At roughly 2,700 backend tests, the difference between truncation and rollback is over two minutes per run — which is the difference between a twelve-minute pull request check and a fifteen-minute one.

## 10.3 Rollback Requires the Test and the Application to Share a Session

The application's dependency-injected session is overridden with the test's transaction-bound session, so a rollback undoes what the request handler wrote.

`INTEGRATION_TESTING.md` §4.4 covers the mechanics. This is the one place where testing shapes application structure: `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9's dependency-injected session exists partly to make this possible.

## 10.4 Cases That Cannot Use Rollback

| Case | Handling |
|------|----------|
| A test asserting commit behaviour | Truncation, marked `@pytest.mark.commit` |
| A test asserting a Celery task's own transaction | Truncation |
| A migration test | A dedicated database per test |
| A concurrency test needing two real connections | Truncation |

The last is the important one: a row-lock test needs two separate connections, and both cannot live inside one transaction. `INTEGRATION_TESTING.md` §5.3 covers it — this is why `../04_API/RATE_LIMITING.md` §7.4's quota lock test is structured differently from every other test in the suite.

## 10.5 Redis Is Flushed Per Test

Cheap, and Redis has no transaction rollback equivalent. Each test starts with an empty keyspace.

Tests are also namespaced by a per-worker key prefix so parallel workers do not collide.

---

# 11. Determinism

## 11.1 The Guarantees

| Source of Variance | Removal |
|-------------------|---------|
| Wall clock | An injected clock fixture; the application never calls `now()` directly |
| Random values | A seeded generator |
| UUID generation | Real UUIDs, and never asserted for value |
| Network | Every outbound call stubbed; no test makes a real request |
| Database state | Rollback per test |
| Redis state | Flush per test |
| Test ordering | Randomized in CI, so dependence fails rather than passing |
| Parallel workers | Separate database schemas and Redis prefixes |
| Async completion | Explicit awaits and readiness conditions; never `sleep` |
| Container startup | A readiness probe before the first test |
| Timezone | `TZ=UTC` in every environment |
| Locale | Fixed |

## 11.2 The Injected Clock

```python
def test_token_expires(frozen_clock):
    token = issue_access_token(user)
    frozen_clock.advance(minutes=16)
    with pytest.raises(TokenExpired):
        verify_access_token(token)
```

Sixteen minutes pass instantly. A test that actually waited would be unusable, and one that manipulated the system clock would break everything running in parallel.

`../04_API/API_GUIDELINES.md`'s server-generated timestamps flow from an injectable source for exactly this reason.

## 11.3 Random Ordering Finds Dependence Rather Than Tolerating It

`TEST_STRATEGY.md` §11.4. A suite that only passes in declaration order has hidden shared state, and the failure will eventually appear as an unexplained CI failure on an unrelated change.

Randomizing surfaces it immediately, with the seed printed so a failure is reproducible.

## 11.4 Never `sleep`

A sleep is either too short — flaky — or too long — slow. Usually both, on different machines.

Waiting is expressed as a condition with a timeout: wait until the task state changes, until the element appears, until the queue drains. `FRONTEND_TESTING.md` §11 covers the Playwright form, where auto-waiting handles most cases and an explicit condition handles the rest.

---

# 12. Rules

| Rule |
|------|
| All test data is synthetic; no production data anywhere |
| Every value is recognisably fake |
| Only reserved domains and TLDs are used |
| A test states what differs; factories supply the rest |
| Factory defaults are the common case |
| Relationships build upward automatically |
| The two-tenant fixture is shared, not reimplemented |
| Version fields are pinned to fixed values |
| Factory evidence is realistic and pre-redacted |
| Seed data deliberately includes edge cases, not a uniform sample |
| Seeds are deterministic under a fixed random seed |
| Staging is reset from seeds, never from production |
| **The scanner is never pointed at a live website, including in CI** |
| Scanner fixtures are recorded from purpose-built sites |
| Every rule has positive, negative, and ambiguous fixtures |
| Expected scanner output is committed as a pinned baseline |
| Report comparison excludes non-deterministic fields |
| PDF comparison is structural, never byte-level |
| AI tests use recorded responses in every gating suite |
| Contract fixtures include a valid response that must pass |
| Live provider calls appear only in the non-gating evaluation suite |
| One corpus per attack class, consumed at every entry point |
| Corpora grow and never shrink |
| Every corpus entry records its reason and date |
| Database reset is transaction rollback, with named exceptions |
| Redis is flushed per test and namespaced per worker |
| No test uses the real clock, the real network, or `sleep` |
| CI randomizes test order and prints the seed |

---

# 13. Summary

Test data is entirely synthetic, and two constraints force that rather than merely recommending it. Production data may not leave production, so no fixture derives from a customer scan — a recorded customer scan would place that customer's real weaknesses in the repository. And the platform's passive-only commitment applies to the test suite, so **the scanner is never pointed at a live website, including in CI**: a suite that scanned real sites would direct traffic at third parties on every push from every branch, which is precisely the traffic pattern the per-domain limits exist to prevent.

Factories are designed so a test states only what differs. That reads better and, more usefully, it means adding a required field to `Website` does not break two hundred tests that never cared about websites. Defaults are the common case — `WebsiteFactory` produces a *verified* website, because a neutral default would put `status="verified"` noise in every test to serve a minority.

The scanner fixture requirement worth emphasizing is the third class. Positive and negative fixtures are obvious; the **ambiguous** fixture is what catches an over-eager rule. A page whose generator tag says WordPress 6.4 while a stylesheet query string suggests 6.2 has no confident answer, and a rule that reports 6.4 anyway passes every positive fixture while being wrong. Since minimizing false positives is a stated product commitment, the ambiguous fixture is the only place that commitment becomes testable.

AI non-determinism is handled with three modes, and the split is deliberate. Recorded responses run in every gating suite, and the stub asserts the *prompt it received* — which is a property a canned response can verify and a live call cannot, since a live call succeeds regardless of what was sent. Contract fixtures are deliberately malformed responses that each validation gate must reject, and the set includes one valid response that must pass, because a validator that rejects everything would otherwise score six out of seven. Live provider calls exist only in a nightly non-gating evaluation suite, because a provider changing behaviour overnight is not a reason to block a release and a gate that fails for external reasons gets disabled.

Database reset uses transaction rollback rather than truncation, and the reasoning is arithmetic: at roughly 2,700 backend tests the difference is over two minutes per run, which is the difference between a twelve-minute pull request check and a fifteen-minute one. The exceptions are named, and the important one is concurrency: a row-lock test needs two real connections and cannot live inside a single transaction, which is why the quota-lock test is structured unlike every other test in the suite.

Determinism is designed in rather than hoped for. An injected clock lets sixteen minutes pass instantly; no test touches the network; ordering is randomized so hidden shared state fails immediately with a printed seed rather than surfacing months later as an unexplained failure on an unrelated change. And nothing sleeps — a sleep is either too short and flaky or too long and slow, usually both on different machines.

---

# 14. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `UNIT_TESTING.md`
- `INTEGRATION_TESTING.md`
- `API_TESTING.md`
- `FRONTEND_TESTING.md`
- `SECURITY_TESTING.md`
- `REGRESSION_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `COVERAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/scan_sessions.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/findings.md`
- `../05_FRONTEND/DASHBOARD.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/PROVIDERS.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/SHARING.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Test Data specification |
