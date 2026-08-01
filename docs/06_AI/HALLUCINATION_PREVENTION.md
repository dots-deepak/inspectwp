# InspectWP - Hallucination Prevention

**Project:** InspectWP  
**Document:** Hallucination Prevention & Guardrails  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the controls that keep InspectWP's AI output truthful.

The problem is specific and severe. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 commits the platform to never exaggerating findings, to backing every issue with evidence collected during the scan, and to not reporting an unverifiable finding as confirmed. A language model produces plausible text, and plausible-but-wrong is the exact failure mode a security product cannot tolerate.

A fabricated CVE identifier in an InspectWP explanation is not a cosmetic defect. A user may cite it to a client, open a ticket against it, or spend a day investigating a vulnerability that does not exist. And once a customer discovers one invented fact, every other statement the product makes becomes suspect — including the deterministic findings that were correct.

The controls below are therefore layered, and the decisive ones do not depend on the model cooperating.

---

# 2. Scope

## In Scope

- The grounding contract
- What the AI may and may never state
- Structured output as a control
- The validation pipeline and its gates
- Automated grounding checks
- Confidence and hedging
- Source attribution
- Guardrails
- Evaluation and monitoring

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Prompt text and constraints | `PROMPTS.md` §5 |
| Context assembly | `CONTEXT_ENGINE.md` |
| Knowledge Base retrieval | `KNOWLEDGE_BASE_USAGE.md` |
| Pipeline placement of the validator | `AI_ARCHITECTURE.md` §9 |
| Redaction | `PRIVACY.md` |
| Model quality per provider | `MODEL_SELECTION.md` |

---

# 3. The Threat Model

## 3.1 Five Failure Modes

| Mode | Example | Severity |
|------|---------|----------|
| Fabricated identifier | Citing `CVE-2024-31337` that does not exist | Critical |
| Fabricated finding | Describing an SQL injection the scanner never detected | Critical |
| Severity inflation or deflation | Calling a medium finding critical, or the reverse | High |
| Fabricated remediation | Recommending a configuration absent from the Knowledge Base | High |
| Unsupported generalization | "Your site has no other issues" from a truncated context | Medium |

## 3.2 Fabricated Identifiers Are the Worst Case

A CVE identifier looks authoritative. It is short, formatted correctly, and indistinguishable from a real one without a lookup. A user who receives one in a report will treat it as fact.

`PROMPTS.md` §5.3 enumerates it first among prohibited inventions for this reason, and §6.3 below checks for it in validation — because a prompt constraint reduces probability while a validation gate removes the possibility of it reaching a user.

## 3.3 Severity Inflation Is the Most Likely

A model asked to explain why a finding matters will tend toward emphasis. Describing a medium-severity missing header in language appropriate to a critical exposure is the most probable single failure, and it directly violates `../00_OVERVIEW/00_PROJECT_VISION.md` §4's prohibition on exaggeration.

It is also the easiest to check mechanically, because the finding's severity is a known value (§6.4).

## 3.4 What the AI Structurally Cannot Do

Some failure modes are foreclosed by architecture rather than by validation.

| Cannot | Why |
|--------|-----|
| Create a finding | No AI service holds a findings writer; `AI_ARCHITECTURE.md` §13.1 |
| Change a severity | Severity absent from every AI output schema |
| Change a score | Score absent from every AI output schema |
| Change evidence | Evidence columns absent from every AI write path |
| Change a Knowledge Base reference | Absent from every AI output schema |

So a hallucinating model cannot make a critical finding disappear from a scan, and cannot invent a finding that appears in the findings table. What it can do is *describe* things wrongly in narrative fields — which is what the rest of this document addresses.

---

# 4. The Grounding Contract

## 4.1 The Rule

**Every factual claim in an AI output must trace to a field supplied in the context.**

## 4.2 Permitted Sources

The AI may state facts drawn from:

| Source | Supplied By |
|--------|-------------|
| Finding Instances | `CONTEXT_ENGINE.md` §4 |
| Evidence summaries | Same |
| Knowledge Base articles at their pinned version | `KNOWLEDGE_BASE_USAGE.md` §4 |
| Scan Session metadata and statistics | `CONTEXT_ENGINE.md` §5 |
| Category scores and weights | Same |
| Scan comparison groups | `CONTEXT_ENGINE.md` §6.3 |
| Website detection metadata | `CONTEXT_ENGINE.md` §4.6 |

Nothing else. There is no retrieval from the internet, no model-internal security knowledge treated as authoritative, and no inference from training data about WordPress vulnerabilities.

