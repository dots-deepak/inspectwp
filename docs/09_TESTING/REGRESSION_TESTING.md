# InspectWP - Regression Testing

**Project:** InspectWP  
**Document:** Regression Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Most tests verify that something works. Regression tests verify that something **has not changed** — and for InspectWP a specific class of silent change is the most damaging defect the platform can ship.

A scanner rule's severity, the score algorithm's output, a report's structure, a knowledge base entry's remediation: each is a claim the product makes about a customer's website. If any changes without a decision, every customer's assessment changes with it, and the change is invisible until someone notices their score moved for no reason they can identify.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment to never exaggerating implies a second commitment nobody states: never *silently revise*. This document is how that is enforced.

---

# 2. Scope

## In Scope

- The pinned-baseline model
- Baseline change governance
- Scanner rule output baselines
- Score and prioritization baselines
- Report structure baselines
- Knowledge base baselines
- Critical path coverage
- Authentication and authorization regression
- AI regression under non-determinism
- Release regression suite

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| New-behaviour testing | The per-level documents |
| Coverage measurement | `COVERAGE.md` |
| Performance regression | `PERFORMANCE_TESTING.md` §11 |
| Contract regression | `API_TESTING.md` §12.2 |
| Fixture data | `TEST_DATA.md` |

---

# 3. The Pinned-Baseline Model

## 3.1 What a Baseline Is

A committed record of an output for a known input.

```
tests/baselines/
├── scanner/
│   ├── wordpress_default.json          every finding, severity, confidence
│   ├── wordpress_hardened.json
│   ├── wordpress_exposed_config.json
│   └── … one per fixture
├── scoring/
│   └── score_matrix.json               input finding sets → expected scores
├── prioritization/
│   └── priority_matrix.json            finding sets → expected ordering
├── reports/
│   ├── executive_structure.json        section types and order
│   ├── technical_structure.json
│   └── verification_structure.json
├── knowledge_base/
│   └── kb_v1.json                      checksum per entry
└── api/
    └── openapi.json                    the committed contract
```

## 3.2 Why Pinning Rather Than Range Assertions

An assertion that a Critical finding produces a "low" score tolerates the score moving from 22 to 31. A pinned value of 22 does not.

The looser form seems more robust and it defeats the purpose: the whole point is to detect a change nobody intended, and a range large enough to be stable is large enough to hide the change.

## 3.3 What Gets Pinned

| Pinned | Not Pinned |
|--------|-----------|
| Finding output per fixture | Log message wording |
| Score per input set | Response latency |
| Priority ordering | UUID values |
| Report section types and order | Generation timestamps |
| Knowledge base entry checksums | Internal function names |
| The OpenAPI document | Database row counts |
| Severity mapping per check | Cache hit rates |

The distinction: a value that appears in a customer-visible claim is pinned. An implementation detail is not — pinning those produces a brittle suite that trains people to update baselines reflexively, which is exactly the habit §4 exists to prevent.

---

# 4. Baseline Change Governance

## 4.1 A Baseline Change Requires a Recorded Justification

`TEST_STRATEGY.md` §9.2. When a baseline changes, the pull request states:

| Required |
|----------|
| Which baseline changed |
| What the old and new values are |
| Why the change is correct |
| What customer-visible effect it has |
| Whether a version identifier must increment |

## 4.2 Why the Ceremony

Without it, updating a baseline becomes the reflexive fix for a failing test, and the pin stops meaning anything — which was the entire value.

The friction is deliberate and proportionate: a baseline change is a change to what the product tells customers, and that deserves a paragraph.

## 4.3 Some Changes Require a Version Increment

| Change | Increment |
|--------|-----------|
| A rule's severity | `rule_set_version` |
| A rule's detection logic | `rule_version` |
| The score algorithm | `score_algorithm_version` |
| The priority algorithm | `priority_algorithm_version` |
| A knowledge base entry | `knowledge_base_version` |
| A report's structure | `report_version` |
| Scanner behaviour | `scanner_version` |

