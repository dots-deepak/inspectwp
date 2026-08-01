# InspectWP - Unit Testing

**Project:** InspectWP  
**Document:** Unit Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Unit tests are the base of the pyramid — roughly 1,800 of them, running in under five minutes combined, with no container, no network, and no I/O.

This document specifies what belongs at this level, how the backend and frontend differ, and how scanner rules are tested. That last part is the most important section in the document: `README.md` §8.1 establishes that a wrong finding is the platform's most expensive defect, and §5 is where that is prevented.

---

# 2. Scope

## In Scope

- What qualifies as a unit test
- Backend unit practice
- Scanner rule testing
- Scoring and prioritization testing
- Validator, encoder, and redactor testing
- Frontend unit practice — hooks and utilities
- Mocking policy
- Fixtures and dependency injection
- Isolation requirements

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Anything needing a real dependency | `INTEGRATION_TESTING.md` |
| HTTP contract | `API_TESTING.md` |
| Component rendering | `FRONTEND_TESTING.md` |
| Factories and fixtures data | `TEST_DATA.md` |
| Coverage thresholds | `COVERAGE.md` |

---

# 3. What Is a Unit Test

## 3.1 The Definition Used Here

A test that exercises one unit of behaviour with no external dependency: no database, no Redis, no filesystem, no network, no subprocess.

"Unit" means a unit of *behaviour*, not a single function. A test that exercises a rule's `evaluate()` through three helper functions is a unit test; a test that stubs those helpers to assert `evaluate()` calls them is a worse test of the same thing.

## 3.2 Speed Follows From the Definition

Under 5 ms per test, typically under 1 ms. That is a consequence of having no I/O rather than a target to optimize toward.

A "unit test" taking 200 ms has a dependency it should not have. `TEST_STRATEGY.md` §3.2's heuristic applies in reverse: if a test needs a container, it is an integration test regardless of what directory it lives in.

## 3.3 What Does Not Belong Here

| Behaviour | Belongs At |
|-----------|-----------|
| A database constraint rejecting a value | Integration |
| A row lock preventing a race | Integration |
| A Lua script's atomicity | Integration |
| A Celery task's retry behaviour | Integration |
| An HTTP status code | API |
| A rendered component | Frontend component |
| Escaping proven inert in a browser | Security, browser level |

---

# 4. Backend Unit Testing

## 4.1 What Is Covered

| Area | Coverage Target | Notes |
|------|----------------:|-------|
| Scanner rules | **95%** | §5 |
| Score algorithm | **95%** | §6 |
| Risk prioritization | 95% | §6 |
| Validators | 95% | §7 |
| Redactors | 95% | §7.4 |
| Encoders | 95% | §7.5 |
| Service layer logic | 85% | §8 |
| Serializers and mappers | 85% | — |
| Utilities | 90% | — |

`COVERAGE.md` §5 explains the raised areas.

## 4.2 Arrange, Act, Assert — Visibly

```python
def test_missing_hsts_produces_high_severity_finding():
    # Arrange
    response = ResponseFixture(headers={"content-type": "text/html"})

    # Act
    findings = HstsRule().evaluate(response)

    # Assert
    assert len(findings) == 1
    assert findings[0].check_id == "HDR-002"
    assert findings[0].severity is Severity.HIGH
    assert findings[0].confidence is Confidence.CONFIRMED
```

The structure is not ceremony. A test whose arrangement, action, and assertion are visually separable is one whose failure is diagnosable without reading the implementation.

## 4.3 Test Names State the Behaviour

`test_missing_hsts_produces_high_severity_finding`, not `test_hsts_rule_1`.

A failing test name should tell a reader what broke without opening the file. This matters most in CI output, where the name is often all that is visible.

## 4.4 One Behaviour Per Test

A test asserting five unrelated properties fails on the first, hiding the other four. Parametrization covers variation:

```python
@pytest.mark.parametrize("max_age,expected_severity", [
    (0,        Severity.HIGH),
    (86_400,   Severity.MEDIUM),   # under 6 months
    (15_768_000, Severity.LOW),    # 6 months
    (63_072_000, None),            # 2 years — no finding
])
def test_hsts_max_age_severity(max_age, expected_severity):
    ...
```

