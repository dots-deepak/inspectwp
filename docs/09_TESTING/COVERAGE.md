# InspectWP - Coverage

**Project:** InspectWP  
**Document:** Test Coverage  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §22 sets a minimum of 80%. `README.md` §1 calls it the least interesting requirement in the folder, and this document explains why while still enforcing it rigorously.

Coverage measures which lines executed during a test run. It does not measure whether anything was asserted, whether the assertions were meaningful, or whether the untested 20% is trivial or critical. A suite can reach 90% while leaving every property that matters unverified, and a codebase at 78% can be better tested than one at 92%.

So coverage here is used for what it is good at — **finding code nobody exercised** — and per-area thresholds carry the weight that a single number cannot.

---

# 2. Scope

## In Scope

- What coverage measures and what it does not
- Branch coverage rather than line coverage
- Per-area thresholds and their reasoning
- Backend, frontend, scanner, API, AI, and report coverage
- Diff coverage
- Exclusions and their justification
- Reporting
- Anti-patterns

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| What to test | `TEST_STRATEGY.md` |
| How to test | The per-level documents |
| Pipeline configuration | `CI_PIPELINE.md` |
| Security assertion completeness | `../08_SECURITY/VERIFICATION.md` |

---

# 3. What Coverage Is and Is Not

## 3.1 Two Tests, Same Coverage

```python
# 100% coverage of compute_score. Asserts nothing.
def test_compute_score_runs():
    compute_score(findings)

# 100% coverage of compute_score. Asserts the contract.
def test_compute_score_matches_the_pinned_baseline():
    assert compute_score(findings) == 42
```

Identical coverage. One is worthless.

`REGRESSION_TESTING.md` §3 provides what coverage cannot: a pinned expectation. Coverage tells you the line ran; a baseline tells you it produced the right answer.

## 3.2 What Coverage Is Good At

| Good At | Not Good At |
|---------|-------------|
| Finding untested modules | Judging assertion quality |
| Finding untested branches | Judging whether the right thing was asserted |
| Catching a new file with no tests | Judging risk-weighted adequacy |
| Preventing coverage decline over time | Telling you the suite is sufficient |

## 3.3 The Failure Mode of Treating It as a Goal

A team optimizing for a coverage number writes tests that execute code without asserting outcomes, because that is the cheapest way to move the number.

The result is a suite that is expensive to maintain, provides false confidence, and — worst — makes the number stop being a signal. `README.md` §2.5's test-the-property principle is the antidote, and §11's anti-patterns list is how it is enforced in review.

---

# 4. Branch Coverage, Not Line Coverage

## 4.1 The Difference

```python
def resolve_score(scan):
    if scan.status is not ScanStatus.COMPLETED:
        return None
    return compute_score(scan.findings)
```

A test passing a completed scan achieves 100% *line* coverage of the return statement and 50% *branch* coverage — the `None` path never ran.

`../08_SECURITY/OUTPUT_ENCODING.md` §5.4 and `UNIT_TESTING.md` §6.3 make that `None` path load-bearing: a failed scan must score `null`, never `0`. Line coverage would report this function as fully covered while the security-relevant branch was never executed.

## 4.2 Branch Coverage Is the Measured Metric

Every threshold in §5 is a branch-coverage figure. Line coverage is reported for reference and never gated.

## 4.3 Guard Clauses Are Where Branch Coverage Earns Its Keep

Early returns, `None` checks, permission guards, and state checks are almost always the untested branch — and almost always the branch that matters.

The pattern generalizes: the happy path is what a developer naturally tests, and the guard is what protects against the case they were not thinking about.

---

# 5. Thresholds