`../03_DATABASE/scan_sessions.md` records these on every scan so a historical scan remains interpretable under the rules that produced it.

## 4.4 Version Pinning Is What Makes Historical Data Honest

The property that makes the whole model coherent.

A scan from March was assessed under March's rules. If a rule's severity is raised in July, the March scan must not retroactively display the new severity — that would silently rewrite history and make a trend chart meaningless.

`../07_REPORTS/REPORT_ENGINE.md` regenerates a report using the versions pinned on its scan session, which is why `INTEGRATION_TESTING.md` §8.3 asserts those fields are populated. A scan with a null version is a scan whose results cannot be explained later.

## 4.5 A Baseline Change Without a Version Increment Is a Defect

```python
def test_severity_changes_require_a_rule_set_version_increment():
    committed = load_baseline("scanner/severity_map.json")
    current = current_severity_map()

    if committed != current:
        assert CURRENT_RULE_SET_VERSION > committed["rule_set_version"], (
            "Severity changed without incrementing rule_set_version"
        )
```

Automated, because the human step in §4.1 is exactly the kind of thing that gets skipped under deadline pressure.

---

# 5. Scanner Rule Regression

The highest-value baselines in the platform.

## 5.1 Every Fixture Has a Committed Expected Output

`TEST_DATA.md` §6.7. Each fixture's `expected/<name>.json` lists every finding it must produce.

```python
@pytest.mark.parametrize("fixture", ALL_SCANNER_FIXTURES)
async def test_fixture_output_matches_its_baseline(fixture, http_stub, db):
    http_stub.load_fixture(fixture)

    scan = await run_scan(await create_website(db))

    assert normalize(scan.findings) == load_baseline(f"scanner/{fixture}.json")
```

## 5.2 The Comparison Includes Confidence and Evidence Shape

| Compared | Reason |
|----------|--------|
| Check identifier | The rule fired |
| Severity | The claim's weight |
| Confidence | `../02_SCANNER/RULE_ENGINE.md` §16 — a right severity at wrong confidence is misreporting |
| Risk level, including `Passed` | `../00_OVERVIEW/01_PRD.md` §9 |
| Evidence keys present | The evidence structure |
| Redaction markers present | Third-party secrets stay out |
| Finding count | No silent additions |

Evidence *values* are not compared beyond redaction markers, because a fixture's excerpt boundaries may legitimately shift by a character.

## 5.3 A Cross-Fixture Change Is the Signal Worth Catching

The reason this suite exists in this form.

A change to one rule that alters output for an unrelated fixture means the change was broader than intended — a shared helper modified, a parser behaviour changed, a severity constant reused.

```
Change intended:  HDR-002 severity High → Critical
Baselines failing: wordpress_default, no_security_headers,     ← expected
                   wordpress_hardened, weak_tls                ← NOT expected
```

The last two failing is the finding. Without per-fixture baselines the change would ship, and four rule families would report differently for a reason nobody recorded.

## 5.4 Rule Removal and Addition

| Change | Handling |
|--------|----------|
| A new rule | Every affected baseline updates; `rule_set_version` increments |
| A removed rule | Same, plus a deprecation note in `../02_SCANNER/SCANNER_CATALOG.md` |
| A renamed check identifier | **Forbidden** — identifiers are permanent |

Check identifiers are permanent because `../03_DATABASE/finding_instances.md` stores them on historical findings and `../02_SCANNER/SCANNER_CATALOG.md` §12 maps them to knowledge base entries. Renaming would orphan every historical finding.

## 5.5 The Ambiguous Fixtures Are Pinned Too

`UNIT_TESTING.md` §5.3's ambiguous class has baselines like any other — including baselines that record *no finding* or a reduced confidence.

A change that makes an ambiguous case produce a confident finding fails the baseline. That is the false-positive regression the product most needs to catch, and it is invisible without a pinned "we deliberately say nothing here".

---

# 6. Score and Prioritization Regression