Four independent results rather than one test that stops at the first failure.

---

# 5. Scanner Rule Testing

The most consequential section in this document.

## 5.1 Why Rules Get the Highest Standard

`../00_OVERVIEW/00_PROJECT_VISION.md` §4 commits the product to never exaggerating and to minimizing false positives. `../00_OVERVIEW/01_PRD.md` §7 makes accuracy a functional requirement.

A rule that fires incorrectly tells a customer their website has a weakness it does not have. They may spend hours investigating, may change a working configuration, and will trust the next report less. That is a worse outcome than a rule that misses something, and it is the error this section is designed to prevent.

## 5.2 Three Fixture Classes Are Mandatory

`../02_SCANNER/RULE_ENGINE.md` §25's rule checklist requires all three before merge.

| Class | Asserts |
|-------|---------|
| **Positive** | The rule fires, with the correct check identifier, severity, confidence, and evidence |
| **Negative** | The rule does not fire when the condition is absent |
| **Ambiguous** | The rule reduces confidence or produces no finding |

## 5.3 The Ambiguous Class Is Where Rules Fail

Positive and negative fixtures are obvious and every author writes them. The ambiguous class is the one that catches an over-confident rule, and it is routinely omitted.

`TEST_DATA.md` §6.4's example: a page whose generator meta tag reports WordPress 6.4 while a stylesheet query string suggests 6.2.

```python
def test_version_detection_reduces_confidence_on_conflicting_signals():
    response = load_fixture("ambiguous_version")

    findings = WordPressVersionRule().evaluate(response)

    # The rule must NOT confidently assert either version
    assert all(f.confidence is not Confidence.CONFIRMED for f in findings)
```

A rule that confidently reports 6.4 passes every positive fixture and is wrong. Only this test distinguishes them.

## 5.4 Confidence Is Asserted, Not Only Severity

`../02_SCANNER/RULE_ENGINE.md` §16 defines confidence levels, and `../05_FRONTEND/FINDINGS_PAGE.md` surfaces them to users.

A rule producing the right severity at the wrong confidence is misreporting. Every positive fixture asserts both.

## 5.5 Evidence Is Asserted for Presence and Redaction

```python
def test_exposed_config_evidence_is_redacted():
    response = load_fixture("wordpress_exposed_config")

    finding = FileExposureRule().evaluate(response)[0]

    assert "DB_PASSWORD" in finding.evidence["excerpt"]      # the key name proves it
    assert "[redacted]" in finding.evidence["excerpt"]        # the value does not survive
    assert "hunter2" not in finding.evidence["excerpt"]
```

`../04_API/findings.md` §6.5's rule — preserve key names, redact values — is asserted per rule that can capture a secret, not only in a central redactor test. The central test proves the redactor works; this proves the rule uses it.

## 5.6 A `Passed` Result Is a Real Outcome

`../00_OVERVIEW/01_PRD.md` §9 includes `Passed` as a risk level. A rule that finds nothing wrong records that it checked.

```python
def test_hardened_site_records_passed_not_absent():
    response = load_fixture("wordpress_hardened")

    findings = HstsRule().evaluate(response)

    assert len(findings) == 1
    assert findings[0].risk_level is RiskLevel.PASSED
```

The distinction matters to the product: a report showing "HSTS: passed" is different from one that silently omits HSTS, and `../07_REPORTS/TECHNICAL_REPORT.md` renders both.

## 5.7 Rule Failure Never Stops a Scan

`../02_SCANNER/RULE_ENGINE.md` §17. A rule raising an exception is recorded as a rule failure; the scan continues.

```python
def test_rule_exception_does_not_abort_the_scan():
    rules = [WorkingRule(), ExplodingRule(), WorkingRule()]

    result = RuleEngine(rules).run(response)

    assert len(result.findings) == 2
    assert len(result.rule_failures) == 1
    assert result.status is ScanStatus.COMPLETED_WITH_ERRORS
```

Tested at unit level because it is engine logic with no dependency. It is also one of the highest-value tests in the suite: without it, a single malformed response on one rule loses the entire scan.