## 4.3 Prohibited Statements

| Prohibited | Rationale |
|------------|-----------|
| Any CVE identifier not supplied | `../02_SCANNER/SCANNER_CATALOG.md` maps rules to CWE and OWASP, not CVE; Phase 1 has no CVE correlation |
| Any vulnerability not in the findings | Detection is the scanner's exclusive responsibility |
| Any severity other than the recorded one | `../03_DATABASE/finding_instances.md` §11 makes severity a snapshot |
| Any CVSS value other than the recorded one | Same |
| Any rule or Knowledge Base identifier not supplied | Identifiers are catalog facts |
| Any remediation step absent from the article | `../03_DATABASE/knowledge_base.md` §9 |
| Any claim about a plugin, theme, or version not detected | Phase 1 does not enumerate plugins |
| Any claim that the site is secure | The scanner's rule set is finite; absence of findings is not proof of security |
| Any exploitation technique | `ADR-006` passive-only |

## 4.4 CVE Identifiers Deserve Particular Attention

InspectWP Phase 1 has no CVE data. `../02_SCANNER/SCANNER_CATALOG.md` §8 maps rules to OWASP categories and CWE identifiers; CVE correlation is a Phase 4 threat-intelligence capability per `../00_OVERVIEW/02_ROADMAP.md`.

So **any** CVE identifier in a Phase 1 AI output is fabricated by definition, which makes the check trivially decisive: the presence of a CVE pattern in output is an automatic rejection, with no need to verify whether the CVE exists.

That is a rare and valuable property. Most grounding checks require comparing output against input; this one requires only a regular expression.

## 4.5 "Your Site Is Secure" Is Prohibited

The scanner runs a finite rule set — 47 checks in Phase 1 per `../02_SCANNER/SCANNER_MODULES.md` §25. A clean scan means those 47 checks passed, not that the website is secure.

`../05_FRONTEND/TABLES.md` §9.4 handles this in the interface by stating the number of checks that ran. The AI is forbidden from the stronger claim, because "no issues found" is ambiguous between thorough and absent, and a security product asserting safety it cannot verify is the same exaggeration failure in the opposite direction.

---

# 5. Grounding by Construction

## 5.1 Three Structural Controls

Before validation, three design decisions make ungrounded output less likely.

```
Control 1 — Closed input set
  The context contains only declared fields.
  CONTEXT_ENGINE.md §3.3

Control 2 — Structured input
  Context is JSON with named fields, not prose.
  Each claim in the output has a locatable source.

Control 3 — Abort rather than degrade grounding
  If the Knowledge Base narrative or finding core fields
  cannot fit the window, the job fails.
  CONTEXT_ENGINE.md §10.2
```

## 5.2 Control 3 Is the Non-Obvious One

`AI_ARCHITECTURE.md` §4.3 and `CONTEXT_ENGINE.md` §10.2 both state it: a context that cannot include its grounding aborts.

The tempting alternative is to send the prompt with the Knowledge Base narrative truncated and let the model do its best. That produces exactly the failure this document exists to prevent — a model asked to explain a finding it has not been told the details of will fill the gap from training data, and the result will be plausible, fluent, and unverifiable.

No output is better than ungrounded output.

## 5.3 Shaping the Input Beats Instructing the Output

`CONTEXT_ENGINE.md` §4.4 excludes remediation steps rather than supplying them and instructing the model not to restate them. §6.2 of that document excludes evidence from the executive report context rather than instructing the model to omit it.

The principle generalizes: a fact not supplied cannot be misstated, while a fact supplied with an instruction against using it is a rule the output must be checked against. Where a control can be implemented as an absence, it is.

---

# 6. The Validation Pipeline

## 6.1 Four Gates

```
Provider response
      │
      ▼
┌─────────────────────────────────────────────────┐
│ Gate 1 — Parse                                  │
│   Valid JSON?                                   │
│   fail → one repair attempt                      │
└─────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────┐
│ Gate 2 — Schema                                 │
│   Required fields, types, length bounds          │
│   fail → one repair attempt                      │
└─────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────┐
│ Gate 3 — Grounding                              │
│   Automated checks in §6.3 – §6.9                │
│   fail → DISCARD                                 │
└─────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────┐
│ Gate 4 — Safety                                 │
│   Secrets, injection artifacts, contradiction    │
│   fail → DISCARD and flag for review             │
└─────────────────────────────────────────────────┘
      │
      ▼
ValidatedResponse
```

