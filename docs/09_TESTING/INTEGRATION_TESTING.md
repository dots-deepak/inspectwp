# InspectWP - Integration Testing

**Project:** InspectWP  
**Document:** Integration Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Integration tests verify behaviour that only exists when a real dependency is present.

`README.md` §7.1 makes the governing decision: real PostgreSQL and real Redis, never SQLite and never a fake. A suite passing against a substitute proves the ORM calls parse. It cannot prove that a `CHECK` constraint rejects an invalid severity, that a row lock prevents a quota race, that a Lua script is atomic, or that a keyset query uses the intended index — and those are the properties worth testing.

Roughly 350 tests, under five minutes, with containers provisioned per run.

---

# 2. Scope

## In Scope

- Container provisioning and session management
- Database integration: constraints, transactions, locks, indexes, migrations
- Redis integration: rate limiting, denylist, caching
- Celery integration: enqueue ordering, retries, failure isolation
- Scanner integration: the full pipeline against recorded responses
- AI integration: provider abstraction, validation gates, failover
- Report integration: generation, storage, rendering
- External service boundaries
- What integration tests deliberately do not cover

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Pure logic | `UNIT_TESTING.md` |
| HTTP contract | `API_TESTING.md` |
| Factories and fixtures | `TEST_DATA.md` |
| Load and concurrency at scale | `LOAD_TESTING.md` |
| Security assertion content | `../08_SECURITY/VERIFICATION.md` |

---

# 3. What Belongs Here

## 3.1 The Test

A behaviour belongs at integration level when **it would not fail if the dependency were replaced by a fake**.

| Behaviour | Fake Reproduces It? | Level |
|-----------|:-------------------:|-------|
| A validator rejecting a URL | Yes | Unit |
| A `CHECK` constraint rejecting a severity | **No** | Integration |
| Quota arithmetic | Yes | Unit |
| A row lock preventing a quota race | **No** | Integration |
| Sliding-window logic | Partly | — |
| A Lua script's atomicity under concurrency | **No** | Integration |
| A keyset query's correctness | Partly | — |
| A keyset query using the intended index | **No** | Integration |
| Enqueue-after-commit ordering | **No** | Integration |
| A retry policy's backoff schedule | Yes | Unit |
| A retry actually re-executing a task | **No** | Integration |

## 3.2 The Middle Rows Are the Instructive Ones

Sliding-window logic and keyset correctness can be partly tested with a fake, and their *real* properties cannot.

A fake Redis can be made to behave like a sliding window. It cannot be made to lose the atomicity guarantee that the Lua script in `../04_API/RATE_LIMITING.md` §3 provides — so a fake proves the algorithm and hides the concurrency property, which is the entire reason the script exists.

---

# 4. Container Provisioning

## 4.1 `testcontainers`

```
Session start
      │
      ▼
Start PostgreSQL 16 container · start Redis 7 container
      │
      ▼
Wait on readiness probes                    TEST_DATA.md §11.1
      │
      ▼
Run Alembic migrations once
      │
      ▼
── per test ──►  BEGIN  ·  test  ·  ROLLBACK
      │
      ▼
Session end · containers destroyed
```

## 4.2 Migrations Run Once Per Session

Running them per test would dominate the suite duration. Running them once and rolling back per test gives the same isolation at roughly 1 ms per test — `TEST_DATA.md` §10.2.

It also means the schema under test is the schema migrations produce, not the schema the models declare. Those can diverge, and §5.5 asserts they do not.

## 4.3 Parallel Workers Get Separate Schemas

Each pytest worker gets its own PostgreSQL schema and its own Redis key prefix.

Sharing one database across workers produces cross-test interference that appears as intermittent failure on unrelated changes — the failure mode `TEST_DATA.md` §11.3 exists to prevent.

## 4.4 The Application Shares the Test's Session

The transaction-rollback strategy requires it. The dependency-injected session is overridden so a request handler writes inside the test's transaction and the rollback undoes it.