## 5.8 Rules Are Tested Against Malformed Input

`malformed_html`, `slow_response`, and `not_wordpress` fixtures from `TEST_DATA.md` §6.2.

A hostile or broken target is the normal case. `../08_SECURITY/XSS.md` §4.3: security professionals scan sites they suspect are compromised, so a rule that raises on unexpected input will encounter unexpected input.

## 5.9 Every Rule Maps to Exactly One Knowledge Base Entry

`../02_SCANNER/SCANNER_MODULES.md` §23 and `../02_SCANNER/SCANNER_CATALOG.md` §12: `HDR-001 → KB-HDR-001`.

```python
def test_every_rule_has_a_knowledge_base_entry():
    for rule in ALL_RULES:
        assert knowledge_base.get(f"KB-{rule.check_id}") is not None
```

A generated test over the full rule set. A new rule without a KB entry fails immediately, which matters because `../08_SECURITY/AUTHORIZATION.md`-adjacent reasoning applies: findings carry no guidance prose, so a missing KB entry means a finding with no remediation.

---

# 6. Scoring and Prioritization

## 6.1 Both Are Pinned

`../00_OVERVIEW/01_PRD.md` §11 defines a weighted, configurable score. `../06_AI/RISK_PRIORITIZATION.md` defines priority ordering.

A silent change to either alters every customer's assessment, so both have pinned baselines in `REGRESSION_TESTING.md` §6.

## 6.2 Score Tests Cover the Boundaries

| Case | Expectation |
|------|-------------|
| No findings at all | The maximum score |
| Every check passed | The maximum score |
| One Critical | A specific documented value |
| Many Low findings | Bounded below by the algorithm |
| A scan that failed | `null`, **not** `0` |
| A partial scan | `null` |

## 6.3 A Failed Scan Scores `null`, Never Zero

The single most important assertion about scoring.

`../08_SECURITY/OUTPUT_ENCODING.md` §5.4 and `../05_FRONTEND/COMPONENT_GUIDELINES.md` §8.3 both require `null` to render as an explicit absence. A score of `0` means "we checked and it is terrible"; `null` means "we did not finish checking".

Displaying the second as the first tells a customer their site scored zero when it was never assessed, which is the exaggeration `../00_OVERVIEW/00_PROJECT_VISION.md` §4 rules out — introduced by a formatting default rather than by a bad rule.

## 6.4 Weight Configuration Is Tested, Not Assumed

The score is configurable. Tests assert that changing a weight changes the score in the documented direction and magnitude, and that weights summing to something other than the expected total are rejected.

An unconstrained weight configuration is a way to produce a score nobody can explain.

---

# 7. Validators, Redactors, Encoders

## 7.1 Validators Are Corpus-Driven

`../08_SECURITY/INPUT_VALIDATION.md`'s URL validator is tested against every entry in `TEST_DATA.md` §9's `urls.yaml`:

```python
@pytest.mark.parametrize("case", load_corpus("urls"))
def test_url_validator_against_corpus(case):
    if case.expect == "rejected":
        with pytest.raises(ValidationError):
            validate_target_url(case.payload)
    else:
        validate_target_url(case.payload)
```

One test function, hundreds of cases, and a new corpus entry is covered without touching the test. `../08_SECURITY/VERIFICATION.md` §6.2's shared-corpus argument applies.

## 7.2 DNS Resolution Is Stubbed, Not Skipped

The stages in `../08_SECURITY/INPUT_VALIDATION.md` §6.5 and §6.6 involve DNS, which would make these integration tests.

The resolver is injected, so a stub returns controlled addresses:

```python
def test_public_hostname_resolving_to_private_is_rejected(stub_resolver):
    stub_resolver.set("internal.example.com", ["10.0.0.5"])

    with pytest.raises(BlockedUrlTarget):
        validate_target_url("https://internal.example.com/")
```

This keeps the SSRF logic at unit level where it can be exhaustively tested, and `INTEGRATION_TESTING.md` §7 separately asserts that worker egress restrictions hold.

## 7.3 The Multi-Record Case Is Explicitly Tested

`../08_SECURITY/INPUT_VALIDATION.md` §6.5: every returned address is checked, not the first.

