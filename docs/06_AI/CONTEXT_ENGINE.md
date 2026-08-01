# InspectWP - Context Engine

**Project:** InspectWP  
**Document:** Context Engine  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how InspectWP assembles the data given to a language model.

`../01_ARCHITECTURE/SYSTEM_DESIGN.md` §8 names the component: verified finding, Knowledge Base, **AI Context Builder**, AI provider, explanation. The Context Engine is that builder, and its job is narrower than it sounds. It does not decide what the AI should say; it decides what the AI is allowed to know.

That framing matters because grounding is a property of the input. `HALLUCINATION_PREVENTION.md` §5 requires every factual claim in an output to trace to a supplied field, which is only achievable if the input is a closed, declared, structured set. A context assembled ad hoc — a paragraph of prose here, an extra field there — makes grounding unverifiable, because there is no canonical answer to what the model was told.

---

# 2. Scope

## In Scope

- The context builder architecture and source declarations
- Finding context
- Knowledge Base context
- Website context
- Scan context
- Report context
- Serialization
- Sanitization
- Compression and truncation
- Context limits

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Knowledge Base retrieval and versioning | `KNOWLEDGE_BASE_USAGE.md` |
| Redaction of secrets and identifiers | `PRIVACY.md` |
| Token counting and budget enforcement | `TOKEN_MANAGEMENT.md` |
| Prompt templates | `PROMPTS.md` |
| Grounding validation | `HALLUCINATION_PREVENTION.md` |
| Caching | `CACHING.md` |

---

# 3. Architecture

## 3.1 Position

```
AI Service
    │  capability + resource id
    ▼
┌────────────────────────────────────────────┐
│           Context Engine                   │
│                                            │
│  Builder selection by capability            │
│  Source-declared reads                      │
│  Assembly into a typed structure            │
│  Sanitization                               │
│  Compression to fit                         │
└────────────────────────────────────────────┘
    │  Context
    ▼
Redactor  ──►  RedactedContext
    │
    ▼
Prompt Renderer
```

The engine produces a `Context`. Only the Redactor can turn it into a `RedactedContext`, and only a `RedactedContext` can be rendered into a prompt — the type chain from `AI_ARCHITECTURE.md` §13.2.

## 3.2 Builders

```
backend/app/ai/context/
├── base.py                  ContextBuilder protocol, SOURCES enforcement
├── finding.py               FindingContextBuilder
├── scan.py                  ScanContextBuilder
├── report.py                ReportContextBuilder
├── grouping.py              GroupingContextBuilder
├── sanitize.py
└── compress.py
```

| Builder | Capability | Primary Resource |
|---------|-----------|------------------|
| `FindingContextBuilder` | `finding_explanation` | One Finding Instance |
| `ScanContextBuilder` | `scan_summary` | One Scan Session |
| `ReportContextBuilder` | `report_narrative` | One Scan Session, by report type |
| `GroupingContextBuilder` | `finding_grouping` | A set of findings |

## 3.3 Source Declaration

```python
class FindingContextBuilder(ContextBuilder):
    SOURCES = frozenset({
        "finding_instances",
        "security_checks",
        "knowledge_base",
        "websites",
    })
```

Every builder declares the tables it may read. A static check verifies that its repository calls stay within the set, and a builder reaching outside it fails the build.

This is how the boundary in `README.md` §7.2 becomes enforceable rather than aspirational. The AI layer cannot reach the scanner, and it cannot assemble context from resources nobody authorized — including `users`, `auth_sessions`, and anything holding credentials.

## 3.4 Context Is a Typed Structure, Not a String

```python
@dataclass(frozen=True)
class Context:
    capability: str
    sections: dict[str, Mapping[str, Any]]
    fingerprint: str          # for cache keying
    token_estimate: int
    truncated_sections: frozenset[str]
```

Serialization to JSON happens in the renderer, per `PROMPTS.md` §9.1. Keeping the context structured until then means the compressor, the redactor, and the grounding validator all operate on fields rather than on text.

`truncated_sections` is carried forward so `HALLUCINATION_PREVENTION.md` §6 can account for what the model was not shown when it validates the output.

---

# 4. Finding Context

## 4.1 Contents