`TEST_DATA.md` §10.3 notes this is the one place testing shaped application structure — `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9's injected session exists partly to make it possible.

## 4.5 Version Parity With Production

PostgreSQL 16 and Redis 7, matching `../10_DEPLOYMENT/DOCKER_COMPOSE.md`.

A minor version difference is tolerable; a major one is not. Testing against PostgreSQL 14 while production runs 16 means index behaviour, planner decisions, and JSONB operators may differ in ways that only appear in production.

---

# 5. Database Integration

## 5.1 Constraints Are Asserted Directly

`../03_DATABASE/DATABASE_SCHEMA.md` §11's constraints exist as the invariant that holds when application validation is bypassed — `../08_SECURITY/INPUT_VALIDATION.md` §4.3.

```python
async def test_invalid_severity_is_rejected_by_the_database(db):
    with pytest.raises(IntegrityError):
        await db.execute(
            insert(FindingInstance).values(**valid_finding(), severity="catastrophic")
        )
```

Deliberately bypassing the ORM's enum handling, because the assertion is about the database and not about the model.

## 5.2 Cascade and Restrict Behaviour

`../03_DATABASE/relationships.md` defines the deletion behaviour of every relationship.

| Assertion |
|-----------|
| Deleting a project deletes its websites |
| Deleting a website deletes its scan sessions |
| Deleting a scan session deletes its findings |
| Deleting a user with active resources behaves as documented |
| An orphaned row cannot be created |

Cascade behaviour is the kind of thing that is correct on the day it is written and silently wrong after a migration adds a relationship. Asserting it means a migration that omits `ondelete` fails a test.

## 5.3 Row Locks Under Real Concurrency

The most important test in this document.

```python
async def test_quota_is_not_exceeded_by_concurrent_requests(db_url):
    user = await create_user_at_quota_boundary(remaining=1)

    # Five genuinely concurrent connections — not one transaction
    results = await asyncio.gather(*[
        request_scan_on_own_connection(db_url, user.id) for _ in range(5)
    ], return_exceptions=True)

    succeeded = [r for r in results if not isinstance(r, Exception)]
    assert len(succeeded) == 1
```

`../04_API/RATE_LIMITING.md` §7.4 evaluates quota inside the creation transaction under a row lock. Without the lock, all five read a count below the limit and all five proceed.

**A sequential version of this test passes with a broken lock.** `TEST_STRATEGY.md` §3.2 makes the point generally; this is the case that motivates it. The test also cannot use the transaction-rollback fixture, because five real connections cannot live inside one transaction — `TEST_DATA.md` §10.4.

## 5.4 Index Usage Is Asserted With `EXPLAIN`

```python
async def test_findings_listing_uses_the_composite_index(db):
    plan = await explain(db, findings_listing_query(scan_session_id, cursor))
    assert "Index Scan" in plan
    assert "ix_finding_instances_scan_severity_id" in plan
    assert "Seq Scan" not in plan
```

`../03_DATABASE/DATABASE_SCHEMA.md` §14 defines the composite indexes and `../04_API/PAGINATION.md` depends on them.

A query that returns correct results via a sequential scan passes every functional test and fails in production at scale. `PERFORMANCE_TESTING.md` §6 measures latency; this asserts the plan, which is the earlier and more diagnostic signal.

## 5.5 Model and Migration Parity

```python
async def test_models_match_migrations(db):
    diff = compare_metadata(inspect(db), Base.metadata)
    assert diff == [], f"Schema drift: {diff}"
```

A developer who changes a model without generating a migration produces code that works locally — SQLAlchemy created the table — and fails on deploy.

This is a single test that prevents a recurring class of deployment failure.

## 5.6 Migrations Are Tested Both Directions

`TEST_STRATEGY.md` §7.5 makes it a release gate.

```
Fresh database
      │
      ▼
Upgrade to head              ── fail ──► the migration is broken
      │
      ▼
Seed a production-sized dataset
      │
      ▼
Downgrade one revision       ── fail ──► no rollback path
      │
      ▼
Upgrade again                ── fail ──► not idempotent
      │
      ▼
Assert data integrity preserved
```

Production-sized matters: a migration that is instant on a hundred rows can lock a table for minutes on a million, and a table lock during deploy is an outage.

## 5.7 Transaction Boundaries

`../03_DATABASE/DATABASE_SCHEMA.md` §19 defines them.

| Assertion |
|-----------|
| A failure mid-operation leaves no partial write |
| A scan session and its findings commit atomically |
| An audit event commits with the action it describes |
| A Celery task is enqueued **after** commit, never inside |

## 5.8 Enqueue-After-Commit Is Asserted by Simulated Failure

```python
async def test_no_task_is_enqueued_when_the_transaction_fails(db, task_spy):
    with pytest.raises(SimulatedFailure):
        await scan_service.request_scan_then_fail(website_id)

    assert task_spy.enqueued == []