```python
def test_mixed_public_and_private_resolution_is_rejected(stub_resolver):
    stub_resolver.set("mixed.example.com", ["203.0.113.10", "10.0.0.5"])

    with pytest.raises(BlockedUrlTarget):
        validate_target_url("https://mixed.example.com/")
```

A validator sampling the first address passes a naïve test and permits a real bypass.

## 7.4 Redactors Are Tested for Both Directions

| Assertion |
|-----------|
| A known secret pattern is redacted |
| A key name survives redaction |
| A non-secret value is **not** redacted |
| An already-redacted value is idempotent under a second pass |
| Output length does not leak the input length |

The third is the one that matters for product quality: a redactor that removes too much destroys the evidence, and `../07_REPORTS/TECHNICAL_REPORT.md` needs the evidence to be readable.

The fourth exists because `../08_SECURITY/PRIVACY.md` §6.2 runs redaction twice.

## 7.5 Encoders Are Tested Per Destination

`../08_SECURITY/OUTPUT_ENCODING.md` §13 lists nine destinations. Each encoder is unit-tested against `injection.yaml`.

Unit tests prove the encoder transforms correctly. They do **not** prove the property — `SECURITY_TESTING.md` §7 asserts in a real browser that nothing executes, because `../08_SECURITY/XSS.md` §14.1 notes that double-encoded and SVG vectors produce output that looks escaped and runs anyway.

Both levels are needed and neither substitutes.

---

# 8. Service Layer

## 8.1 Repositories Are Injected

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9 has services depend on repository interfaces.

```python
def test_scan_request_rejected_for_unverified_website():
    repo = FakeWebsiteRepository()
    website = repo.add(WebsiteFactory.build(status=WebsiteStatus.PENDING_VERIFICATION))

    with pytest.raises(WebsiteNotVerified):
        ScanService(websites=repo, scans=FakeScanRepository()).request_scan(
            website_id=website.id, user=UserFactory.build()
        )
```

## 8.2 Fakes, Not Mocks, for Repositories

A fake is a working in-memory implementation. A mock asserts calls.

| Approach | Tests |
|----------|-------|
| Fake repository | That the service produces the right *outcome* |
| Mocked repository | That the service makes the right *calls* |

The second couples the test to the implementation, so a refactor that preserves behaviour breaks it. `TEST_STRATEGY.md` §3.2's principle: test what would break if the behaviour were wrong, not what would break if the code were rearranged.

## 8.3 What the Service Layer Cannot Verify at Unit Level

| Behaviour | Why | Level |
|-----------|-----|-------|
| Quota enforcement under concurrency | Needs a real row lock | Integration |
| Ownership as a query predicate | Needs a real query | Integration and API |
| Enqueue-after-commit ordering | Needs a real transaction | Integration |
| Uniqueness constraint violations | Needs a real constraint | Integration |

A fake repository cannot reproduce a row lock, so a unit test of quota logic proves the arithmetic and not the enforcement. `INTEGRATION_TESTING.md` §5.3 covers the enforcement.

---

# 9. Frontend Unit Testing

## 9.1 Vitest, and What Is Covered

| Area | Target |
|------|-------:|
| Custom hooks | 90% |
| Utilities and formatters | 90% |
| Zod schemas | 90% |
| API client logic | 90% |
| Context reducers | 85% |
| Presentational components | Covered by `FRONTEND_TESTING.md` |

## 9.2 Hooks Are Tested Without Components

```typescript
it('serialises concurrent refreshes into one request', async () => {
  const refresh = vi.fn().mockResolvedValue(tokenResponse)

  const { result } = renderHook(() => useAuthRefresh(refresh))
  await Promise.all([result.current.refresh(), result.current.refresh(), result.current.refresh()])

  expect(refresh).toHaveBeenCalledTimes(1)
})
```

`../05_FRONTEND/API_CLIENT.md` §9 serializes refreshes through one shared promise, and `../08_SECURITY/AUTHENTICATION.md` §6.5 explains why: a burst of concurrent `401`s must produce exactly one refresh, or several racing attempts look like token reuse and revoke the family.

