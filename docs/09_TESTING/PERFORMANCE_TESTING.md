# InspectWP - Performance Testing

**Project:** InspectWP  
**Document:** Performance Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 sets performance targets and `../05_FRONTEND/PERFORMANCE.md` sets frontend budgets. This document specifies the benchmarks that hold them and the regression detection that keeps them held.

The distinction from `LOAD_TESTING.md`: performance testing measures **how fast one operation is** under controlled conditions; load testing measures **how the system behaves under many concurrent operations**. A single request can be fast while the system collapses at fifty, and a system can survive fifty concurrent users while every individual request is unacceptably slow.

One deliberate exception runs throughout: `../08_SECURITY/PASSWORD_POLICY.md` §4.4 makes password verification **slow on purpose**, targeting 100–150 ms. That is the only place in the platform where a slower measurement is the correct one, and §7 treats it accordingly.

---

# 2. Scope

## In Scope

- Performance targets per surface
- Benchmark methodology
- API endpoint benchmarks
- Database query benchmarks
- Scanner benchmarks
- Redis benchmarks
- AI latency
- Report generation
- Frontend and Core Web Vitals
- Regression detection

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Concurrency and capacity | `LOAD_TESTING.md` |
| Target definitions | `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 |
| Frontend budget rationale | `../05_FRONTEND/PERFORMANCE.md` |
| Infrastructure sizing | `../10_DEPLOYMENT/SCALING.md` |
| Monitoring in production | `../10_DEPLOYMENT/MONITORING.md` |

---

# 3. Methodology

## 3.1 Percentiles, Never Averages

| Metric | Used |
|--------|:----:|
| Mean | **No** |
| p50 | Yes |
| p95 | Yes — the primary gate |
| p99 | Yes — tracked |
| Max | Recorded, not gated |

An average hides the tail. A p95 of 800 ms with a mean of 120 ms describes a surface where one request in twenty is unacceptable, and the mean says everything is fine.

p95 is the gate because it is the threshold a user notices. p99 is tracked because a p99 that diverges from p95 indicates a specific slow path rather than general slowness — which is a different and more diagnosable problem.

## 3.2 Warm Measurements, Cold Recorded Separately

The first request after startup pays for connection pool establishment, query plan caching, and lazy imports.

Benchmarks discard a warmup set and measure steady state. Cold-start latency is recorded separately, because `../10_DEPLOYMENT/SCALING.md` cares about it during a deploy and users do not experience it.

## 3.3 Benchmarks Run on Consistent Hardware

CI runners vary. So gates are relative to a committed baseline measured on the same runner class, with a tolerance band — §11.

An absolute threshold on shared CI infrastructure produces failures that reflect a noisy neighbour rather than a code change, and those failures get ignored.

## 3.4 Sample Size Is Fixed Per Benchmark

| Benchmark Class | Iterations |
|-----------------|-----------:|
| Unit-level function | 1,000 |
| Database query | 200 |
| API endpoint | 200 |
| Scanner rule | 100 |
| Full scan | 20 |
| Report generation | 20 |
| Frontend page load | 10 |

Enough for a stable p95 without dominating the nightly run.

## 3.5 Nightly and at Release, Not Per Push

`TEST_STRATEGY.md` §6.1. Benchmarks take fifteen minutes and would push the pull request check past its twelve-minute budget.

Nightly catches a regression within a day of merge, which is early enough to attribute it to a specific change. Release gates on the same benchmarks per `TEST_STRATEGY.md` §7.1 gate ⑥.

---

# 4. Targets

| Surface | p95 Target |
|---------|-----------:|
| Health endpoint | 10 ms |
| Authenticated read, single resource | 100 ms |
| Authenticated list, 50 items | 200 ms |
| Findings list with evidence, 50 items | 300 ms |
| Write operation | 200 ms |
| **Login** | **150–250 ms** — §7 |
| Token refresh | 100 ms |
| Scan enqueue | 150 ms |
| Full passive scan | 30 s |
| Score computation | 200 ms |
| AI summary, cached | 50 ms |
| AI summary, generated | 8 s |
| HTML report generation | 3 s |
| PDF report generation | 8 s |
| Report download initiation | 200 ms |
| Frontend LCP | 2.0 s |
| Frontend INP | 200 ms |
| Frontend CLS | 0.1 |

## 4.1 The Findings List Gets a Higher Budget

300 ms rather than 200 ms, because findings carry evidence and a page of fifty is a materially larger response.

`../04_API/PAGINATION.md` §5's page-size cap of 100 is what keeps this bounded — `../08_SECURITY/API_SECURITY.md` §8.4 notes the cap is a resource control, not only a usability one.

## 4.2 A Full Scan's Budget Is Dominated by the Target

Thirty seconds, and most of it is waiting on the scanned website.

`../04_API/scans.md` §10.4 bounds a scan to roughly fourteen requests. `../02_SCANNER/RULE_ENGINE.md` §20's per-rule budgets are what this benchmark actually measures, because the network time is a property of the target rather than of InspectWP.

So the scanner benchmark runs against recorded fixtures with zero network latency — §8 — which measures the platform's own cost.

## 4.3 Cached AI Is a Different Order of Magnitude

50 ms versus 8 s. `../06_AI/CACHING.md` §6.2's content-derived keys mean identical inputs across tenants share an entry.

The cache hit rate is therefore a performance property worth measuring, and §10.3 does.

---

# 5. Harness

## 5.1 pytest-benchmark for Backend

```python
def test_score_computation_benchmark(benchmark, findings_100):
    result = benchmark(compute_score, findings_100)

    assert benchmark.stats["p95"] < 0.200
    assert result is not None