## 6.1 The Score Matrix

```json
{
  "score_algorithm_version": "1.0",
  "cases": [
    { "findings": [],                                    "score": 100 },
    { "findings": ["all_passed"],                        "score": 100 },
    { "findings": ["1_critical"],                        "score": 42 },
    { "findings": ["1_high"],                            "score": 68 },
    { "findings": ["5_low"],                             "score": 87 },
    { "findings": ["1_critical", "3_high", "10_medium"], "score": 19 },
    { "findings": ["scan_failed"],                       "score": null },
    { "findings": ["scan_partial"],                      "score": null }
  ]
}
```

## 6.2 Why the Score Needs a Pin More Than Anything Else

`../00_OVERVIEW/01_PRD.md` §11 makes it weighted and configurable, which means it is easy to change and the change is invisible.

The score is the single number a customer looks at. A refactor that shifts it from 68 to 61 for the same findings tells every customer their security got worse, with no corresponding change in their website — and support has no way to explain it.

## 6.3 The `null` Cases Are in the Matrix

The last two rows. `UNIT_TESTING.md` §6.3 and `../08_SECURITY/OUTPUT_ENCODING.md` §5.4: a failed or partial scan scores `null`, never `0`.

Including them in the pinned matrix means a change that starts returning `0` fails here rather than reaching a customer who is told their site scored zero when it was never assessed.

## 6.4 Priority Ordering Is Pinned as a Sequence

`../06_AI/RISK_PRIORITIZATION.md` produces an ordering, so the baseline is a list rather than a set.

```python
def test_priority_ordering_matches_the_baseline():
    for case in load_baseline("prioritization/priority_matrix.json")["cases"]:
        assert [f.check_id for f in prioritize(build_findings(case["input"]))] == case["expected_order"]
```

An ordering that changes is a change to what the product tells a customer to fix first, which is the most actionable claim it makes.

## 6.5 Weight Configuration Changes Are Baseline Changes

The score is configurable, so a default weight change alters every score.

Default weights are pinned in the matrix, and a change to them follows §4.1's governance with a `score_algorithm_version` increment.

---

# 7. Report Regression

## 7.1 Structure Is Pinned; Prose Is Not

| Pinned | Not Pinned |
|--------|-----------|
| Section types and their order | AI narrative text |
| Which sections appear per report type | Exact phrasing of static copy |
| Field presence per section | Timestamps |
| Findings included and their order | Report identifier |
| Metadata fields | Artifact checksum |

`../07_REPORTS/REPORT_ENGINE.md` §6's discriminated-union section model makes structure enumerable, which is what makes it pinnable.

## 7.2 Reproducibility Is Asserted Directly

```python
async def test_regenerating_a_report_produces_equivalent_content(db):
    first = await generate_report(scan_session_id, ReportType.TECHNICAL)
    second = await generate_report(scan_session_id, ReportType.TECHNICAL)

    assert normalize(first.content) == normalize(second.content)
```

`../07_REPORTS/README.md`'s principle that every report is reproducible from its originating scan session. `normalize` strips the non-deterministic fields in §7.1.

Two generations differing means something outside the scan session is influencing output — a live clock, a current knowledge base version rather than the pinned one, or unstable finding ordering. Each is a real defect and each is invisible without this test.

## 7.3 PDF Comparison Is Structural

`TEST_DATA.md` §7.3. Byte comparison is fragile — a Chromium patch changes output without changing meaning.

| Compared | Not Compared |
|----------|-------------|
| Extracted text content | Rendered pixels |
| Page count | Font rasterization |
| Section headings present | Byte-level layout |
| Embedded resource count | File size |

Visual review is a manual procedure per `TEST_STRATEGY.md` §12.

## 7.4 AI Narrative Presence Is Pinned; Its Content Is Not

A baseline records *that* an executive report has a narrative section and that a technical report's narrative is per-finding. It does not record the text.

`INTEGRATION_TESTING.md` §9.6 separately asserts that a report generates without narrative when the AI budget is exhausted — so the section's presence is conditional and both conditions are pinned.