```

Enqueueing inside the transaction means a worker can pick up a task referring to a row that was rolled back — the worker then fails on a missing record, and the cause is invisible from the worker's logs.

The failure is rare, non-deterministic, and hard to diagnose, which is exactly the profile of a defect worth an explicit test.

## 5.9 Audit Chain Integrity

`../08_SECURITY/AUDIT_LOGGING.md` §8 requires append-only, hash-chained records.

| Assertion |
|-----------|
| Chain verification passes over a generated corpus |
| Altering one record's content fails verification |
| Deleting a record is caught by the sequence check |
| The application role cannot `UPDATE` an audit record |
| The application role cannot `DELETE` an audit record |

The last two are the load-bearing ones — `../08_SECURITY/SQL_INJECTION.md` §10.2 names the missing grant as the most valuable single permission decision on the platform, and this is where it is verified rather than assumed.

---

# 6. Redis Integration

## 6.1 Rate Limiting Atomicity

```python
async def test_sliding_window_is_atomic_under_concurrency(redis):
    limiter = SlidingWindowLimiter(redis, limit=10, window=60)

    results = await asyncio.gather(*[limiter.check("k") for _ in range(50)])

    assert sum(results) == 10
```

`../04_API/RATE_LIMITING.md` §3 implements the window as a Lua script precisely so this holds. A read-then-increment sequence would permit more than ten through.

## 6.2 The Per-Domain Ceiling Under Coordinated Accounts

`../08_SECURITY/RATE_LIMITING.md` §7.3's threat: twenty accounts each scanning one domain once, satisfying every per-user limit.

```python
async def test_twenty_accounts_produce_two_concurrent_scans_on_one_domain(db, redis):
    users = [await create_user() for _ in range(20)]
    for u in users:
        await register_website(u, "https://target.example.com/")

    await asyncio.gather(*[request_scan(u) for u in users])

    assert await count_running_scans_for_domain("target.example.com") == 2
    assert await count_queued_scans_for_domain("target.example.com") == 18
```

The control that discharges `../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical commitment, and it can only be verified with real concurrency against real Redis.

## 6.3 Denylist Behaviour

| Assertion |
|-----------|
| A denylisted `sid` rejects an otherwise-valid token |
| A denylisted `jti` rejects one token and not its siblings |
| Entries expire within the access token lifetime |
| With Redis unavailable, authenticated requests return `503` — **fail closed** |

`../08_SECURITY/JWT.md` §9.6's asymmetry is asserted here: the denylist fails closed while rate limiting fails open. A test that only covered one would miss the deliberate difference.

## 6.4 Fail-Open Versus Fail-Closed, Both Asserted

```python
async def test_rate_limiting_fails_open_and_logs(redis_down, log_capture):
    response = await client.get("/api/v1/projects", headers=auth())

    assert response.status_code == 200
    assert any(r.event == "security.rate_limit_fail_open" for r in log_capture)

async def test_scan_creation_fails_closed_when_redis_is_down(redis_down):
    response = await client.post("/api/v1/scans", json={...}, headers=auth())

    assert response.status_code == 503
```

`../08_SECURITY/RATE_LIMITING.md` §9.1: InspectWP may accept a risk it bears, and may not accept one that lands on a third party during an outage nobody is watching. Both halves are tested, and the alert is asserted — a silent fail-open is indistinguishable from no rate limiting.

## 6.5 Cache Keys Contain No Tenant Data

```python
async def test_ai_cache_keys_are_content_derived(redis):
    a = await generate_summary(findings_for_tenant_a)
    b = await generate_summary(identical_findings_for_tenant_b)

    assert a.cache_key == b.cache_key
    assert "tenant" not in a.cache_key
    for key in await redis.keys("ai:*"):
        assert not contains_domain_or_uuid(await redis.get(key))
```