```

## 5.2 Playwright Tracing for Frontend

Core Web Vitals collected from real page loads in Chromium with network and CPU throttling applied to a documented profile — `../05_FRONTEND/PERFORMANCE.md` §11.

Unthrottled measurements on CI hardware are meaninglessly fast and would let a genuine regression pass.

## 5.3 `EXPLAIN ANALYZE` for Queries

Query benchmarks record both wall-clock time and the plan.

`INTEGRATION_TESTING.md` §5.4 asserts the plan uses the intended index. This records the timing, and the two together distinguish "slow because the data grew" from "slow because the plan changed" — which is the difference between a capacity decision and a defect.

---

# 6. Database Benchmarks

## 6.1 Benchmarked Queries

| Query | Target | Index |
|-------|-------:|-------|
| Finding list by scan, first page | 30 ms | `ix_finding_instances_scan_severity_id` |
| Finding list, cursor page 10 | 30 ms | Same |
| Scan list by website | 20 ms | `ix_scan_sessions_website_started` |
| Website list by project | 15 ms | `ix_websites_project` |
| Ownership resolution | 10 ms | Primary keys plus `ix_projects_owner` |
| Score aggregation per scan | 50 ms | Same as findings |
| Knowledge base lookup | 5 ms | Primary key |
| Audit event query by actor | 40 ms | `ix_audit_events_actor_occurred` |

## 6.2 Cursor Page 10 Must Match Page 1

The property that justifies `ADR-016`.

```python
def test_cursor_pagination_does_not_degrade_with_depth(benchmark, db, many_findings):
    page1 = benchmark(fetch_findings_page, cursor=None)
    deep  = fetch_findings_page(cursor=cursor_at_depth(10))

    assert abs(p95(deep) - p95(page1)) < 0.010