---

# 8. Knowledge Base Regression

## 8.1 Entries Are Checksummed

```json
{
  "knowledge_base_version": "1.0",
  "entries": {
    "KB-HDR-001": { "checksum": "3f7a2b91…", "hosting_environments": 11 },
    "KB-HDR-002": { "checksum": "9e1a3c7d…", "hosting_environments": 11 }
  }
}
```

A content change alters the checksum and fails the baseline, requiring a `knowledge_base_version` increment per §4.3.

## 8.2 Why Knowledge Base Content Is Version-Governed

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` provides remediation guidance, and `ADR-009` versions it.

A report generated in March cited March's guidance. If an entry is corrected in July and the March report regenerates with July's text, the report is no longer a record of what the customer was told — which breaks the reproducibility property in §7.2.

## 8.3 Structural Completeness Is Asserted

| Assertion |
|-----------|
| Every rule has exactly one knowledge base entry |
| Every entry maps to exactly one rule |
| Every entry covers all 11 hosting environments |
| Every entry has fix time and difficulty |
| Every reference is to an authoritative source |
| No entry contains a CVE identifier in Phase 1 |

`../02_SCANNER/SCANNER_MODULES.md` §23 and `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §5 and §10.

The last assertion pairs with `../06_AI/HALLUCINATION_PREVENTION.md` §6.3's CVE grounding check: Phase 1 holds no CVE data, so a CVE appearing anywhere — in AI output or in a knowledge base entry — is fabricated.

---

# 9. Critical Paths

The flows whose breakage is unacceptable, covered by regression tests at every level and included in the release suite.

| # | Path | Levels |
|---|------|--------|
| 1 | Register → verify → login | API, E2E |
| 2 | Login → token → authenticated request | Unit, API, E2E |
| 3 | Token expiry → refresh → continue | Unit, API, E2E |
| 4 | Add website → verify ownership | API, integration, E2E |
| 5 | Request scan → execute → findings persisted | Integration, E2E |
| 6 | Findings → score computed | Unit, integration |
| 7 | Generate report → store → download | Integration, E2E |
| 8 | Create share link → unauthenticated access | API, E2E |
| 9 | Cross-tenant access denied | API, generated sweep |
| 10 | Quota enforced under concurrency | Integration |
| 11 | Per-domain limit holds across accounts | Integration |
| 12 | Password change revokes sessions | API, E2E |
| 13 | Deletion request → grace period → completion | API |
| 14 | Data export produces valid content | API |

## 9.1 Paths 10 and 11 Need Real Concurrency

`INTEGRATION_TESTING.md` §5.3 and §6.2. A sequential version of either passes with a broken implementation, which makes them the two critical paths most likely to be silently unverified.

## 9.2 Path 3 Is the Most Refactor-Sensitive

`FRONTEND_TESTING.md` §11.2. Transparent token refresh touches the API client, the auth context, the middleware, and the refresh endpoint — four components, any of which can be changed without the change's author realizing the interaction.

A user seeing a login screen because a token expired mid-session is a visible product failure with no error message.

---

# 10. Authentication and Authorization Regression

## 10.1 Both Are Fully Covered by Generated Sweeps

`API_TESTING.md` §11. Which means authorization regression is structurally prevented rather than periodically checked: a change that breaks cross-tenant isolation on any route fails the sweep for that route.

## 10.2 Session Behaviour Is Pinned

| Pinned |
|--------|
| Access token lifetime: 15 minutes |
| Refresh sliding window: 30 days |
| Absolute session ceiling: 180 days |
| Reset token lifetime: 1 hour |
| Verification token lifetime: 24 hours |

A lifetime change is a security decision, and pinning means it cannot happen as an incidental configuration edit.

## 10.3 The Claim Set Is Pinned

```python
def test_access_token_claims_match_the_baseline():
    claims = decode(issue_access_token(UserFactory.build()))
    assert set(claims) == set(load_baseline("api/token_claims.json"))
```