| Area | Branch Coverage | Rationale |
|------|---------------:|-----------|
| **Scanner rules** | **95%** | A defect is a wrong claim about a customer's website |
| **Score algorithm** | **95%** | Every customer's headline number |
| **Risk prioritization** | **95%** | The most actionable claim the product makes |
| **Validators** | **95%** | Includes SSRF defence |
| **Redactors** | **95%** | Third-party secret protection |
| **Encoders** | **95%** | Injection prevention |
| **Authentication and authorization** | **95%** | Identity and tenant isolation |
| Service layer | 85% | Business logic |
| API routers | 90% | Thin, and fully swept |
| Repositories | 85% | Query construction |
| AI pipeline | 90% | Validation gates especially |
| Report engine | 90% | Content model and renderers |
| Serializers | 85% | — |
| Utilities | 90% | Small and widely used |
| Celery tasks | 80% | Thin orchestration over tested services |
| **Backend overall** | **85%** | Above the blueprint's 80% floor |
| Frontend hooks | 90% | Logic |
| Frontend utilities | 90% | Formatters, including the `null` cases |
| Frontend components | 75% | Rendering paths |
| Zod schemas | 90% | Validation |
| API client | 90% | Includes refresh serialization |
| **Frontend overall** | **80%** | Above the blueprint's floor |

## 5.1 The Seven 95% Areas Share One Property

A defect in any of them is not a broken feature — it is the product telling a customer something untrue, or failing to protect data.

`README.md` §8.1 states the general case for scanner rules. The same logic extends: a broken score misreports security posture, a broken validator permits SSRF, a broken redactor leaks a third party's credential, a broken encoder permits stored XSS, and a broken authorization check exposes another tenant's findings.

## 5.2 Why Not 100% Anywhere

The last few percent are typically defensive branches that cannot be triggered without contrived setup — an `else` after an exhaustive enum match, a `except` for an error the type system prevents.

Chasing them produces tests that assert nothing about behaviour and exist only to execute a line. `../08_SECURITY/VERIFICATION.md` §12's honesty principle applies: 95% with meaningful assertions is a better position than 100% with five artificial tests, and claiming 100% invites the belief that nothing is unverified.

## 5.3 Components Are the Lowest Threshold and That Is Correct

75%, the lowest figure in the table.

A presentational component's branches are largely conditional class names and layout variants. `FRONTEND_TESTING.md` §4.4 asserts what the user sees rather than how it is structured, so a variant that renders a different spacing class is genuinely low-risk untested code.

The component *logic* — empty states, error states, the `null` display — is covered by the required-state assertions in `FRONTEND_TESTING.md` §4.8, which are enforced by review rather than by a coverage figure.

## 5.4 Celery Tasks Are the Second Lowest

80%, because `INTEGRATION_TESTING.md` §7.3 keeps tasks thin: accept an identifier, load current state, call a service, record the outcome.

The service is covered at 85%. A thick task would be a design problem, and the low threshold is a consequence of the design rather than a concession.

## 5.5 The Overall Figures Exceed the Blueprint Floor

85% backend and 80% frontend, against the blueprint's 80% minimum.

The floor is a contract; these are the operating targets. Setting the gate at exactly the floor means the first small regression breaks the contract, so the operating target sits above it deliberately.

---

# 6. Per-Area Reporting

## 6.1 A Single Number Averages the Important Into the Unimportant

The reason `README.md` §8.1 and §5 above insist on per-area figures.

```
Overall: 86%   ✓ passes
    │
    ├── scanner/rules/       91%   ✗ below 95%
    ├── security/validators/ 88%   ✗ below 95%
    └── ui/components/       97%   ✓
```

The overall figure passes while both critical areas fail. Well-covered presentational components mathematically offset under-covered validators, and a single gate cannot see it.

## 6.2 Every Area Gates Independently

Any area below its threshold fails the build, regardless of the overall figure. `CI_PIPELINE.md` §7 configures it.

## 6.3 The Report Names the Uncovered Branches

Not only a percentage. The CI summary lists uncovered branches in the 95% areas by file and line, so a shortfall is actionable rather than a number to chase.

---

# 7. Diff Coverage

## 7.1 New and Changed Lines Require 90%

Independent of the area thresholds.

```
Pull request diff
      │
      ▼
Branch coverage of added and modified lines
      │
      ├── ≥90% ──► pass
      │
      └── <90% ──► fail, listing the uncovered lines
```

## 7.2 Why Diff Coverage Is the More Useful Gate Day to Day

An area at 86% against an 85% threshold has one percentage point of headroom. A three-hundred-line change with no tests moves it to 84% and fails — eventually.