```

Offset pagination degrades linearly with depth — `OFFSET 500` reads and discards 500 rows. Keyset pagination seeks directly.

`ADR-016` chose keyset primarily for correctness over append-only data. This benchmark documents the performance property that came with it, and it is what makes deep pagination viable at all.

## 6.3 Ownership Resolution Is the Hottest Query

Ten milliseconds, and it runs on **every** authenticated request — `../08_SECURITY/AUTHORIZATION.md` §5.3 re-derives ownership per request rather than caching it in a token.

That design choice is defensible only because this query is cheap. If it degraded to 100 ms, the per-request cost would become the platform's dominant latency, and the pressure to cache ownership in the token would become real — reintroducing the stale-permission problem the design exists to avoid.

So this benchmark protects an architectural decision rather than a user-visible target.

## 6.4 Ownership Joins Are Benchmarked at Depth

A finding's owner is four joins up. `../08_SECURITY/AUTHORIZATION.md` §5.2 rejects denormalizing ownership because a denormalized copy can drift from the authoritative value.

Benchmarking the join at realistic data volumes confirms the correctness choice is affordable. `../03_DATABASE/DATABASE_SCHEMA.md` §14's composite indexes are what make it so.

---

# 7. Authentication Benchmarks

The deliberate exception.

## 7.1 Login Is Measured for Being Slow Enough

```python
def test_password_verification_is_within_the_intended_cost_window(benchmark):
    benchmark(verify_password, "a-correct-password-12", KNOWN_HASH)

    p95 = benchmark.stats["p95"]
    assert 0.080 < p95 < 0.250, f"Argon2 cost {p95*1000:.0f}ms outside the window"
```

`../08_SECURITY/PASSWORD_POLICY.md` §4.4 targets 100–150 ms on production hardware. Both bounds are asserted, and the lower bound is the security-relevant one: verification that became fast means the Argon2 parameters were lowered, which weakens offline cracking resistance.

The CI window is wider than the production target because runner hardware varies. `../08_SECURITY/PASSWORD_POLICY.md` §4.5's startup floor is the real enforcement; this catches the case where parameters are within the floor but the effective cost collapsed for another reason.

## 7.2 Hashing Must Not Block the Event Loop

```python
async def test_concurrent_logins_do_not_serialise(benchmark):
    async def ten_concurrent_logins():
        await asyncio.gather(*[login() for _ in range(10)])

    elapsed = await benchmark(ten_concurrent_logins)

    # Ten × 100 ms serialised would be ~1 s; a thread pool should be far less
    assert elapsed < 0.400
```

`../08_SECURITY/PASSWORD_POLICY.md` §4.4: a login endpoint occupying a worker for 100 ms of CPU is a self-inflicted denial-of-service surface unless hashing runs in a thread pool.

This is a performance benchmark asserting an availability property, which is why it lives here rather than in the security suite.

## 7.3 Token Verification Is Measured for Being Fast

The opposite direction, and it runs on every request.

| Step | Budget |
|------|-------:|
| Signature verification | 0.5 ms |
| Claim validation | 0.1 ms |
| Denylist lookup | 2 ms |
| Account state query | 5 ms |

`../08_SECURITY/JWT.md` §7.5's cost-ascending order is what keeps this affordable: an attacker sending random strings is rejected at signature verification before spending a Redis round trip.

---

# 8. Scanner Benchmarks

## 8.1 Measured Against Fixtures, Not Live Targets

`TEST_DATA.md` §6.1 forbids live requests, and it happens to be the right methodology too — network latency to a real site would dominate the measurement and vary between runs.

Fixtures give zero network time, so the benchmark measures the platform's own cost.

## 8.2 Per-Rule Budgets

`../02_SCANNER/RULE_ENGINE.md` §20.

| Rule Family | Budget |
|-------------|-------:|
| `HDR-` header inspection | 5 ms |
| `COK-` cookie inspection | 5 ms |
| `SSL-` certificate inspection | 50 ms |
| `WP-` version detection | 20 ms |
| `INF-` information disclosure | 20 ms |
| `FIL-` file exposure | 10 ms per path |
| `SRV-` server inspection | 5 ms |
| `DNS-` record inspection | 30 ms |

## 8.3 One Slow Rule Cannot Dominate a Scan

```python
def test_no_single_rule_exceeds_its_budget(benchmark_all_rules):
    for rule, stats in benchmark_all_rules.items():
        assert stats["p95"] < RULE_BUDGETS[rule.family], f"{rule.check_id} over budget"