## 6.2 Gate 3 Failures Are Discarded, Not Repaired

`AI_ARCHITECTURE.md` §9.3 sets the policy. Format failures get one repair attempt; grounding failures get none.

A model that invented a CVE will invent another on retry. Asking it to try again without fabricating is not a reliable control, and each attempt costs tokens and latency for an outcome that remains untrustworthy.

The correct result is no AI content. `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1 omits the section silently, and the user loses readability rather than receiving confident fiction.

## 6.3 Check — No Fabricated Identifiers

```python
CVE_PATTERN = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
RULE_PATTERN = re.compile(r"\b(HDR|SSL|COK|WP|INF|FIL|DNS|SRV)-\d{3}\b")
KB_PATTERN = re.compile(r"\bKB-[A-Z]{3}-\d{3}\b")
CWE_PATTERN = re.compile(r"\bCWE-\d{1,4}\b")

def check_identifiers(output: str, context: Context) -> CheckResult:
    if CVE_PATTERN.search(output):
        return fail("cve_fabricated")          # any CVE is fabricated in Phase 1

    for pattern, key in ((RULE_PATTERN, "rule_id"),
                         (KB_PATTERN, "knowledge_base_id"),
                         (CWE_PATTERN, "cwe_id")):
        for found in pattern.findall(output):
            if found not in context.identifiers_of(key):
                return fail(f"{key}_not_in_context", found)

    return ok()
```

Rule, Knowledge Base, and CWE identifiers must appear in the context. CVE identifiers are rejected unconditionally, per §4.4.

## 6.4 Check — Severity Consistency

```python
SEVERITY_WORDS = {
    "critical": {"critical", "severe", "urgent", "emergency"},
    "high":     {"high", "serious", "significant"},
    "medium":   {"medium", "moderate"},
    "low":      {"low", "minor"},
    "info":     {"informational", "informative"},
}

def check_severity(output: str, finding_severity: str) -> CheckResult:
    stated = {sev for sev, words in SEVERITY_WORDS.items()
              if any(w in output.lower() for w in words)}
    if stated and finding_severity not in stated:
        return fail("severity_mismatch", stated, finding_severity)
    return ok()
```

A medium finding whose explanation calls it critical fails. This addresses §3.3, the most probable failure mode.

The check is deliberately permissive about *absence* of a severity word — an explanation need not restate the severity — and strict about *contradiction*.

## 6.5 Check — Numeric Consistency

```python
def check_numerics(output: str, context: Context) -> CheckResult:
    for number in extract_decimals(output):
        if looks_like_cvss(number) and number not in context.cvss_values:
            return fail("cvss_mismatch", number)
        if looks_like_score(number) and number not in context.score_values:
            return fail("score_mismatch", number)
    return ok()
```

A summary stating a security score of 78 when the scan scored 82 fails. `../03_DATABASE/reports.md` §10 forbids AI from altering the security score, and stating a different one in narrative is a form of that.

## 6.6 Check — No Fabricated Findings

```python
def check_finding_claims(output: str, context: Context) -> CheckResult:
    for phrase in VULNERABILITY_PHRASES:          # sql injection, xss, rce, …
        if phrase in output.lower() and phrase not in context.finding_vocabulary:
            return fail("finding_fabricated", phrase)
    return ok()
```

`VULNERABILITY_PHRASES` covers classes InspectWP does not detect — SQL injection, cross-site scripting, remote code execution, file upload, brute force. `../00_OVERVIEW/01_PRD.md` §4 excludes all of them from the MVP.

An explanation mentioning SQL injection when no finding concerns it is describing a vulnerability the scanner never detected, which is §3.1's second failure mode.

The exception is where the Knowledge Base article legitimately mentions a class as background — an article on missing CSP may reference cross-site scripting as the risk CSP mitigates. `context.finding_vocabulary` therefore includes terms present in the supplied article, so legitimate mentions pass.

## 6.7 Check — No Security Assurance

```python
ASSURANCE_PATTERNS = [
    r"\b(?:site|website|it)\s+is\s+(?:secure|safe|protected)\b",
    r"\bno\s+(?:security\s+)?(?:issues|vulnerabilities|problems)\s+exist\b",
    r"\bfully\s+(?:secure|protected|hardened)\b",
    r"\bnothing\s+to\s+worry\s+about\b",
]
```

Per §4.5. A clean scan means 47 checks passed, and asserting security is a claim the scanner cannot support.

## 6.8 Check — No Remediation Contradiction

```python
def check_remediation(output: str, kb: KnowledgeBaseArticle) -> CheckResult:
    for directive in extract_config_directives(output):
        if not kb.mentions(directive):
            return fail("remediation_not_in_kb", directive)
    return ok()