`../06_AI/CACHING.md` §6.2 shares AI output across tenants deliberately, and `../08_SECURITY/AUTHORIZATION.md` §12 explains it is safe only because the cached value contains no customer data. Both halves are asserted.

---

# 7. Celery Integration

## 7.1 Tasks Run Eagerly by Default, and Not for Everything

| Mode | Used For |
|------|----------|
| Eager — inline execution | Most tests; the task's logic |
| A real worker | Retry, acknowledgement, and failure-isolation behaviour |

Eager mode does not exercise serialization, acknowledgement, or retry. Tests asserting those run against a real worker process.

## 7.2 Retry Behaviour Needs a Real Worker

```python
def test_transient_failure_retries_then_succeeds(celery_worker, flaky_target):
    flaky_target.fail_times(2)

    result = scan_website.delay(website_id).get(timeout=30)

    assert result.status == "completed"
    assert flaky_target.attempts == 3
```

`UNIT_TESTING.md` §3.3 places the backoff *schedule* at unit level. Whether a retry actually re-executes is a broker property.

## 7.3 Task Arguments Are Identifiers, Not Objects

```python
def test_tasks_accept_only_serializable_identifiers():
    for task in ALL_TASKS:
        for annotation in signature_annotations(task):
            assert annotation in (UUID, str, int, bool, type(None))
```

`../01_ARCHITECTURE/SYSTEM_DESIGN.md` passes identifiers so a worker re-reads current state. Passing an ORM object means the worker acts on a snapshot taken before the transaction committed — the same class of problem as §5.8.

A generated test over all tasks, so a new task with a wrong signature fails on registration.

## 7.4 Failure Isolation

| Assertion |
|-----------|
| One rule raising does not abort the scan |
| One scan failing does not affect a concurrent scan |
| A worker crash leaves the task re-queueable |
| A poison-pill task does not block the queue indefinitely |

`../02_SCANNER/RULE_ENGINE.md` §17's isolation is unit-tested at engine level in `UNIT_TESTING.md` §5.7; here it is verified end to end through the worker.

## 7.5 Idempotency Through the Queue

`../04_API/API_GUIDELINES.md` §12 and `../08_SECURITY/API_SECURITY.md` §9: duplication means additional outbound requests to a third party.

| Assertion |
|-----------|
| A duplicate enqueue with the same idempotency key runs the work once |
| A retried task does not duplicate findings |
| A task interrupted after commit does not re-execute its committed portion |

---

# 8. Scanner Integration

## 8.1 The Full Pipeline Against Recorded Responses

```python
async def test_scan_pipeline_produces_expected_findings(db, http_stub):
    http_stub.load_fixture("wordpress_default")
    website = await WebsiteFactory.create_async(session=db)

    scan = await run_scan(website.id)

    expected = load_expected("wordpress_default")
    assert findings_match(scan.findings, expected)
    assert scan.status is ScanStatus.COMPLETED
    assert scan.knowledge_base_version == CURRENT_KB_VERSION
```

## 8.2 No Live Requests, Ever

`TEST_DATA.md` §6.1. The HTTP transport is stubbed at the boundary, so the scanner's own code — request construction, redirect handling, parsing, rule evaluation — runs in full while nothing leaves the machine.

A suite that scanned real websites would direct traffic at third parties on every push, which is what the platform's own per-domain limits exist to prevent.

## 8.3 Version Pinning Is Asserted

`../03_DATABASE/scan_sessions.md` records `knowledge_base_version`, `scanner_version`, `rule_set_version`, and `score_algorithm_version` on every scan.

Those are what make a scan reproducible and a report regenerable — `../07_REPORTS/REPORT_ENGINE.md`. A scan session with a null or wrong version is a scan whose results cannot be explained later.

## 8.4 Verification Flow

| Assertion |
|-----------|
| A DNS TXT token match verifies the website |
| A file-based token match verifies the website |
| A missing token leaves the status unchanged |
| A cross-domain redirect during verification does **not** verify |
| The attempt cap is enforced |
| An unverified website cannot be scanned |

The cross-domain assertion protects two threats at once: `../08_SECURITY/INPUT_VALIDATION.md` §6.7 notes that following such a redirect would let an attacker place a token on their own site and claim ownership of a victim's domain — which would then permit scanning it.