That is a security-relevant behaviour testable entirely at unit level, which makes it a good example of §3's placement rule.

## 9.3 Zod Schemas Are Tested Against the Same Corpus as Pydantic

`../08_SECURITY/INPUT_VALIDATION.md` §4.1 states that client validation has no security value. It still has correctness value, and a client schema that accepts what the server rejects produces a confusing user experience.

So both are tested against shared cases, and `SECURITY_TESTING.md` §5.2 asserts the stronger property: every client-side rule has a server-side counterpart, verified by submitting each invalid value directly to the API.

## 9.4 Formatters Are Tested for the `null` Case

```typescript
it('renders a null score as an absence indicator, never zero', () => {
  expect(formatScore(null)).toBe('—')
  expect(formatScore(0)).toBe('0')
})
```

The same invariant as §6.3, at the other end of the stack. It is asserted in both places because either could break it independently.

## 9.5 Token Storage Is Asserted to Be Non-Persistent

```typescript
it('never writes the access token to persistent storage', () => {
  setAccessToken('a-token')

  expect(localStorage.getItem('access_token')).toBeNull()
  expect(Object.values(localStorage).some(v => v.includes('a-token'))).toBe(false)
  expect(Object.values(sessionStorage).some(v => v.includes('a-token'))).toBe(false)
})
```

`../05_FRONTEND/AUTH_FLOW.md` §3.2 and `../08_SECURITY/AUTHENTICATION.md` §5.3. The second and third assertions scan all of storage rather than one key, because a future change might store the token inside a serialized state blob.

---

# 10. Mocking Policy

## 10.1 What Is Mocked

| Dependency | Approach |
|-----------|----------|
| Outbound HTTP | Always stubbed — `TEST_DATA.md` §6.1 |
| DNS resolution | Injected resolver stub |
| The clock | Injected clock — `TEST_DATA.md` §11.2 |
| AI providers | Recorded responses — `TEST_DATA.md` §8 |
| Email delivery | Captured, not sent |
| Object storage | In-memory implementation |
| Repositories | Fakes, not mocks |
| The database | **Not mocked** — integration level |
| Redis | **Not mocked** — integration level |

## 10.2 Do Not Mock What You Own and Can Run

The database and Redis are not mocked because a mock of them tests the mock. `README.md` §7.1's SQLite argument is the same point: a substitute that behaves differently from the real thing hides exactly the defects worth finding.

## 10.3 Mock at the Boundary, Not Inside

Stub the HTTP transport, not the scanner's internal helper functions.

Stubbing internals means the test passes when the internals change incorrectly. Stubbing the boundary means the code under test runs in full, with only the outside world replaced.

## 10.4 Excessive Mocking Is an Architectural Signal

If a unit test needs six mocks, the unit has six dependencies, which usually means it is doing too much.

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §10's dependency rules exist partly to prevent this. Difficulty testing is treated as a design problem rather than a testing problem — `README.md` §2.2.

---

# 11. Fixtures and Isolation

## 11.1 Fixture Scopes

| Scope | Used For | Examples |
|-------|----------|----------|
| Session | Immutable, expensive | Loaded corpora, parsed scanner fixtures |
| Module | Shared read-only setup | Rule instances |
| Function | Anything mutable | Fakes, factories, the clock |

## 11.2 Session Scope Only for Immutable Data

A session-scoped mutable fixture is shared state, and shared state is the primary cause of ordering dependence.

`TEST_DATA.md` §11.3 randomizes ordering in CI, which turns a latent ordering dependence into an immediate failure rather than an intermittent one months later.

## 11.3 Isolation Requirements

| Requirement |
|-------------|
| No test depends on another test having run |
| No test depends on declaration order |
| No test mutates a session-scoped fixture |
| No test writes to the filesystem outside a temporary directory |
| No test leaves a background task running |
| Every test passes when run alone |
| Every test passes under random ordering |

## 11.4 Every Test Must Pass Alone

`pytest tests/path::test_name` in isolation. A test that only passes as part of a group has an undeclared dependency, and that dependency will eventually break on an unrelated change.

This is checked by the random-ordering run rather than by a separate pass, since random ordering surfaces the same class of problem more cheaply.