`../04_API/AUTHENTICATION.md` §4.1 and `../08_SECURITY/JWT.md` §10. An added claim is a disclosure decision — the payload is base64, not encrypted — and a removed claim breaks verification.

Pinning the exact set catches both, including the case where someone adds an email address for convenience.

---

# 11. AI Regression Under Non-Determinism

## 11.1 What Can Be Pinned

| Pinned | Not Pinned |
|--------|-----------|
| Prompt template structure | Model output text |
| Which context sources feed each prompt | Token counts |
| Output schema shape | Latency |
| Validation gate behaviour on fixtures | Grounding accuracy rate |
| Redaction patterns applied | Provider selection under failover |
| The absence of finding fields in output schemas | — |

## 11.2 Prompt Templates Are Checksummed

```python
def test_prompt_templates_match_their_baseline():
    for name, template in ALL_PROMPT_TEMPLATES.items():
        expected = load_baseline("ai/prompts.json")[name]
        assert sha256(template.raw) == expected["checksum"], (
            f"Prompt {name} changed — increment prompt_version"
        )
```

`../06_AI/PROMPTS.md` versions templates, and `../03_DATABASE/` records `prompt_version` on generated content.

A prompt change alters every subsequent narrative. Pinning means it is a decision with a version rather than a silent edit — and it matters more than it appears to, because a prompt edit is the easiest way to accidentally weaken the untrusted-content delimiting in `../06_AI/PROMPTS.md` §7.

## 11.3 Output Schemas Are Pinned for What They Lack

```python
def test_no_ai_output_schema_contains_a_finding_field():
    forbidden = {"severity", "score", "risk_level", "check_id", "confidence", "finding"}
    for schema in ALL_AI_OUTPUT_SCHEMAS:
        assert not (set(schema.model_fields) & forbidden), schema.__name__
```

`../06_AI/AI_ARCHITECTURE.md` §13 makes findings structurally unwritable by AI, and `../08_SECURITY/OUTPUT_ENCODING.md` §12.4 identifies this as the containment that bounds prompt injection to narrative corruption.

Asserting for **absence** is the right form — the same shape as `API_TESTING.md` §7.1's `405` assertions. A field added for convenience would silently remove the guarantee.

## 11.4 Grounding Accuracy Is Measured, Not Pinned

`../06_AI/HALLUCINATION_PREVENTION.md` §11's evaluation suite reports a rate against real model output, nightly, and does not gate.

`../08_SECURITY/VERIFICATION.md` §12.1: type gates prove validation ran, and only measurement tells you whether it is good enough. A pinned accuracy figure would fail whenever a provider updated a model, which is not a regression in InspectWP.

The rate is tracked as a trend, and a sustained decline is investigated rather than blocking a release.

---

# 12. The Release Regression Suite

## 12.1 What Runs

```
Release candidate
      │
      ▼
Full unit · integration · API · frontend suites
      │
      ▼
All pinned baselines compared
      │
      ▼
Full E2E across the browser matrix
      │
      ▼
All 14 critical paths
      │
      ▼
Security suite · static gates · dependency scan
      │
      ▼
Performance benchmarks
      │
      ▼
Self-scan against staging
      │
      ▼
Migration forward and backward on production-sized data
      │
      ▼
Release
```

## 12.2 Baseline Comparison Is a Gate

`TEST_STRATEGY.md` §7.2: a gate blocks, and there is no soft-fail category.

A baseline diff at release time without a recorded justification means someone changed a customer-visible claim without deciding to. That is precisely the case this document exists to stop.

## 12.3 The Suite Is Also the Rollback Signal

If a release is rolled back, the same suite runs against the restored version to confirm it is healthy.

`../10_DEPLOYMENT/RELEASE_PROCESS.md` covers the rollback procedure. A rollback that restores a version nobody verified is a second incident.

---

# 13. Rules