Diff coverage fails immediately, names the specific uncovered lines, and does so in the pull request where the author can act. `TEST_STRATEGY.md` §4.1's shift-left argument: feedback reaching the author while they hold the context.

## 7.3 Diff Coverage Prevents Slow Erosion

A large codebase's overall figure moves slowly. Untested changes accumulate for months before the aggregate crosses a threshold, and by then the cause is diffuse.

Diff coverage makes each change carry its own weight, which is what keeps the aggregate stable without anyone managing it.

## 7.4 The Exception Path Is Documented, Not Silent

A change legitimately lacking coverage — a configuration constant, a generated file, a documented exclusion — is annotated in the pull request with the reason.

`TEST_STRATEGY.md` §7.6's rule for gates generally: an exception with a stated reason is a decision, and a silent override is a gate that no longer exists.

---

# 8. Exclusions

## 8.1 Excluded From Measurement

| Excluded | Reason |
|----------|--------|
| Migration files | Executed by the migration tests, not unit-covered |
| Generated code | Not authored |
| `__init__.py` re-exports | No logic |
| Type-checking-only blocks | Never executed at runtime |
| `Protocol` and abstract method bodies | No implementation |
| Test files themselves | Circular |
| Local development scripts | Not shipped |
| Third-party vendored code | Not ours |
| Next.js generated types | Not authored |
| Storybook stories | Documentation |

## 8.2 Not Excluded, Despite Temptation

| Not Excluded | Why |
|--------------|-----|
| Error-handling branches | The most valuable branches to cover |
| Logging statements | Redaction logic lives there |
| Configuration validation | The startup floor in `../08_SECURITY/SECRETS_MANAGEMENT.md` §13 |
| Celery task bodies | Thin, and therefore cheap to cover |
| Middleware | Header and auth logic |
| Serializers | `password_hash` exclusion asserted here |

## 8.3 Error Paths Are Never Excluded

The exclusion most often requested and most firmly refused.

An `except` block is where behaviour under failure is defined, and failure is when correctness matters most. `../04_API/ERROR_HANDLING.md` §9.2's fixed `500` body, `../08_SECURITY/SECRETS_MANAGEMENT.md` §8.1's leak prevention, and `../02_SCANNER/RULE_ENGINE.md` §17's rule isolation all live in error paths.

Excluding them would remove coverage measurement from exactly the code least likely to be exercised in normal use.

## 8.4 Logging Is Never Excluded

Log statements look like non-logic. `../08_SECURITY/AUDIT_LOGGING.md` §6.1 makes redaction happen at record construction, which means the redaction logic is inside the logging call site.

Excluding logging would exclude the control that prevents credential disclosure — `../08_SECURITY/SECRETS_MANAGEMENT.md` §7.1.

## 8.5 Every Exclusion Is Justified in Configuration

```toml
[tool.coverage.report]
exclude_also = [
    # Never executed at runtime — TYPE_CHECKING only
    "if TYPE_CHECKING:",
    # Protocol definitions have no implementation
    "class .*\\(Protocol\\):",
    # Abstract methods are covered via their implementations
    "@(abc\\.)?abstractmethod",
]
```

An unexplained exclusion pattern accumulates until it hides something real. Each carries a comment stating why, and the set is reviewed with the threshold configuration.

## 8.6 `# pragma: no cover` Requires a Reason

```python
if sys.version_info < (3, 12):  # pragma: no cover - unreachable; 3.12+ required
    raise RuntimeError("Python 3.12 or later is required")
```

Bare pragmas are rejected by a static check. A pragma is the finest-grained exclusion available and therefore the easiest to use to hide untested code, so it carries the highest justification burden.

---

# 8.7 Excluded Code Is Still Tested Where It Matters

Exclusion means "not measured", not "not tested". Migrations are excluded from coverage and are tested forward and backward on production-sized data per `INTEGRATION_TESTING.md` §5.6 — which is a far stronger assertion than a coverage percentage.

The distinction matters because a reader seeing migrations excluded might reasonably conclude they are unverified.

---

# 9. Area Notes

## 9.1 Scanner Rules

95%, and the uncovered branches are enumerated in every report.