---

# 12. Rules

| Rule |
|------|
| A unit test has no database, Redis, filesystem, network, or subprocess |
| A unit test runs in under 5 ms |
| A test needing a container is an integration test regardless of location |
| Arrange, act, and assert are visually separable |
| Test names state the behaviour |
| One behaviour per test; parametrize variation |
| Every scanner rule has positive, negative, and **ambiguous** fixtures |
| Every positive fixture asserts severity **and** confidence |
| Evidence redaction is asserted per rule that can capture a secret |
| A `Passed` result is asserted as an outcome, not as absence |
| Rule failure isolation is asserted at engine level |
| Rules are tested against malformed and non-applicable input |
| Every rule is asserted to have a knowledge base entry |
| A failed or partial scan scores `null`, never `0` |
| Score weight configuration is tested, not assumed |
| Validators are corpus-driven and parametrized |
| DNS is stubbed via an injected resolver, not skipped |
| Multi-record DNS responses are explicitly tested |
| Redactors are tested for over-redaction and idempotency |
| Encoders are unit-tested and also asserted in a browser |
| Repositories are replaced with fakes, never mocks |
| Neither the database nor Redis is mocked |
| Mocking happens at the boundary, not inside |
| Six mocks in one test is an architectural signal |
| The access token is asserted absent from all persistent storage |
| Session-scoped fixtures hold only immutable data |
| Every test passes alone and under random ordering |

---

# 13. Summary

Unit tests carry the bulk of the suite by count and are defined by what they lack: no database, no Redis, no filesystem, no network. Speed follows from that rather than being optimized toward, so a "unit test" taking 200 ms has a dependency it should not have and is an integration test wherever it happens to live.

The section that justifies the document is scanner rule testing, because a rule that fires incorrectly is the platform's most expensive defect — it tells a customer their website has a weakness it does not have, costs them hours, and spends trust that subsequent correct findings do not recover. Three fixture classes are mandatory, and the third is the one that matters. Positive and negative fixtures are obvious and everyone writes them; the **ambiguous** fixture is what catches an over-confident rule. A page whose generator tag says WordPress 6.4 while a stylesheet suggests 6.2 has no confident answer, and a rule that reports 6.4 anyway passes every positive fixture while being wrong. That is the only place the product's commitment to minimizing false positives becomes testable.

Two assertions in this document are about the platform not overstating itself. Every positive fixture asserts **confidence** alongside severity, because a right severity at the wrong confidence is misreporting. And a failed or partial scan scores `null` rather than `0`, because `0` means "we checked and it is terrible" while `null` means "we did not finish" — rendering the second as the first tells a customer their site scored zero when it was never assessed, which is exaggeration introduced by a formatting default rather than by a bad rule. That invariant is asserted at both ends of the stack, in the scorer and in the frontend formatter, because either could break it independently.

The mocking policy comes down to one distinction: fakes, not mocks, for anything you own. A fake repository tests that the service produces the right *outcome*; a mocked one tests that it makes the right *calls*, which couples the test to the implementation so a behaviour-preserving refactor breaks it. The database and Redis are not substituted at all, because a mock of them tests the mock — the same reasoning that rules out SQLite. And six mocks in a single test is read as an architectural signal rather than a testing inconvenience.

Finally, two boundaries are drawn explicitly. SSRF validation stays at unit level via an injected resolver, so the logic can be exhaustively tested against the shared corpus — including the multi-record case where a validator sampling the first address passes a naïve test and permits a real bypass. And encoders are unit-tested *and* asserted in a real browser, because unit tests prove the transformation while only a browser proves nothing executed.

---

# 14. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `INTEGRATION_TESTING.md`
- `API_TESTING.md`
- `FRONTEND_TESTING.md`
- `SECURITY_TESTING.md`
- `REGRESSION_TESTING.md`
- `COVERAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../04_API/findings.md`
- `../05_FRONTEND/API_CLIENT.md`
- `../05_FRONTEND/AUTH_FLOW.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../06_AI/RISK_PRIORITIZATION.md`
- `../07_REPORTS/TECHNICAL_REPORT.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/VERIFICATION.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Unit Testing specification |