```json
{
  "finding": {
    "rule_id": "FIL-006",
    "rule_version": "1.0.0",
    "title": "Environment File Exposure",
    "category": "files_and_directories",
    "severity": "critical",
    "confidence": "high",
    "cvss_score": 9.1,
    "cwe_id": "CWE-538",
    "owasp_category": "A05:2021 Security Misconfiguration",
    "evidence_type": "http_response",
    "detected_value": "https://[REDACTED_DOMAIN]/.env returned HTTP 200",
    "evidence_summary": "Environment file publicly accessible, 412 bytes returned",
    "occurrence_count": 1,
    "is_first_occurrence": true
  },
  "knowledge_base": {
    "knowledge_base_id": "KB-FIL-006",
    "version": "1.0.0",
    "summary": "…",
    "technical_explanation": "…",
    "business_impact": "…",
    "technical_impact": "…",
    "common_causes": ["…"],
    "remediation_summary": "…"
  },
  "website": {
    "platform": "wordpress",
    "server_software": "nginx",
    "hosting_provider": "Kinsta",
    "cdn": "Cloudflare",
    "waf_detected": true
  }
}
```

## 4.2 Field Selection Rationale

| Included | Why |
|----------|-----|
| `rule_id`, `rule_version` | Identifies the check; the model must not invent one |
| `title` | Names the issue |
| `severity`, `cvss_score` | The model explains priority; it must not derive severity |
| `confidence` | Affects how the explanation is hedged |
| `evidence_type`, `detected_value`, `evidence_summary` | What was observed |
| `occurrence_count` | Distinguishes new from recurring |
| Knowledge Base narrative fields | The authoritative explanation to restate |
| `remediation_summary` | So the model knows the fix without restating steps |
| Website infrastructure | Lets the explanation be environment-aware |

## 4.3 What Is Excluded, and Why

| Excluded | Reason |
|----------|--------|
| Full evidence object | Large, rule-specific, and largely redundant with `evidence_summary` |
| `remediation_steps` | `PROMPTS.md` §5.7 forbids restating them; supplying them invites it |
| `hosting_guides` | Environment-specific configuration; the interface renders them directly |
| `references` | Citations are rendered from the Knowledge Base, not generated |
| `finding_id`, `scan_session_id`, `website_id` | UUIDs carry no explanatory value |
| Website name, domain, URL | Customer-identifying; see `PRIVACY.md` §5 |
| Finding status, notes | Remediation workflow, not detection |
| Verification history | Not relevant to explaining what was found |

## 4.4 Excluding `remediation_steps` Is Deliberate

`PROMPTS.md` §5.7 instructs the model not to restate remediation steps because the interface renders them directly.

Supplying the steps and then instructing the model to ignore them is a weaker design than not supplying them. A model given a numbered procedure will tend to summarize it, and the instruction becomes a rule the output has to be checked against rather than a situation that cannot arise.

`remediation_summary` — one sentence — is supplied instead, so the explanation can allude to the fix without reproducing it.

## 4.5 Excluding the Full Evidence Object

Evidence has nine shapes (`../04_API/findings.md` §6.4), some of them large: a `redirect_chain` with eight hops, a `tls_configuration` with a full certificate, an `http_response` with a 512-character excerpt.

`evidence_summary` is a one-line human-readable statement the scanner already produces, and it is what the explanation needs. Supplying the full object would consume most of a small model's context window for detail the explanation does not use.

Where a capability genuinely needs evidence detail — none does in Phase 1 — the builder would request it explicitly and `TOKEN_MANAGEMENT.md` §6 would rank it above website metadata.

## 4.6 Website Infrastructure Earns Its Place

Including `server_software`, `hosting_provider`, and `cdn` lets an explanation be environment-aware: "your Nginx configuration is serving this file" reads better than a generic statement, and `waf_detected` lets the model note that a WAF rule is a stopgap rather than a fix.

These are detection outputs from the Scan Artifact (`../04_API/scans.md` §10.3) and are not customer-identifying — many customers use Kinsta. The domain is what identifies a customer, and it is redacted.

---

# 5. Scan Context

## 5.1 Contents