```

`../02_SCANNER/RULE_ENGINE.md` §17 isolates rule failures so one exception does not abort a scan. A slow rule is the performance analogue: it does not fail, it just makes every scan slower, and without a per-rule budget the cost accumulates invisibly across releases.

## 8.4 Parsing Is Benchmarked Against Adversarial Input

| Input | Budget |
|-------|-------:|
| Typical page, 200 KB | 50 ms |
| Large page, 5 MB | 500 ms |
| Malformed HTML | 100 ms |
| Deeply nested markup | 100 ms |
| A compression bomb | Rejected before parsing |

`../08_SECURITY/INPUT_VALIDATION.md` §6.10's decompression ratio cap. Asserting the bomb is *rejected* rather than parsed slowly is the security property; the others are resilience.

## 8.5 Regex Performance Is Benchmarked

```python
@pytest.mark.parametrize("pattern", ALL_VALIDATION_PATTERNS)
def test_pattern_completes_within_budget_on_adversarial_input(benchmark, pattern):
    worst_case = generate_backtracking_input(pattern)
    benchmark(pattern.match, worst_case)
    assert benchmark.stats["max"] < 0.010
```

`../08_SECURITY/INPUT_VALIDATION.md` §5.6's catastrophic backtracking concern. `max` rather than p95, because a single pathological input stalling a worker is the failure — a good p95 with a 30-second max is exactly the profile of an exploitable pattern.

---

# 9. Frontend Benchmarks

## 9.1 Core Web Vitals

`../05_FRONTEND/PERFORMANCE.md` §3.

| Metric | Target | Measured On |
|--------|-------:|-------------|
| LCP | 2.0 s | Dashboard, findings, report pages |
| INP | 200 ms | Filter interaction, sort, navigation |
| CLS | 0.1 | All pages |
| TTFB | 400 ms | All pages |

## 9.2 Bundle Size Is Gated

| Bundle | Budget |
|--------|-------:|
| Initial JavaScript | 180 KB gzipped |
| Per-route chunk | 50 KB gzipped |
| CSS | 30 KB gzipped |
| Total initial payload | 250 KB gzipped |

`../05_FRONTEND/PERFORMANCE.md` §5. Gated per push rather than nightly, because bundle size is deterministic and cheap to measure — there is no reason to discover a 400 KB dependency a day later.

## 9.3 CLS Has a Product Consequence

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §7 requires skeletons with reserved dimensions.

A findings page where severity badges shift as data loads is not merely unpolished — a user can click the wrong row's action. For a security product where the rows are ranked by severity, mis-clicking is worse than in most applications.

## 9.4 INP Is Measured on Filter Interaction

The heaviest client-side interaction: filtering a findings table re-queries and re-renders.

`../05_FRONTEND/TABLES.md` and `../04_API/FILTERING_AND_SORTING.md`. A filter that takes 500 ms to respond feels broken even when the request itself was fast, so this measures the perceived interaction rather than the network call.

## 9.5 Throttling Is Applied and Documented

`../05_FRONTEND/PERFORMANCE.md` §11's profile: 4× CPU throttling and a Fast 3G network profile.

Unthrottled measurements on CI hardware are meaninglessly fast. A regression that pushes LCP from 1.2 s to 1.9 s is invisible unthrottled and obvious under throttling — and it is the throttled figure that matches what a user on a laptop over hotel wifi experiences.

---

# 10. AI and Report Benchmarks

## 10.1 AI Latency With Recorded Responses

Recorded fixtures give near-zero provider latency, which measures **our** overhead: context assembly, redaction, prompt construction, response validation.

| Stage | Budget |
|-------|-------:|
| Context assembly | 100 ms |
| Redaction | 50 ms |
| Prompt construction | 20 ms |
| Response validation | 100 ms |
| Total overhead | 300 ms |

## 10.2 Provider Latency Is Measured, Not Gated

`../06_AI/MODEL_SELECTION.md`. Real provider latency is outside InspectWP's control, so it is tracked as a trend and reported rather than gated.

`../08_SECURITY/VERIFICATION.md`'s general principle applies: a gate that fails for external reasons gets disabled.

## 10.3 Cache Hit Rate Is a Benchmarked Property

```python
def test_identical_inputs_across_tenants_hit_the_cache(benchmark, redis):
    generate_summary(findings_for_tenant_a)          # populate

    hit = benchmark(generate_summary, identical_findings_for_tenant_b)

    assert benchmark.stats["p95"] < 0.050
    assert hit.from_cache is True