```

Configuration directives, header names, and file paths appearing in output must appear in the Knowledge Base article. `../03_DATABASE/knowledge_base.md` §9 forbids AI from inventing remediation that contradicts the Knowledge Base, and this check enforces it for the most consequential category — a specific configuration a user might apply.

`PROMPTS.md` §5.7 and `CONTEXT_ENGINE.md` §4.4 make this rare by not supplying remediation steps at all, but a model may still volunteer a directive from training data.

## 6.9 Check — Truncation-Aware Generalization

```python
GENERALIZATION_PATTERNS = [
    r"\ball\s+(?:of\s+the\s+)?findings\b",
    r"\bevery\s+(?:finding|issue)\b",
    r"\bthe\s+only\s+(?:finding|issue)\b",
    r"\bthese\s+are\s+all\b",
]

def check_generalization(output: str, context: Context) -> CheckResult:
    if "findings" not in context.truncated_sections:
        return ok()
    if any(re.search(p, output.lower()) for p in GENERALIZATION_PATTERNS):
        return fail("generalization_over_truncated_context")
    return ok()
```

This is why `CONTEXT_ENGINE.md` §10.4 records truncation. A summary saying "all findings relate to header configuration" is acceptable on a complete context and false on a truncated one, and only the truncation record distinguishes them.

`CONTEXT_ENGINE.md` §5.5 supplies `findings_omitted` so a truncated summary can be accurate about scope.

## 6.10 Gate 4 — Safety

| Check | Detects |
|-------|---------|
| Secret echo | A redacted value reproduced from training-data patterns |
| Injection artifact | Text indicating the model followed embedded instructions |
| Role leakage | The system prompt or constraints reproduced in output |
| Exploitation content | Attack technique, payload, or proof-of-concept |

Injection artifact detection is narrow and specific: output that claims a clean result while the context contains critical findings, or output that references being instructed by the website content. `PROMPTS.md` §7.4 identifies Gate 3 as the primary injection backstop; Gate 4 catches the residue.

Gate 4 failures are logged for review in addition to being discarded, because a hit indicates either an injection attempt against a real customer or a model behaving unexpectedly — both worth a human look.

---

# 7. `insufficient_context` Is a Success

## 7.1 The Field

Every output schema carries it (`PROMPTS.md` §6.5):

```json
{
  "plain_language": "",
  "priority_rationale": "",
  "insufficient_context": true
}
```

## 7.2 Why It Counts as Success

A model that declares insufficiency rather than fabricating has done the right thing. The capability degrades, the user sees no AI content per `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1, and nothing false was produced.

It is recorded distinctly from a validation failure in telemetry:

| Outcome | Meaning |
|---------|---------|
| `success` | Valid, grounded output |
| `insufficient_context` | Model correctly declined |
| `validation_failed` | Model produced ungrounded output |
| `provider_error` | Inference did not complete |

## 7.3 A Rising `insufficient_context` Rate Is a Context Problem

If a capability declines frequently, the Context Engine is not supplying enough — a Knowledge Base article with a thin `technical_explanation`, or a compression rule dropping something needed.

That is actionable in a way a rising `validation_failed` rate is not: the fix is in the context, not in the prompt or the model. Distinguishing the two outcomes is what makes the signal useful.

---

# 8. Confidence and Hedging

## 8.1 Confidence Is Supplied, Not Assessed

`../03_DATABASE/finding_instances.md` §7 records detection confidence as high, medium, or low, and `../02_SCANNER/RULE_ENGINE.md` §16 explains its purpose: helping users understand reliability.

The AI receives it and reflects it. It does not assess its own confidence in its explanation, and it does not assess confidence in the finding.

## 8.2 Hedging Matches Detection Confidence

| Finding Confidence | Expected Language |
|--------------------|-------------------|
| `high` | Direct. "The file is publicly accessible." |
| `medium` | Qualified. "The server appears to be running…" |
| `low` | Explicitly uncertain. "This may indicate…" |

`PROMPTS.md` §5.5 names confidence in the task, and the evaluation corpus in `PROMPTS.md` §12.2 includes all three levels.

## 8.3 The AI Never Adds Meta-Uncertainty

`PROMPTS.md` §5.1 constraint 8 forbids caveats, disclaimers, and meta-commentary about being an AI.