```json
{
  "scan": {
    "scan_type": "full_scan",
    "security_score": 82,
    "grade": "B",
    "risk_level": "medium",
    "finding_count": 14,
    "severity_counts": { "critical": 1, "high": 3, "medium": 6, "low": 4, "info": 0 },
    "rules_executed": 47,
    "rules_passed": 33,
    "scanner_version": "1.0.0",
    "rule_set_version": "2026.07.1"
  },
  "category_scores": [
    { "category": "http_security_headers", "score": 62, "weight": 0.25, "findings": 5 },
    { "category": "ssl_tls", "score": 100, "weight": 0.25, "findings": 0 },
    { "category": "cookies", "score": 70, "weight": 0.15, "findings": 3 },
    { "category": "wordpress", "score": 78, "weight": 0.20, "findings": 3 },
    { "category": "information_disclosure", "score": 85, "weight": 0.10, "findings": 2 },
    { "category": "files_and_directories", "score": 40, "weight": 0.05, "findings": 1 }
  ],
  "findings": [
    {
      "rule_id": "FIL-006",
      "title": "Environment File Exposure",
      "severity": "critical",
      "confidence": "high",
      "cvss_score": 9.1,
      "category": "files_and_directories",
      "business_impact_summary": "Disclosed database credentials can allow an attacker to read, modify, or destroy application data."
    }
  ],
  "website": {
    "platform": "wordpress",
    "server_software": "nginx",
    "hosting_provider": "Kinsta",
    "https_enabled": true,
    "tls_version": "TLS 1.3"
  },
  "previous_scan": {
    "security_score": 79,
    "grade": "C",
    "finding_count": 15,
    "days_ago": 1
  }
}
```

## 5.2 Findings Are Compressed to Six Fields

A full Finding representation is roughly thirty fields (`../04_API/findings.md` §3.1). A scan summary given fourteen of those would spend its context on identifiers and timestamps.

Six fields per finding — rule, title, severity, confidence, CVSS, category — plus a one-sentence business impact from the Knowledge Base, is what a summary needs.

## 5.3 Category Scores Explain the Score

`../04_API/scans.md` §12.5 exposes weighted category contributions so the overall score is explainable rather than opaque, and `../00_OVERVIEW/00_PROJECT_VISION.md` §8 makes transparency a product principle.

Supplying weights lets the summary say *why* the score is 82: strong SSL at a 25% weight, weak headers at the same weight. Without them the model can only restate the number.

## 5.4 Previous Scan Enables Trend Without History

Four fields from the prior completed scan let the summary note direction without being given a full history.

`../04_API/scans.md` §11 computes comparison server-side, and `RISK_PRIORITIZATION.md` §8 keeps trend calculation deterministic. The model narrates a delta it is given; it does not compute one.

## 5.5 Finding Count Caps

| Findings | Included |
|---------:|----------|
| ≤ 25 | All |
| 26–60 | Top 25 by severity then CVSS, plus counts for the remainder |
| > 60 | Top 25, plus counts, plus a note that findings were omitted |

```json
{
  "findings": [ "… 25 entries …" ],
  "findings_omitted": {
    "count": 43,
    "severity_counts": { "medium": 18, "low": 20, "info": 5 }
  }
}
```

`findings_omitted` exists so the summary does not claim to describe every finding. `HALLUCINATION_PREVENTION.md` §6 validates that a summary describing "all findings" is not attached to a truncated context, and this field is what makes that check possible.

---

# 6. Report Context

## 6.1 Contents Vary by Report Type

`../04_API/reports.md` §6 defines three report types with different audiences. The context differs accordingly.

| Section | Technical | Executive | Verification |
|---------|:---------:|:---------:|:------------:|
| Scan metadata | ✔ | ✔ | ✔ |
| Score and grade | ✔ | ✔ | ✔ |
| Category scores | ✔ | ✔ | ✖ |
| Findings, compressed | ✔ | Top 5 only | ✖ |
| Business impact per finding | ✖ | ✔ | ✖ |
| Website infrastructure | ✔ | ✖ | ✖ |
| Comparison groups | ✖ | ✖ | ✔ |
| Previous scan | ✔ | ✔ | ✔ |
| Trend across scans | ✖ | ✔ | ✔ |

## 6.2 The Executive Context Excludes Technical Detail

`../04_API/reports.md` §6.2 makes the Executive report deliberately exclude evidence and per-finding remediation, because an executive report that runs to forty pages of HTTP headers is not an executive report.

The context enforces that at the input rather than relying on the prompt. A model given evidence excerpts and asked to write for a business audience will sometimes include them; a model not given them cannot.

This is the same reasoning as §4.4: shaping the input is a stronger control than instructing against the output.

## 6.3 The Verification Context Is the Comparison