| Rule |
|------|
| Customer-visible outputs are pinned exactly, never as ranges |
| Implementation details are not pinned |
| A baseline change requires a recorded justification in the pull request |
| A baseline change requiring a version increment is asserted automatically |
| Version identifiers are pinned on every scan session |
| Historical scans display the severities that produced them |
| Every scanner fixture has a committed expected output |
| Baselines compare severity, confidence, risk level, and evidence structure |
| A cross-fixture baseline failure is treated as the signal, not noise |
| Check identifiers are permanent and never renamed |
| Ambiguous fixtures are pinned, including "no finding" outcomes |
| The score matrix includes the `null` cases |
| Priority ordering is pinned as a sequence |
| Default score weights are pinned |
| Report structure is pinned; prose is not |
| Report reproducibility is asserted by double generation |
| PDF comparison is structural, never byte-level |
| Knowledge base entries are checksummed and version-governed |
| No knowledge base entry contains a CVE identifier in Phase 1 |
| The 14 critical paths run at every level and at release |
| Token lifetimes and the claim set are pinned |
| Prompt templates are checksummed |
| AI output schemas are asserted to lack finding fields |
| Grounding accuracy is measured as a trend, never pinned |
| Baseline comparison is a release gate |
| The regression suite runs against a rolled-back version |

---

# 14. Summary

Regression testing here defends against a specific failure the product cannot tolerate: a silent revision of what it tells customers. The Project Vision's commitment to never exaggerating implies a second commitment nobody usually states — never silently revise — and a score that moves from 68 to 61 for identical findings tells every customer their security got worse with no corresponding change to their website, and gives support no way to explain it.

The model is exact pinning rather than range assertions, and the reasoning is that a range robust enough to be stable is wide enough to hide the change it exists to catch. What gets pinned is anything appearing in a customer-visible claim: finding output per fixture, scores, priority ordering, report structure, knowledge base checksums, token claims, prompt templates. What does not get pinned is implementation detail, because pinning those produces a brittle suite that trains people to update baselines reflexively — which destroys the value of every other pin.

The governance around baseline changes is the load-bearing part. A change requires a recorded justification, and where it affects a customer-visible claim it requires a version increment — asserted automatically, because the human step is exactly what gets skipped under deadline pressure. Version pinning on every scan session is what makes historical data honest: a March scan was assessed under March's rules, and if a severity is raised in July the March scan must not retroactively display the new value, or every trend chart becomes meaningless.

The single most valuable signal this suite produces is a **cross-fixture** baseline failure. Changing `HDR-002`'s severity should fail the baselines for fixtures containing that header and no others. When unrelated fixtures also fail, the change was broader than intended — a shared helper, a parser behaviour, a reused constant — and that is a defect that would otherwise ship with four rule families reporting differently for a reason nobody recorded.

Two pinned cases deserve particular note. The score matrix includes the `null` rows for failed and partial scans, so a change that starts returning `0` fails here rather than telling a customer their site scored zero when it was never assessed. And the ambiguous scanner fixtures are pinned including their "no finding" outcomes, which is the only way a false-positive regression becomes visible — a pinned record of "we deliberately say nothing here".

AI is handled by pinning what is stable and measuring what is not. Prompt templates are checksummed, because a prompt edit alters every subsequent narrative and is the easiest way to accidentally weaken the untrusted-content delimiting. Output schemas are asserted for what they **lack** — no severity, no score, no check identifier — the same absence-assertion shape used for immutability, because a field added for convenience would silently remove the containment that bounds prompt injection to narrative corruption. Grounding accuracy is tracked as a trend rather than pinned, because a provider updating a model is not a regression in InspectWP and a gate that fails for external reasons gets disabled.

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
- `COVERAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/finding_instances.md`
- `../04_API/AUTHENTICATION.md`
- `../06_AI/PROMPTS.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/RISK_PRIORITIZATION.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../07_REPORTS/README.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/VERIFICATION.md`
- `../10_DEPLOYMENT/RELEASE_PROCESS.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Regression Testing specification |