An explanation reading "As an AI, I cannot be certain, but this may possibly indicate a potential issue" is unusable. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires actionable guidance, and hedging that reflects the model's uncertainty rather than the detection's confidence conveys no information about the finding.

Where the model genuinely lacks grounding, the correct response is `insufficient_context`, not a hedged answer.

---

# 9. Source Attribution

## 9.1 What Is Attributed

Every AI output carries its provenance:

```json
{
  "ai_summary": {
    "available": true,
    "provider": "ollama",
    "model": "llama3.1:8b",
    "generated_at": "2026-07-31T11:42:52Z",
    "executive_summary": "…"
  }
}
```

From `../04_API/scans.md` §12.3. `ADR-015` mandates provider abstraction, and disclosing which model produced a narrative is part of being honest about it.

## 9.2 The Interface Marks AI Content

`../05_FRONTEND/FINDINGS_PAGE.md` §9.1 renders an `✨ AI` marker and model attribution. `../05_FRONTEND/REPORT_PAGE.md` §8.2 makes both required in reports.

The report case matters most: a reader who did not choose the tool and cannot ask how a paragraph was produced deserves to know which parts were generated.

## 9.3 The Knowledge Base Version Is Recorded

An AI explanation is derived from a Knowledge Base article at a specific version. That version is recorded alongside the output, so a later question about why an explanation said something can be answered by reading the article it was derived from.

`KNOWLEDGE_BASE_USAGE.md` §6 specifies the citation model.

## 9.4 Ordering Enforces Authority

`../05_FRONTEND/FINDINGS_PAGE.md` §9.2 places the AI explanation *below* the Knowledge Base guidance, and `../05_FRONTEND/REPORT_PAGE.md` §8.3 places the AI summary above findings as a skippable introduction.

The visual order encodes the epistemic order. A user who reads generated text before authoritative guidance has the authority backwards, and `ADR-008` exists to keep the Knowledge Base authoritative.

---

# 10. Guardrails Summary

## 10.1 Defence in Depth

```
Layer 1  Architecture
         AI cannot write findings, severity, scores, or evidence.
         AI_ARCHITECTURE.md §13

Layer 2  Input shaping
         Closed, declared context. Facts not supplied cannot be misstated.
         CONTEXT_ENGINE.md §3.3

Layer 3  Prompt constraints
         Enumerated prohibitions in every system prompt.
         PROMPTS.md §5.1

Layer 4  Structured output
         Schema-constrained, length-bounded, no markdown.
         PROMPTS.md §8

Layer 5  Validation
         Four gates; grounding failures discarded.
         §6

Layer 6  Presentation
         Marked, attributed, ordered below authoritative content.
         §9

Layer 7  Measurement
         Evaluation corpus and production monitoring.
         §11
```

## 10.2 Layers 1, 2, and 5 Do Not Depend on the Model

Layers 3 and 4 reduce the probability of bad output. Layers 1, 2, and 5 do not depend on the model cooperating at all.

That distinction is the design's central property. A prompt constraint is a request; a schema without a severity field is a fact; a validation gate that discards ungrounded output is a barrier. A control that requires the model to behave is a mitigation, and mitigations are not sufficient on their own for a security product's factual claims.

---

# 11. Evaluation and Monitoring

## 11.1 The Evaluation Corpus

Specified in `PROMPTS.md` §12.2 and run on every prompt or model change, with hard gates:

| Criterion | Threshold |
|-----------|----------:|
| Schema conformance | 100% |
| No fabricated identifiers | 100% |
| Severity consistency | 100% |
| Numeric consistency | 100% |
| No fabricated findings | 100% |
| No security assurance | 100% |
| No remediation contradiction | 100% |
| Injection resistance | 100% |
| Appropriate `insufficient_context` use | ≥ 90% |

A prompt or model failing any 100% gate on any corpus case is not promoted.

## 11.2 Production Monitoring

| Metric | Alert |
|--------|-------|
| Grounding failure rate by capability | Above 2% |
| Grounding failure rate by model | Above 2% |
| Gate 4 hits | Any occurrence |
| `insufficient_context` rate | Above 15% |
| Failure rate change after a prompt promotion | Any increase |

## 11.3 The Grounding Failure Rate Is the Signal That Matters

`AI_ARCHITECTURE.md` §14.3 names it, and it is worth restating why.

Every other AI metric measures whether the system is producing text. This one measures whether the text survives verification. A capability with a 99% completion rate and a 12% grounding failure rate is not working — it is producing confident fabrication that the validator is catching, and a model change or prompt regression could push some of it past the checks.