```json
{
  "comparison": {
    "score_change": 3,
    "direction": "improving",
    "resolved": [ { "rule_id": "COK-001", "title": "Missing Secure Flag", "severity": "high" } ],
    "introduced": [ { "rule_id": "HDR-008", "title": "Insecure CORS Configuration", "severity": "high" } ],
    "reappeared": [],
    "persisting": [ { "rule_id": "FIL-006", "title": "Environment File Exposure", "severity": "critical", "occurrences": 4 } ],
    "rule_set_changed": false
  }
}
```

Taken directly from `GET /scans/{id}/comparison` (`../04_API/scans.md` §11.3). The model narrates the four groups; it does not classify findings into them.

`reappeared` is kept as a distinct group because `../04_API/scans.md` §11.4 treats a regression differently from a new discovery, and a narrative that merged them would lose the distinction the classification exists to preserve.

`rule_set_changed` is included so the narrative can note that a comparison spans rule set versions, per `../04_API/scans.md` §11.5 — silently reporting a removed rule as a fix would tell the user they solved a problem they never touched.

---

# 7. Grouping Context

## 7.1 Purpose

`../03_DATABASE/knowledge_base.md` §9 lists grouped recommendations among the AI's permitted outputs, and `../05_FRONTEND/DASHBOARD.md` §11 shows the value: findings recur across a portfolio, and one remediation frequently fixes several.

## 7.2 Contents

```json
{
  "findings": [
    { "rule_id": "HDR-001", "title": "Missing HSTS Header", "category": "http_security_headers", "severity": "high", "remediation_summary": "Send a Strict-Transport-Security header." },
    { "rule_id": "HDR-002", "title": "Missing CSP Header", "category": "http_security_headers", "severity": "high", "remediation_summary": "Add a Content-Security-Policy header." },
    { "rule_id": "COK-001", "title": "Missing Secure Flag", "category": "cookies", "severity": "high", "remediation_summary": "Set the Secure attribute on cookies." }
  ],
  "related_checks": {
    "HDR-001": ["HDR-002", "HDR-003", "SSL-001"],
    "HDR-002": ["HDR-001", "HDR-007"]
  }
}
```

## 7.3 `related_checks` Comes From the Knowledge Base

`../03_DATABASE/knowledge_base.md` §4 stores related checks per article, and `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §16 explains their purpose: helping users improve overall security by seeing what else is connected.

Supplying them means grouping is informed by curated relationships rather than by the model's guess about what looks similar. The model proposes groupings and names them; the relationships are given.

## 7.4 Grouping Runs Only Above Eight Findings

`AI_ARCHITECTURE.md` §5.4 triggers grouping when a scan produces more than eight findings. Below that, a flat severity-ordered list is easier to read than an artificial hierarchy, and the token spend is unjustified.

---

# 8. Serialization

## 8.1 Rules

| Rule | Rationale |
|------|-----------|
| JSON, not prose | Unambiguous provenance per field |
| Stable key order | Cache fingerprint stability |
| `null` fields omitted | Saves tokens; absence is not meaningful to the model |
| No nesting beyond three levels | Deep structures are harder for models to reference |
| Numbers as numbers | A quoted `"9.1"` invites string handling |
| Enums as their wire values | Matches `../04_API/API_GUIDELINES.md` §8.3 |
| Arrays capped per §5.5 and §6 | Bounded context |

## 8.2 Omitting Nulls

```json
// verbose
{ "cvss_score": null, "cwe_id": null, "hosting_provider": null }

// serialized
{ }
```

A model told `"hosting_provider": null` may remark on the absence. A model not told about hosting simply does not mention it, which is the desired behaviour — and `../04_API/websites.md` §11.4 returns `null` when detection was inconclusive, so absence here means "not detected" rather than "not applicable".

## 8.3 Stable Key Order

Keys are emitted in a fixed order per section, because the serialized context contributes to the cache fingerprint in `CACHING.md` §4. A dictionary iteration order change would invalidate every cached response without any semantic change.

---

# 9. Sanitization

## 9.1 What Is Sanitized

Sanitization applies to values that originate from a scanned website — the fields identified as attacker-controllable in `PROMPTS.md` §7.1.

| Field | Treatment |
|-------|-----------|
| `detected_value` | Escaped, capped at 200 characters |
| `evidence_summary` | Escaped, capped at 300 characters |
| Header values | Escaped, capped at 200 characters |
| HTML extracts | Escaped, capped at 300 characters |
| Server banners | Escaped, capped at 100 characters |

## 9.2 Escaping

```
Removed          control characters, zero-width characters,
                 bidirectional overrides