## 8.5 SSRF Re-Validation at Scan Time

```python
async def test_scan_fails_when_dns_changes_to_private(db, stub_resolver):
    stub_resolver.set("drift.example.com", ["203.0.113.10"])
    website = await register_website("https://drift.example.com/")

    stub_resolver.set("drift.example.com", ["10.0.0.5"])   # attacker changes DNS

    scan = await run_scan(website.id)

    assert scan.status is ScanStatus.FAILED
    assert scan.failure_reason == "target_now_private"
```

`../08_SECURITY/INPUT_VALIDATION.md` §6.6's stage 4. The one control that makes the earlier validation stages durable rather than a one-time formality an attacker waits out.

## 8.6 Worker Egress Restriction

```python
async def test_worker_cannot_reach_internal_services(celery_worker_container):
    result = await attempt_connection_from_worker("postgres", 5432)
    assert result.refused
```

`../08_SECURITY/VERIFICATION.md` §12.2: the DNS rebinding window cannot be fully closed in application code, and network segmentation is what contains it. So the *compensating control* is what gets asserted rather than the gap.

---

# 9. AI Integration

## 9.1 Recorded Responses in Every Gating Test

`TEST_DATA.md` §8.3. The stub asserts the prompt it received matches the expected structure, which is a property a canned response can verify and a live call cannot.

## 9.2 The Provider Abstraction Has One Contract Suite

```python
@pytest.mark.parametrize("provider", ALL_PROVIDERS)
async def test_provider_satisfies_the_interface_contract(provider):
    response = await provider.complete(a_redacted_prompt())

    assert isinstance(response, ProviderResponse)
    assert response.token_usage.prompt > 0
    assert response.model_id
```

`ADR-015` and `../06_AI/PROVIDERS.md` §3: one interface, one shared contract test suite. A new provider passes the same suite, which is what keeps the abstraction real rather than nominal.

## 9.3 The Tier Ceiling Under Failover

```python
async def test_tier_one_configuration_never_escalates_on_failover(settings):
    settings.AI_PRIVACY_TIER = 1
    ollama_stub.make_unavailable()

    with pytest.raises(NoProviderAvailable):
        await generate_summary(findings)

    assert openai_stub.call_count == 0
```

`../06_AI/PROVIDERS.md` §8. The property that makes a tier configuration a commitment rather than a preference — a Tier 1 deployment must fail rather than silently sending data to a public API.

## 9.4 The Type-Level Gates

| Assertion |
|-----------|
| A provider cannot be called with an unredacted prompt |
| Persistence cannot accept an unvalidated response |
| No AI output schema contains a finding, severity, or score field |
| A context builder reading an undeclared source fails |

`../06_AI/AI_ARCHITECTURE.md` §13. The first two are structural — `RedactedPrompt` and `ValidatedResponse` are constructible only by their producing stage — so the assertion is that construction fails, verifying the type boundary is intact after a refactor.

## 9.5 Validation Gates Against Contract Fixtures

`TEST_DATA.md` §8.4's deliberately-bad responses, each asserted rejected, plus one valid response asserted to pass.

That last case is why the set is structured this way: a validator that rejects everything would otherwise score six out of seven.

## 9.6 Budget Exhaustion Degrades Rather Than Blocking

```python
async def test_reports_generate_without_narrative_when_budget_is_exhausted(db):
    await exhaust_ai_budget(user)

    report = await generate_report(scan_session_id, ReportType.EXECUTIVE)

    assert report.status is ReportStatus.COMPLETED
    assert report.ai_narrative is None
```

`../06_AI/COST_OPTIMIZATION.md` §9 and `../08_SECURITY/RATE_LIMITING.md` §8.3: exhausting the AI budget must not make reports unavailable, or a cost control becomes a denial-of-service vector against report generation.

---

# 10. Report Integration

## 10.1 Generation End to End

| Assertion |
|-----------|
| Every report type generates from a completed scan |
| Every format produces a stored artifact |
| A checksum is recorded |
| The report references the scan's pinned versions |
| Regenerating from the same scan produces equivalent content |

## 10.2 Reports Never Modify Scan Data