`UNIT_TESTING.md` §5.2's three fixture classes naturally produce high coverage: positive exercises the finding path, negative exercises the no-finding path, and ambiguous exercises the confidence-reduction path. A rule below 95% usually means the ambiguous fixture is missing — which `README.md` §8.1 identifies as the class most often omitted.

So the threshold indirectly enforces the fixture requirement.

## 9.2 API Routers

90%, and mostly satisfied by the generated sweeps in `API_TESTING.md` §11.

Eight properties asserted across every route means router code is exercised without per-endpoint effort. A router below 90% typically has an error branch the sweep does not reach, which is worth a specific test.

## 9.3 The AI Pipeline

90%, with the validation gates effectively at 100% because `TEST_DATA.md` §8.4's contract fixtures target each gate deliberately.

`../08_SECURITY/VERIFICATION.md` §12.1's caveat still applies: coverage of a validation gate proves the gate ran, not that it is good enough. The evaluation suite measures the latter, and no coverage figure substitutes.

## 9.4 The Report Engine

90%. `../07_REPORTS/REPORT_ENGINE.md` §6's discriminated-union section model makes coverage meaningful here — every section type is an enumerable branch, so a section type with no test is visible as an uncovered branch rather than hidden inside a generic renderer.

## 9.5 Frontend API Client

90%, and the specific branch worth naming is refresh serialization.

`../05_FRONTEND/API_CLIENT.md` §9's shared-promise logic has a race branch reachable only under concurrent `401`s. `UNIT_TESTING.md` §9.2 covers it, and `../08_SECURITY/AUTHENTICATION.md` §6.5 explains the consequence of it being wrong: racing refreshes look like token reuse and revoke the family, logging the user out.

An uncovered branch there is a plausible route to spurious logouts.

---

# 10. Reporting

## 10.1 Outputs

| Output | Audience |
|--------|----------|
| CI summary with per-area figures | The pull request |
| Uncovered branches in 95% areas, by file and line | The author |
| Diff coverage with uncovered lines named | The author |
| HTML report as a build artifact | Investigation |
| Trend chart per area | Engineering lead |
| XML for tooling | Integrations |

## 10.2 The Trend Is Reviewed Monthly

A single run's figure answers whether the gate passed. The trend answers whether the suite is keeping pace with the codebase.

An area drifting from 94% toward its 90% threshold over six releases passes every gate and is heading for a failure nobody scheduled. `PERFORMANCE_TESTING.md` §11.5 makes the identical argument about benchmark drift.

## 10.3 Threshold Increases Are Ratcheted

When an area sustains a figure well above its threshold, the threshold is raised.

That converts an incidental improvement into a guarantee. Without ratcheting, an area that reaches 96% against a 90% threshold has six points of room to erode silently.

## 10.4 Threshold Decreases Require Justification

Lowering a threshold is a decision about acceptable risk, recorded like a baseline change in `REGRESSION_TESTING.md` §4.1.

Otherwise the threshold becomes whatever the code currently achieves, which is not a threshold.

---

# 11. Anti-Patterns

| Anti-Pattern | Why It Is Rejected |
|--------------|-------------------|
| A test that executes without asserting | Coverage without verification — §3.1 |
| Asserting a mock was called | Tests the implementation, not the behaviour |
| A snapshot with no reviewed content | Passes on any change once updated |
| Excluding error paths | Removes coverage from the least-exercised code |
| Excluding logging | Removes coverage from redaction logic |
| A bare `# pragma: no cover` | Hides untested code with no explanation |
| Chasing 100% with artificial tests | Produces maintenance cost and false confidence |
| One overall figure as the only gate | Averages critical into trivial — §6.1 |
| Lowering a threshold to make CI pass | The threshold stops being a threshold |
| Deleting a failing test to preserve coverage | Coverage rises while verification falls |

## 11.1 The Last One Is the Most Damaging

Deleting a failing test raises the coverage percentage — the lines are no longer counted as needing coverage — while removing verification entirely.

`TEST_STRATEGY.md` §11.3 permits deleting an unfixable *flaky* test and requires recording what is now unverified. Deleting a test because it fails legitimately is the opposite: the test found a defect and was removed for it.