```

`../06_AI/CACHING.md` §6.2. Both the latency and the cross-tenant hit are asserted, and `INTEGRATION_TESTING.md` §6.5 separately asserts the cached value contains no customer data — which is what makes the sharing safe.

## 10.4 Report Generation

| Stage | Budget |
|-------|-------:|
| Content model assembly | 300 ms |
| HTML render | 500 ms |
| PDF render, Chromium | 5 s |
| JSON serialization | 100 ms |
| Storage upload | 1 s |
| Checksum | 100 ms |

## 10.5 PDF Generation Is the Slowest Operation

Five seconds for the Chromium render, and it is accepted rather than optimized.

`../07_REPORTS/PDF_REPORT.md` §4.3 launches Chromium with no network access, which means no external resource can slow it and no SSRF path exists through it. The startup cost of a fresh browser process is the price of that isolation.

`../07_REPORTS/REPORT_ENGINE.md` makes generation asynchronous, so the five seconds is not user-facing — `../05_FRONTEND/REPORT_PAGE.md` shows progress instead.

---

# 11. Regression Detection

## 11.1 Relative to a Committed Baseline

```json
{
  "runner_class": "ubuntu-latest-4core",
  "benchmarks": {
    "findings_list_p95_ms": 210,
    "ownership_resolution_p95_ms": 7,
    "score_computation_p95_ms": 140,
    "full_scan_p95_s": 4.2,
    "password_verify_p95_ms": 118,
    "html_report_p95_ms": 2100,
    "dashboard_lcp_p95_ms": 1650
  }
}
```

## 11.2 Tolerance Bands

| Change vs Baseline | Action |
|-------------------:|--------|
| Within ±15% | Pass |
| 15–30% slower | Warn; recorded in the run summary |
| Over 30% slower | **Fail** |
| Over 20% faster | Pass, and prompt a baseline update |

## 11.3 A Large Improvement Also Deserves Attention

Not for celebration. A benchmark that suddenly runs 40% faster often means the work is no longer happening — a cache that now always hits because a key stopped varying, a query returning fewer rows because a join broke, a rule skipped because a guard inverted.

Prompting a review of a large improvement catches a class of defect that no correctness test would flag, because the code still returns *something*.

## 11.4 Baseline Updates Follow Baseline Governance

`REGRESSION_TESTING.md` §4.1. A performance baseline change is recorded with a justification, because otherwise a gradual 10%-per-release drift passes every gate and doubles latency over eight releases.

## 11.5 The Trend Matters More Than Any Single Run

Benchmarks are recorded per run and charted. A single 12% regression passes; five consecutive 12% regressions do not, and only the trend shows it.

`../10_DEPLOYMENT/OBSERVABILITY.md` covers production performance trends; this is the pre-production equivalent.

---

# 12. Rules

| Rule |
|------|
| p95 gates; means are never used |
| p99 is tracked to distinguish a slow path from general slowness |
| Warm steady state is measured; cold start is recorded separately |
| Gates are relative to a baseline on the same runner class |
| Sample sizes are fixed per benchmark class |
| Benchmarks run nightly and at release, not per push |
| Bundle size is gated per push |
| Cursor page depth is asserted not to degrade |
| Ownership resolution is benchmarked because it runs on every request |
| Login is asserted to be slow enough **and** not to block the event loop |
| Token verification is benchmarked in cost-ascending order |
| Scanner benchmarks use fixtures, never live targets |
| Every rule family has a budget |
| Regex patterns are benchmarked on `max`, not p95 |
| A compression bomb is asserted rejected, not parsed slowly |
| Frontend measurements apply documented CPU and network throttling |
| INP is measured on filter interaction |
| AI benchmarks measure our overhead with recorded responses |
| Provider latency is tracked, never gated |
| Cache hit rate is a benchmarked property |
| PDF generation cost is accepted as the price of renderer isolation |
| Over 30% slower fails; over 20% faster prompts a review |
| Performance baseline changes follow baseline governance |
| Trends are charted, not only per-run results |

---

# 13. Summary

Performance testing measures one operation under controlled conditions, and load testing measures many at once — a single request can be fast while the system collapses at fifty. Everything is gated on p95 rather than means, because a p95 of 800 ms alongside a 120 ms mean describes a surface where one request in twenty is unacceptable while the average says all is well.

Two benchmarks protect architectural decisions rather than user-visible targets. Ownership resolution is budgeted at 10 ms because it runs on **every** authenticated request — the design re-derives ownership from the database rather than caching it in a token, and that choice is defensible only while the query is cheap. If it degraded to 100 ms the per-request cost would dominate platform latency and the pressure to cache ownership in the token would become real, reintroducing exactly the stale-permission problem the design avoids. Similarly, cursor page depth is asserted not to degrade, which documents the performance property that came with choosing keyset pagination for correctness over append-only data.

Authentication is the one place where a slower measurement is the correct one. Login asserts **both** bounds on Argon2 cost, and the lower bound is the security-relevant one: verification that got fast means the parameters were lowered, weakening offline cracking resistance. Alongside it, a benchmark asserts that ten concurrent logins do not serialize — because a login endpoint holding a worker for 100 ms of CPU is a self-inflicted denial-of-service surface unless hashing runs in a thread pool. That is a performance benchmark asserting an availability property.

Two methodological choices are worth carrying. Regex patterns are gated on **max** rather than p95, because a single pathological input stalling a worker is the failure and a good p95 with a 30-second max is precisely the profile of an exploitable pattern. And frontend measurements apply documented CPU and network throttling, because unthrottled CI hardware is meaninglessly fast — a regression from 1.2 s to 1.9 s LCP is invisible unthrottled and obvious under throttling, and the throttled figure is the one a real user experiences.

The regression rule that catches what correctness tests cannot: a benchmark suddenly running 40% **faster** prompts a review. A large improvement often means the work stopped happening — a cache always hitting because a key stopped varying, a query returning fewer rows because a join broke, a rule skipped because a guard inverted. The code still returns something, so no assertion fails. And the trend matters more than any single run: one 12% regression passes the tolerance band, while five consecutive ones double latency across eight releases without ever failing a gate.

---

# 14. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `INTEGRATION_TESTING.md`
- `API_TESTING.md`
- `FRONTEND_TESTING.md`
- `LOAD_TESTING.md`
- `REGRESSION_TESTING.md`
- `CI_PIPELINE.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/PAGINATION.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/scans.md`
- `../05_FRONTEND/PERFORMANCE.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../05_FRONTEND/TABLES.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/CACHING.md`
- `../06_AI/MODEL_SELECTION.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/PASSWORD_POLICY.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/VERIFICATION.md`
- `../10_DEPLOYMENT/SCALING.md`
- `../10_DEPLOYMENT/MONITORING.md`
- `../10_DEPLOYMENT/OBSERVABILITY.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Performance Testing specification |