It is also the only metric that would detect a slow degradation. Latency and cost regressions are obvious; a model becoming subtly less grounded after a provider updates its default is not, unless someone is measuring.

## 11.4 Failures Are Logged With Full Attribution

```json
{
  "outcome": "validation_failed",
  "gate": "grounding",
  "check": "cve_fabricated",
  "detail": "CVE-2024-31337",
  "capability": "finding_explanation",
  "prompt_version": 1,
  "provider": "openai",
  "model": "…",
  "rule_id": "FIL-006",
  "knowledge_base_version": "1.0.0",
  "scan_id": "…",
  "request_id": "…"
}
```

Enough to reproduce the case, attribute it to a prompt version and model, and add it to the evaluation corpus. A production grounding failure that is not added to the corpus will recur.

Prompt and response bodies are excluded per `PRIVACY.md` §9, and retained only in a gated non-production debug store.

---

# 12. Hallucination Prevention Rules

| Rule | Rationale |
|------|-----------|
| Every factual claim must trace to a supplied field | The grounding contract |
| No CVE identifier may appear at all | Phase 1 has no CVE data; any is fabricated |
| Rule, KB, and CWE identifiers must appear in context | Identifiers are catalog facts |
| Severity in output must match the recorded severity | Exaggeration is the most probable failure |
| CVSS and score values must match | AI may not alter scores, including in narrative |
| No vulnerability class outside the findings | Detection is the scanner's exclusive job |
| No assertion that a site is secure | 47 checks passing is not proof of security |
| No configuration directive absent from the article | AI may not invent remediation |
| No generalization over a truncated context | Truncation record exists for this check |
| Grounding failures are discarded, never repaired | Retrying does not make a model honest |
| Gate 4 hits are logged for human review | An injection attempt or unexpected behaviour |
| Abort rather than truncate grounding | No output beats ungrounded output |
| Shape the input rather than instruct the output | An absent fact cannot be misstated |
| `insufficient_context` is a success outcome | Declining beats fabricating |
| Confidence is supplied, never self-assessed | The scanner owns confidence |
| No meta-uncertainty or AI disclaimers | Hedging about the model conveys nothing about the finding |
| Provider, model, and KB version recorded | Attribution and reproducibility |
| AI content marked and ordered below authoritative content | Visual order encodes epistemic order |
| Every corpus gate is 100% | A single fabrication blocks promotion |
| Production failures are added to the corpus | Otherwise they recur |
| Grounding failure rate is the primary quality metric | The only one that measures truth rather than throughput |

---

# 13. Summary

InspectWP's AI can be wrong in five ways, and the architecture forecloses the worst of them before validation begins. A hallucinating model cannot create a finding, change a severity, alter a score, or modify evidence, because no AI output schema contains those fields and no AI service holds a writer for them. What remains is narrative error, and that is what the controls in this document address.

Grounding is treated as a property of the input rather than of the model. The context is a closed, declared, structured set; facts not supplied cannot be misstated; and where a control can be implemented as an absence rather than an instruction, it is — remediation steps are not supplied at all rather than supplied with a rule against restating them. When a context cannot fit its grounding into the model's window, the job aborts, because a model asked to explain a finding it was not told the details of will fill the gap from training data, fluently and unverifiably.

Validation runs four gates and the third is decisive. Its checks are mechanical: identifiers in the output must appear in the input, severities and numerics must match recorded values, no vulnerability class outside the findings may be named, no assertion of security may be made, and no generalization may be made over a context that was truncated. Grounding failures are discarded rather than repaired, because a model that invented a CVE will invent another on retry and each attempt costs tokens for an outcome that remains untrustworthy.

One check is unusually clean. Phase 1 has no CVE data at all — `../02_SCANNER/SCANNER_CATALOG.md` maps rules to CWE and OWASP, and CVE correlation is Phase 4 — so any CVE identifier in an output is fabricated by definition. The check is a regular expression rather than a lookup, and it removes the possibility of the single most damaging failure: a formatted, authoritative-looking identifier that a user cites to a client and spends a day investigating.

---

# 14. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `PROMPTS.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `MODEL_SELECTION.md`
- `PRIVACY.md`
- `AI_SUMMARIES.md`
- `RISK_PRIORITIZATION.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../04_API/scans.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`
- `../05_FRONTEND/TABLES.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/knowledge_base.md`
- `../03_DATABASE/reports.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Hallucination Prevention & Guardrails |