The distinction is between a test that cannot be made deterministic and a test that is telling you something.

## 11.2 Asserting Call Counts on Mocks

`UNIT_TESTING.md` §8.2's fakes-not-mocks rule.

A test asserting `repository.save.assert_called_once()` passes when the behaviour is wrong and fails when a behaviour-preserving refactor moves the call. It covers lines and verifies coupling rather than outcome.

---

# 12. Rules

| Rule |
|------|
| Branch coverage is measured and gated; line coverage is reference only |
| Coverage finds unexercised code; baselines verify behaviour |
| Seven critical areas require 95% |
| No area requires 100% |
| Backend overall 85%, frontend 80% — above the blueprint's floor |
| Every area gates independently of the overall figure |
| Reports name uncovered branches in the 95% areas |
| Diff coverage requires 90% on added and modified lines |
| A diff coverage exception is annotated with a reason |
| Error-handling branches are never excluded |
| Logging statements are never excluded |
| Every exclusion pattern carries a justifying comment |
| `# pragma: no cover` requires a reason; bare pragmas fail a check |
| Excluded code is still tested where it matters, by other means |
| Trends are reviewed monthly per area |
| Sustained over-performance ratchets the threshold up |
| Lowering a threshold requires a recorded justification |
| A test that executes without asserting is rejected in review |
| Mock call-count assertions are rejected |
| Deleting a legitimately failing test is never an acceptable fix |

---

# 13. Summary

Coverage is used here for the one thing it does well — finding code nobody exercised — and is explicitly not treated as a measure of test quality. Two tests can achieve identical coverage of the same function while one asserts the pinned expected value and the other asserts nothing at all. The pinned baselines in regression testing supply what coverage structurally cannot.

Branch coverage rather than line coverage is the measured metric, and the reason is concrete. A function that returns `None` for a failed scan and a score otherwise reaches 100% line coverage from a single happy-path test while the `None` branch never runs — and that branch is the one enforcing that a failed scan scores `null` rather than `0`, which is the difference between "not assessed" and "scored zero" for a customer. Guard clauses and early returns are almost always the untested branch and almost always the one that matters, because the happy path is what a developer naturally tests.

Seven areas require 95%, and they share one property: a defect in any of them is not a broken feature but the product telling a customer something untrue or failing to protect data — scanner rules, scoring, prioritization, validators, redactors, encoders, and authorization. Nothing requires 100%, because the last few percent are defensive branches unreachable without contrived setup, and chasing them produces tests that execute lines while asserting nothing. Claiming 100% would also invite the belief that nothing is unverified.

Per-area gating rather than a single number is the structural decision that makes the thresholds real. An overall figure of 86% can pass while scanner rules sit at 91% and validators at 88%, because well-covered presentational components mathematically offset under-covered validators. Every area gates independently, and the report names the specific uncovered branches in the critical areas so a shortfall is actionable rather than a number to chase.

Diff coverage at 90% on changed lines is the more useful day-to-day gate. An area with one percentage point of headroom fails eventually and diffusely; diff coverage fails immediately, names the lines, and does so where the author can still act. It is also what keeps the aggregate stable without anyone managing it, since untested changes otherwise accumulate for months before crossing a threshold.

Two exclusions are refused despite being commonly requested. Error paths are never excluded, because an `except` block is where behaviour under failure is defined and failure is when correctness matters most — the fixed `500` body, the leak prevention, and the scanner's rule isolation all live there. And logging is never excluded, because redaction happens at record construction, so excluding logging would remove measurement from the control that prevents credential disclosure.

The most damaging anti-pattern is deleting a legitimately failing test: coverage rises because the lines stop counting, while verification disappears entirely. Deleting an unfixable flaky test with a record of what is now unverified is acceptable; deleting a test that found a defect is the opposite.

---

# 14. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `UNIT_TESTING.md`
- `INTEGRATION_TESTING.md`
- `API_TESTING.md`
- `FRONTEND_TESTING.md`
- `SECURITY_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `REGRESSION_TESTING.md`
- `CI_PIPELINE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/ERROR_HANDLING.md`
- `../05_FRONTEND/API_CLIENT.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/VERIFICATION.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Coverage specification |