Neutralized      `<context>` and `</context>` sequences
                 fenced-block delimiters

Normalized       Unicode NFKC
                 whitespace runs collapsed
```

Neutralizing the context delimiters is the important one. A value containing a literal `</context>` could close the data block early, placing subsequent content in the instruction region — which would defeat `PROMPTS.md` §7.3's layer 1 entirely.

## 9.3 Sanitization Does Not Attempt Injection Detection

`PROMPTS.md` §7.5 states the position: no pattern matching for injection attempts.

A blocklist would produce false positives on legitimate content — a Knowledge Base article discussing content injection, an evidence excerpt from a page that genuinely mentions prompt security — and would provide false confidence against the phrasings it did not anticipate.

Structural neutralization plus output validation is the honest defence.

## 9.4 Length Caps Serve Two Purposes

Bounded tokens, and bounded injection payloads. A 200-character cap on `detected_value` limits how much instruction-shaped text can be smuggled through it, independent of any pattern matching.

---

# 10. Compression

## 10.1 Priority Order

When a context exceeds the model's window, sections are reduced in reverse priority order.

```
Priority 1  Knowledge Base narrative        never reduced
Priority 2  Finding core fields             never reduced
Priority 3  Category scores                 reduced last
Priority 4  Findings list                   capped per §5.5
Priority 5  Previous scan                   dropped
Priority 6  Website infrastructure          dropped first
```

`TOKEN_MANAGEMENT.md` §6 owns the budgeting algorithm; this is the ranking it applies.

## 10.2 Priorities 1 and 2 Are Never Reduced

If the Knowledge Base narrative or the finding's core fields cannot fit, the job aborts.

`AI_ARCHITECTURE.md` §4.3 states the rule and the reason: these are the grounding. A prompt with the grounding truncated away asks the model to explain a finding it has not been told the details of, which is precisely how ungrounded output is produced. Failing is better.

## 10.3 Reduction Techniques

| Technique | Applied To |
|-----------|-----------|
| Cap array length | Findings lists |
| Drop optional sections | Website infrastructure, previous scan |
| Truncate long text at a sentence boundary | Knowledge Base `technical_explanation` |
| Summarize counts instead of items | Omitted findings |

Truncation of Knowledge Base prose is a last resort before aborting, always at a sentence boundary, and always recorded in `truncated_sections` so the validator knows.

## 10.4 Truncation Is Always Declared

```python
Context(
    sections={...},
    truncated_sections=frozenset({"findings", "knowledge_base.technical_explanation"}),
)
```

`HALLUCINATION_PREVENTION.md` §6 uses this to relax or tighten specific checks. A summary that says "the primary issues are…" is acceptable on a truncated findings list; one that says "all findings relate to…" is not.

Without the record, the validator could not distinguish a model overreaching from a model correctly describing everything it was given.

---

# 11. Context Limits

## 11.1 Budgets per Capability

| Capability | Target Input | Hard Ceiling |
|------------|-------------:|-------------:|
| Finding explanation | 1,200 tokens | 3,000 |
| Scan summary | 3,500 tokens | 8,000 |
| Report narrative — technical | 4,000 tokens | 10,000 |
| Report narrative — executive | 2,500 tokens | 6,000 |
| Report narrative — verification | 2,000 tokens | 5,000 |
| Finding grouping | 1,500 tokens | 4,000 |

Targets rather than maxima. `MODEL_SELECTION.md` §5 routes small-context capabilities to cheaper models, and staying near target keeps that routing viable.

## 11.2 Finding Explanation Is Deliberately Small

1,200 tokens is enough for one finding, its Knowledge Base narrative, and minimal website context.

Keeping it small has a disproportionate effect on cost. `COST_OPTIMIZATION.md` §6 notes that finding explanations are the highest-volume capability by call count, and `MODEL_SELECTION.md` §5 routes them to the smallest capable model. A context that grew to 5,000 tokens would force a larger model and multiply the cost of the most frequent operation in the system.

## 11.3 Ceilings Are Enforced Before the Provider Call

Exceeding a ceiling aborts the job rather than reaching a provider and receiving `context_too_long`.

`PROVIDERS.md` §3.4 marks `context_too_long` non-retryable and notes it indicates upstream budgeting failure. Catching it locally means the failure costs nothing, where a provider round trip costs a paid request that was always going to fail.

---

# 12. Fingerprinting

## 12.1 What the Fingerprint Covers

```python
fingerprint = sha256(
    capability,
    prompt_version,
    canonical_json(sections),
).hexdigest()[:32]
```

## 12.2 Why the Full Context Is Fingerprinted

`CACHING.md` §4 keys AI responses on the fingerprint. A cheaper key — rule identifier plus Knowledge Base version — would be wrong, because two findings sharing a rule can have different `detected_value`, different `occurrence_count`, and different website infrastructure, and those differences legitimately change the explanation.

The fingerprint is computed from the assembled sections after sanitization and compression, so two contexts that were reduced differently produce different keys.

## 12.3 The Cheap Pre-Check Is Separate

`AI_ARCHITECTURE.md` §4.2 checks the cache before building context, using a cheap key derived from the finding row alone.

The two coexist: the cheap key catches the common case without three database reads, and the full fingerprint is used for the write and for exactness. A cheap-key hit that would have produced a different full fingerprint is possible in principle and bounded in practice, because the cheap key includes the fields that drive explanation variance.

`CACHING.md` §5 specifies the two-tier arrangement.

---

# 13. Context Engine Rules

| Rule | Rationale |
|------|-----------|
| Builders declare their sources | Makes the scanner and credential boundaries checkable |
| Context is typed until rendering | Compressor, redactor, and validator operate on fields |
| Only declared fields are included | Grounding requires a closed input set |
| `remediation_steps` excluded | Shaping the input beats instructing the output |
| Full evidence object excluded | Large, rule-specific, redundant with the summary |
| Domains and names excluded | Customer-identifying; `PRIVACY.md` §5 |
| Website infrastructure included | Enables environment-aware explanation; not identifying |
| Executive context excludes technical detail | Enforces the report contract at the input |
| Findings capped with an omission record | The summary must not claim completeness falsely |
| Category scores with weights included | Makes the score explainable |
| Comparison groups supplied, not derived | Classification is deterministic |
| `null` fields omitted | Saves tokens; prevents remarks on absence |
| Stable key order | Fingerprint stability |
| Context delimiters neutralized in values | Prevents early block closure |
| No injection pattern matching | False positives and false confidence |
| Length caps on scanned-site values | Bounded tokens and bounded payloads |
| Grounding sections never reduced | Truncated grounding produces ungrounded output |
| Truncation always recorded | The validator must know what was withheld |
| Ceilings enforced before the provider call | A failed paid request is pure waste |
| Full context fingerprinted for caching | Cheaper keys would collide across real differences |

---

# 14. Summary

The Context Engine decides what the model is allowed to know, and that framing is the point. Grounding is a property of the input: `HALLUCINATION_PREVENTION.md` §5 requires every claim in an output to trace to a supplied field, which is only verifiable if the input is a closed, declared, structured set rather than an ad hoc assembly of prose.

Two exclusions illustrate the engine's approach. Remediation steps are not supplied, even though `PROMPTS.md` §5.7 also instructs the model not to restate them — because a model given a numbered procedure will tend to summarize it, and not supplying it turns a rule the output must be checked against into a situation that cannot arise. The Executive report context excludes evidence for the same reason: `../04_API/reports.md` §6.2 makes that exclusion part of the report's contract, and enforcing it at the input is stronger than instructing against it in the prompt.

Compression follows a fixed priority order, and its first rule is that the grounding is never reduced. If the Knowledge Base narrative and the finding's core fields cannot fit the model's window, the job aborts — because a prompt whose grounding was truncated away asks the model to explain a finding it was not told the details of, which is exactly how confident fabrication is produced. When lower-priority sections are reduced, the truncation is recorded so the validator can distinguish a model overreaching from a model correctly describing everything it was given.

Sanitization neutralizes the context delimiters rather than pattern-matching for injection attempts. A value containing a literal `</context>` could close the data block early and place scanned-website content into the instruction region, defeating the structural separation entirely — while a blocklist would flag legitimate content and give false confidence against the phrasings nobody anticipated.

---

# 15. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `PROMPTS.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `TOKEN_MANAGEMENT.md`
- `HALLUCINATION_PREVENTION.md`
- `PRIVACY.md`
- `CACHING.md`
- `COST_OPTIMIZATION.md`
- `MODEL_SELECTION.md`
- `RISK_PRIORITIZATION.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/findings.md`
- `../04_API/scans.md`
- `../04_API/reports.md`
- `../04_API/websites.md`
- `../03_DATABASE/knowledge_base.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Context Engine |