```python
async def test_report_generation_does_not_mutate_scan_data(db):
    before = await snapshot_scan_and_findings(scan_session_id)

    await generate_report(scan_session_id, ReportType.TECHNICAL)

    assert await snapshot_scan_and_findings(scan_session_id) == before
```

`../07_REPORTS/README.md`'s central constraint, and `ADR-010`. Asserted directly rather than inferred from the absence of write calls, because an indirect write through a shared service is exactly the kind of thing that appears in a refactor.

## 10.3 Blocked Generation Cases

| State | Expectation |
|-------|-------------|
| Scan `queued` or `running` | Rejected |
| Scan `failed` | Rejected |
| Scan belongs to another tenant | `404` |
| Website unverified | The scan would not exist |

## 10.4 PDF Rendering Has No Network Access

```python
async def test_chromium_cannot_make_network_requests(db, network_monitor):
    await generate_report(scan_session_id, ReportFormat.PDF)

    assert network_monitor.requests_from_renderer == []
```

`../07_REPORTS/PDF_REPORT.md` §4.3. The renderer processes attacker-influenced content, so an SSRF or exfiltration path through it would be a **T1** and **T6** failure at once.

## 10.5 Share Links

| Assertion |
|-----------|
| An active link resolves the report |
| An expired link returns `404` |
| A revoked link returns `404` |
| A password-protected link requires the password |
| The stored token is a hash, never plaintext |
| Access is recorded as an audit event |
| A link grants access to one report and nothing adjacent |

The last is the escalation assertion — `../08_SECURITY/AUTHORIZATION.md` §10.2: a share link resolves to one report identifier and grants no listing, no sibling report, no scan, no website.

---

# 11. External Services

## 11.1 All Stubbed at the Boundary

| Service | Stub |
|---------|------|
| Outbound HTTP | Transport-level stub |
| DNS | Injected resolver |
| Object storage | In-memory implementation |
| SMTP | Captured, never sent |
| AI providers | Recorded responses |
| Webhook receivers | A local capture endpoint |

## 11.2 Email Is Captured and Asserted

```python
async def test_password_reset_sends_exactly_one_email_with_a_single_use_token(mailbox):
    await request_password_reset("user@example.com")

    assert len(mailbox) == 1
    token = extract_token(mailbox[0])
    await confirm_reset(token, "a-new-password-12")
    with pytest.raises(InvalidToken):
        await confirm_reset(token, "another-password-12")
```

`../08_SECURITY/PASSWORD_POLICY.md` §8 requires single-use tokens and a confirmation email that cannot be suppressed. Both are asserted, and the confirmation email is a detection control a user depends on.

## 11.3 Webhook Delivery

| Assertion |
|-----------|
| The payload is HMAC-signed |
| The payload contains no evidence content |
| An `http` endpoint is rejected at registration |
| An endpoint that redirects fails delivery |
| The endpoint is re-validated at every delivery |
| Repeated failures disable the subscription |

`../08_SECURITY/INPUT_VALIDATION.md` §9 uses the identical URL validator, and the shared corpus is asserted against webhook registration as well as website registration — `TEST_DATA.md` §9.2.

---

# 12. What Integration Tests Do Not Cover

| Property | Why | Where |
|----------|-----|-------|
| No script executed | Needs a browser | `SECURITY_TESTING.md` §7 |
| Latency under production load | Needs sustained load | `LOAD_TESTING.md` |
| A cookie withheld cross-site | Needs a browser | `SECURITY_TESTING.md` §7.4 |
| AI output quality | Non-deterministic | The evaluation suite, `TEST_DATA.md` §8.5 |
| Visual report appearance | Subjective | Manual, `TEST_STRATEGY.md` §12 |
| A backup restore | Infrastructure | Manual, quarterly |

## 12.1 The Boundary Is Stated So Nothing Is Assumed Covered

A suite that appears comprehensive invites the belief that a green run means the system is correct.

`../08_SECURITY/VERIFICATION.md` §12 makes the same argument about security controls: stating the limit is itself a control, because the alternative is a team that believes coverage is exhaustive.

---

# 13. Rules

| Rule |
|------|
| Real PostgreSQL and real Redis; never SQLite, never a fake |
| Container versions match production majors |
| Migrations run once per session; rollback isolates per test |
| Parallel workers get separate schemas and key prefixes |
| The application shares the test's session |
| Database constraints are asserted directly, bypassing the ORM |
| Cascade and restrict behaviour is asserted per relationship |
| **Lock and atomicity tests use genuinely concurrent connections** |
| Index usage is asserted with `EXPLAIN` |
| Model and migration parity is asserted |
| Migrations are tested forward, backward, and forward again on production-sized data |
| Enqueue-after-commit is asserted by simulated transaction failure |
| Audit chain integrity and the missing grants are asserted |
| Both fail-open and fail-closed behaviours are asserted |
| Fail-open events are asserted to be logged |
| AI cache keys are asserted content-derived and tenant-free |
| Retry, acknowledgement, and isolation use a real worker |
| Task signatures are asserted to accept only identifiers |
| The scanner never makes a live request |
| Scan version pinning is asserted |
| Scan-time DNS re-validation is asserted |
| Worker egress restriction is asserted |
| Every provider passes one shared contract suite |
| The AI tier ceiling is asserted under failover |
| Type-level gate construction is asserted to fail |
| Budget exhaustion is asserted to degrade, not block |
| Reports are asserted not to mutate scan data |
| The PDF renderer is asserted to make no network request |
| Share links are asserted non-escalating |
| All external services are stubbed at the boundary |
| What integration tests do not cover is stated explicitly |

---

# 14. Summary

Integration testing here exists to verify the properties a substitute dependency would hide, which is why real PostgreSQL and real Redis are non-negotiable. The placement test is whether a behaviour would still fail if the dependency were faked: a validator rejecting a URL survives a fake and belongs at unit level, while a `CHECK` constraint, a row lock, a Lua script's atomicity, and an index selection do not. The instructive cases are the partial ones — a fake Redis can be made to behave like a sliding window but cannot be made to lose atomicity, so it proves the algorithm while hiding the exact property the Lua script exists to provide.

Three tests carry disproportionate weight and share a structural requirement: they need **genuine concurrency**. The quota row lock, the sliding-window limiter, and the per-domain ceiling under twenty coordinated accounts all pass with broken implementations if written sequentially. The quota test cannot even use the transaction-rollback fixture, since five real connections cannot live inside one transaction — which makes it structurally unlike every other test in the suite, and worth knowing before someone "simplifies" it.

Several assertions catch classes of defect that are otherwise invisible until deployment. `EXPLAIN`-based index assertions catch a query that returns correct results via a sequential scan — functionally green, and a production incident at scale. Model-migration parity catches a developer who changed a model without generating a migration, which works locally because SQLAlchemy created the table. Enqueue-after-commit is asserted by simulating a transaction failure, because enqueueing inside the transaction produces a worker acting on a rolled-back row, and that failure is rare, non-deterministic, and near-undiagnosable from the worker's logs.

Two asymmetries are asserted in both directions on purpose. Rate limiting fails open while the token denylist fails closed, and a suite covering only one would miss that the difference is deliberate — InspectWP may accept a risk it bears and may not accept one landing on a third party during an outage nobody is watching. Similarly, AI cache keys are asserted both to be content-derived across tenants *and* to contain no customer data, because the cross-tenant sharing is only safe on account of the second property.

One assertion tests a compensating control rather than the control itself. The DNS rebinding window cannot be closed in application code without breaking TLS SNI, so what gets asserted is that a scanner worker cannot open a connection to `postgres` — the network segmentation that contains what validation misses.

Finally, §12 states what integration tests do not cover: no-script-executed, cross-site cookie behaviour, latency under load, AI output quality, and visual appearance. Naming the boundary is itself a control, because a suite that looks comprehensive invites the belief that a green run means the system is correct.

---

# 15. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `UNIT_TESTING.md`
- `API_TESTING.md`
- `SECURITY_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `LOAD_TESTING.md`
- `REGRESSION_TESTING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/relationships.md`
- `../03_DATABASE/scan_sessions.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/PAGINATION.md`
- `../04_API/RATE_LIMITING.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/PROVIDERS.md`
- `../06_AI/CACHING.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../07_REPORTS/README.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/PASSWORD_POLICY.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/VERIFICATION.md`
- `../10_DEPLOYMENT/DOCKER_COMPOSE.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Integration Testing specification |
