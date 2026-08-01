# InspectWP - AI Architecture

**Project:** InspectWP  
**Document:** AI Architecture  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the internal architecture of the InspectWP AI layer: its components, the pipeline a generation request travels, how failure is handled, and the boundaries that are enforced in code rather than trusted to convention.

`../01_ARCHITECTURE/ARCHITECTURE.md` §4 establishes that the AI Layer explains findings, generates remediation narrative, and provides recommendations — and that AI never performs detection. `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §8 draws the workflow: verified finding, Knowledge Base, AI context builder, AI provider, human-friendly explanation, store response.

This document expands that six-box diagram into an implementable system, and specifies where each boundary is checked.

---

# 2. Scope

## In Scope

- The AI pipeline end to end
- AI services, one per capability
- Provider abstraction placement
- Prompt and context flow
- Response validation
- Error handling and retry
- Streaming
- Background job orchestration
- The enforced AI boundaries

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Provider implementations | `PROVIDERS.md` |
| Prompt content and templates | `PROMPTS.md` |
| Context assembly detail | `CONTEXT_ENGINE.md` |
| Grounding rules | `HALLUCINATION_PREVENTION.md` |
| Cache layers | `CACHING.md` |
| Token budgets | `TOKEN_MANAGEMENT.md` |
| Model routing | `MODEL_SELECTION.md` |
| Output shapes per capability | `AI_SUMMARIES.md`, `REPORT_GENERATION.md` |

---

# 3. Component Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                          Service Layer                               │
│              ScanService · ReportService · FindingService             │
└──────────────────────────────────────────────────────────────────────┘
                                  │
                                  │  enqueue AI job
                                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                        Celery AI Queue                               │
│                     priority 2 · ADR-016                             │
└──────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                          AI Services                                 │
│                                                                      │
│  FindingExplanationService   ScanSummaryService                      │
│  ReportNarrativeService      PrioritizationService                   │
│  FindingGroupingService                                              │
└──────────────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│  Cache          │  │ Context Engine  │  │ Prompt Registry │
│  Redis          │  │                 │  │  versioned      │
│  CACHING.md     │  │ CONTEXT_ENGINE  │  │  PROMPTS.md     │
└─────────────────┘  └─────────────────┘  └─────────────────┘
                              │                    │
                              └────────┬───────────┘
                                       ▼
                          ┌─────────────────────────┐
                          │      Redactor           │
                          │      PRIVACY.md         │
                          └─────────────────────────┘
                                       │
                                       ▼
                          ┌─────────────────────────┐
                          │     Token Budgeter      │
                          │   TOKEN_MANAGEMENT.md   │
                          └─────────────────────────┘
                                       │
                                       ▼
                          ┌─────────────────────────┐
                          │      Model Router       │
                          │   MODEL_SELECTION.md    │
                          └─────────────────────────┘
                                       │
                                       ▼
                          ┌─────────────────────────┐
                          │    Provider Layer       │
                          │      PROVIDERS.md       │
                          │                         │
                          │  Ollama · OpenAI ·      │
                          │  Anthropic · Azure ·    │
                          │  Gemini                 │
                          └─────────────────────────┘
                                       │
                                       ▼
                          ┌─────────────────────────┐
                          │       Validator         │
                          │  schema + grounding      │
                          │ HALLUCINATION_PREVENTION │
                          └─────────────────────────┘
                                       │
                                       ▼
                          ┌─────────────────────────┐
                          │     Repository          │
                          │  write AI fields only    │
                          └─────────────────────────┘
```

## 3.1 Component Responsibilities

| Component | Owns | Must Not |
|-----------|------|----------|
| AI Services | Orchestration per capability | Contain prompt text or provider logic |
| Cache | Response reuse keyed on immutable inputs | Cache unvalidated responses |
| Context Engine | Assembling grounded input | Fetch anything not in its declared source list |
| Prompt Registry | Versioned templates | Contain runtime data |
| Redactor | Stripping secrets and identifiers | Be optional or skippable |
| Token Budgeter | Fitting context to a window | Silently drop grounding data |
| Model Router | Choosing provider and model | Be bypassed by a service |
| Provider Layer | Transport to a model | Leak provider types upward |
| Validator | Schema and grounding checks | Be bypassed on any path |
| Repository | Persisting AI output | Write findings, evidence, severity, or scores |

## 3.2 The Redactor and Validator Are Not Optional Stages

Every other component in this pipeline could, in principle, be skipped for a particular call without breaking correctness. These two cannot.

The Redactor is the last point at which data can be prevented from leaving the platform. `PRIVACY.md` §5 lists what it strips, and a code path that reaches a provider without passing through it is a data-disclosure defect regardless of what it was trying to do.

The Validator is the last point at which a model's output can be prevented from reaching a user. `HALLUCINATION_PREVENTION.md` §6 specifies what it checks, and an unvalidated response displayed to a customer is exactly the failure mode the whole AI boundary exists to prevent.

Both are enforced structurally: the provider interface accepts only a `RedactedPrompt` type, and the persistence interface accepts only a `ValidatedResponse` type. A service cannot construct either without passing through the corresponding stage.

---

# 4. The Pipeline

## 4.1 End to End

```
Scan completes
      │
      ▼
ScanService enqueues AI jobs
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. Cache lookup                                             │
│    key = capability + prompt_version + input_fingerprint    │
│                                                             │
│    hit  ──────────────────────────────────► return cached   │
│    miss                                                     │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. Build context                                            │
│    findings · evidence shape · KB article at pinned version │
│    scan metadata · website metadata                          │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. Redact                                                   │
│    secrets · credentials · tokens · PII · internal hosts    │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 4. Render prompt                                            │
│    system prompt + user prompt from versioned template       │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. Budget tokens                                            │
│    count · compress · truncate lowest-priority context      │
│    abort if grounding data would be lost                     │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 6. Route                                                    │
│    capability + tenant plan + provider health → model        │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 7. Invoke provider                                          │
│    timeout · retry · failover                                │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 8. Validate                                                 │
│    parse → schema → grounding → safety                       │
│                                                             │
│    fail  ──► retry once with a repair instruction            │
│    fail  ──► discard · record unavailable · exit             │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 9. Persist + cache                                          │
│    AI fields only · with provider, model, prompt version     │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
Invalidate the API cache for the affected resource
```

## 4.2 Cache First, Always

The cache lookup precedes context assembly, not just provider invocation.

Building context for a finding requires reading the finding, its evidence, and its Knowledge Base article — three database reads and a possible cache miss on the article. If the answer is already cached, none of that work is needed.

`CACHING.md` §4 explains why the cache key can be computed without the full context: the fingerprint is derived from the rule identifier, the rule version, the Knowledge Base version, the evidence type, and the prompt version, all of which are available from the finding row alone.

## 4.3 Token Budgeting Aborts Rather Than Degrading Grounding

Step 5 can fail, and failing is correct.

`TOKEN_MANAGEMENT.md` §6 establishes a priority order for context, and the Knowledge Base article and the finding's evidence are the highest priority because they are the grounding. If a context cannot be fitted into the model's window without dropping them, the job aborts and the capability is marked unavailable.

The alternative — sending a prompt with the grounding truncated away — would ask the model to explain a finding it has not been told the details of, which is precisely how ungrounded output is produced.

---

# 5. Background Job Orchestration

## 5.1 AI Jobs Are Always Asynchronous

`ADR-016` uses Celery and Redis for long-running work, and `../04_API/API_GUIDELINES.md` §19 forbids any endpoint from performing a synchronous AI call.

```
Scan reaches completed
        │
        ▼
ScanService within the completion transaction:
   · persists findings, score, artifact
   · commits
        │
        ▼
After commit, enqueues:
   · ai.explain_findings(scan_id)
   · ai.summarize_scan(scan_id)
        │
        ▼
Scan is complete and readable        ← does not wait
        │
        ▼
AI jobs run at queue priority 2
        │
        ▼
AI fields populated when they complete
```

## 5.2 Enqueue Happens After Commit, Not Inside It

Enqueueing inside the transaction would let a worker pick up the job before the transaction commits, and the worker would find no scan.

The scan completion transaction commits first; the AI jobs are dispatched afterwards. This means a crash between commit and dispatch loses the AI job — which is acceptable, because the scan is complete and the AI output is regenerable on demand. The reverse ordering would risk a worker reading uncommitted state, which is not acceptable.

## 5.3 Priority Is Deliberately Lowest

`../04_API/RATE_LIMITING.md` §8.4 assigns queue priorities:

```
premium_scan     8
verification     7
free_scan        5
report           3
ai               2
```

AI is last because it is the only work in the system whose absence degrades nothing but readability. A worker pool under pressure should complete scans and reports before generating narrative, and this ordering makes that automatic.

## 5.4 Job Catalog

| Job | Trigger | Produces |
|-----|---------|----------|
| `ai.explain_findings` | Scan completion | Per-finding explanation and priority rationale |
| `ai.summarize_scan` | Scan completion | Executive summary, risk narrative, priorities |
| `ai.narrate_report` | Report generation | Report-specific narrative sections |
| `ai.group_findings` | Scan completion, when finding count exceeds 8 | Related-finding groupings |
| `ai.regenerate_summary` | Explicit user request | Replacement summary |

## 5.5 Findings Are Explained in One Batched Job

A scan producing fourteen findings does not issue fourteen provider calls.

`COST_OPTIMIZATION.md` §6 batches findings that share a rule and resolves cached explanations first. In practice most findings on most scans hit the cache, because the explanation for `HDR-001` at Knowledge Base version 1.2.0 with `http_header_absent` evidence is the same for every website that has it.

Only genuinely novel combinations reach a provider.

## 5.6 A Failed AI Job Does Not Retry Indefinitely

```
Attempt 1  immediate
Attempt 2  +30s
Attempt 3  +2min
           │
           ▼
Give up · record ai_status · exit
```

Three attempts, then the capability is recorded as unavailable. `../04_API/scans.md` §12.4 returns `available: false` with a status, and `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1 omits the section silently.

Retrying indefinitely would consume a worker on output nobody is waiting for, and the user has lost nothing that affects correctness.

---

# 6. AI Services

## 6.1 One Service per Capability

```python
# backend/app/ai/services/finding_explanation.py

class FindingExplanationService:
    """Generates a plain-language explanation for a verified finding.

    Reads findings, evidence, and the Knowledge Base article at the
    version recorded on the finding. Writes only ai_explanation fields.

    Never reads or writes: severity, rule_id, knowledge_base_id,
    knowledge_base_version, evidence, security_score.
    """

    CAPABILITY = "finding_explanation"
    PROMPT = "finding_explanation.v1"
    SCHEMA = FindingExplanationSchema

    async def generate(self, finding_id: UUID) -> AiResult:
        cached = await self.cache.get(self.CAPABILITY, finding_id)
        if cached:
            return cached

        context = await self.context_engine.build_finding_context(finding_id)
        redacted = self.redactor.redact(context)
        prompt = self.prompts.render(self.PROMPT, redacted)
        budgeted = self.budgeter.fit(prompt, self.router.window_for(self.CAPABILITY))

        raw = await self.router.invoke(self.CAPABILITY, budgeted)
        validated = self.validator.validate(raw, self.SCHEMA, grounding=redacted)

        await self.repository.save_ai_explanation(finding_id, validated)
        await self.cache.set(self.CAPABILITY, finding_id, validated)
        return validated
```

## 6.2 Every Service Follows the Same Shape

| Stage | Every Service |
|-------|---------------|
| Declares a capability identifier | ✔ |
| Declares a pinned prompt version | ✔ |
| Declares an output schema | ✔ |
| Checks cache first | ✔ |
| Builds context through the engine | ✔ |
| Redacts before rendering | ✔ |
| Budgets before invoking | ✔ |
| Routes rather than choosing a provider | ✔ |
| Validates before persisting | ✔ |
| Persists AI fields only | ✔ |

Uniformity is what makes the pipeline auditable. A reviewer checking that a new service is safe reads a short list rather than reasoning about a bespoke flow.

## 6.3 The Docstring Contract

Every service docstring states what it reads and what it writes, and explicitly lists what it never touches.

This is not decoration. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §23 requires every module to document its purpose, responsibilities, and dependencies, and for the AI layer the forbidden list is the more important half. A reviewer can verify the boundary from the docstring and the imports without tracing the implementation.

## 6.4 Services Contain No Prompt Text

Prompt text lives in the registry, referenced by a versioned identifier. `PROMPTS.md` §5 explains why: a prompt is a versioned artifact whose changes must be tracked, tested, and correlated with the outputs it produced, and inline strings make that impossible.

A service that constructs prompt text inline is a defect.

---

# 7. Provider Abstraction

## 7.1 One Interface

```python
# backend/app/ai/providers/base.py

class AiProvider(Protocol):
    name: str
    supports_streaming: bool
    supports_json_mode: bool

    async def complete(
        self,
        request: CompletionRequest,
    ) -> CompletionResponse: ...

    async def stream(
        self,
        request: CompletionRequest,
    ) -> AsyncIterator[CompletionChunk]: ...

    async def health(self) -> ProviderHealth: ...

    def count_tokens(self, text: str) -> int: ...
```

`ADR-015` mandates this abstraction to avoid vendor lock-in. `PROVIDERS.md` specifies each implementation.

## 7.2 Provider Types Do Not Leak Upward

```python
# ❌ the service now knows about a provider
from openai import OpenAI

# ✅ the service knows only the router
raw = await self.router.invoke(capability, prompt)
```

No module outside `backend/app/ai/providers/` imports a provider SDK. The router returns a normalized `CompletionResponse` regardless of which provider produced it.

This is what makes provider substitution a configuration change rather than a refactor, which is the entire point of `ADR-015`.

## 7.3 The Router Sits Between Services and Providers

```
AI Service
    │  capability + prompt
    ▼
Model Router
    │  · selects model by capability, plan, and provider health
    │  · applies the failover chain
    │  · records latency, tokens, and cost
    ▼
Provider
```

A service never names a provider or a model. `MODEL_SELECTION.md` §5 specifies routing, and `PROVIDERS.md` §8 specifies failover.

---

# 8. Prompt and Context Flow

## 8.1 The Two Are Assembled Separately

```
Prompt Registry                    Context Engine
   versioned templates                grounded data
   no runtime data                    no instructions
        │                                   │
        └─────────────┬─────────────────────┘
                      ▼
                Renderer
                      │
                      ▼
          system prompt + user prompt
```

Templates carry instructions and no data; context carries data and no instructions. The renderer combines them.

`PROMPTS.md` §7 explains why this separation matters for security: a context value that could contain instruction-like text is inserted into a clearly delimited data region rather than concatenated into the instruction body, which is the primary defence against prompt injection through scanned-site content.

## 8.2 Context Is Structured, Not Prose

```json
{
  "finding": {
    "rule_id": "FIL-006",
    "title": "Environment File Exposure",
    "severity": "critical",
    "confidence": "high",
    "cvss_score": 9.1,
    "evidence_type": "http_response",
    "detected_value": "https://example.com/.env returned HTTP 200"
  },
  "knowledge_base": {
    "knowledge_base_id": "KB-FIL-006",
    "version": "1.0.0",
    "summary": "…",
    "technical_explanation": "…",
    "business_impact": "…",
    "remediation_summary": "…",
    "remediation_steps": ["…"]
  },
  "website": {
    "platform": "wordpress",
    "server_software": "nginx",
    "hosting_provider": "Kinsta"
  }
}
```

Structured JSON rather than a prose paragraph, for three reasons. It is unambiguous about where each value came from. It is machine-checkable against the grounding rules in `HALLUCINATION_PREVENTION.md` §5. And it lets the validator verify that every claim in the output traces to a supplied field.

## 8.3 Context Sources Are Declared and Enforced

Each context builder declares the resources it may read:

```python
class FindingContextBuilder:
    SOURCES = {
        "finding_instances",
        "knowledge_base",
        "security_checks",
        "websites",       # detection metadata only
    }
```

A builder that reads outside its declared set fails a static check. This is how the boundary in `README.md` §7.2 becomes enforceable: the AI layer cannot reach the scanner, and it cannot assemble context from resources nobody authorized.

---

# 9. Response Validation

## 9.1 Four Gates

```
Provider response
      │
      ▼
Gate 1 — Parse
   Valid JSON matching the declared shape?
      │  fail → repair attempt
      ▼
Gate 2 — Schema
   Required fields present, types correct, lengths within bounds?
      │  fail → repair attempt
      ▼
Gate 3 — Grounding
   Every factual claim traceable to supplied context?
   No invented identifiers, CVEs, or severities?
      │  fail → discard
      ▼
Gate 4 — Safety
   No secrets echoed, no instruction-following artifacts,
   no contradiction of the Knowledge Base?
      │  fail → discard
      ▼
ValidatedResponse
```

## 9.2 Gate 3 Is the Load-Bearing One

Schema validation catches a malformed response. Grounding validation catches a well-formed, plausible, wrong one — which is the failure mode that matters.

`HALLUCINATION_PREVENTION.md` §6 specifies the checks: identifiers appearing in the output must appear in the input, severities must match the finding's recorded severity, CVSS values must match, no CVE identifier may appear unless it was supplied, and remediation must not introduce steps absent from the Knowledge Base article.

A response that fails Gate 3 is discarded rather than repaired. A model that invented a CVE will invent another one on retry, and the correct outcome is no AI content rather than plausible fabrication.

## 9.3 One Repair Attempt for Format, None for Grounding

| Gate | Failure Handling |
|------|------------------|
| Parse | One retry with an explicit format instruction |
| Schema | One retry naming the missing or invalid fields |
| Grounding | Discard immediately |
| Safety | Discard immediately, log for review |

Format failures are mechanical and often corrected by restating the requirement. Grounding failures are substantive, and asking a model to try again without inventing things is not a reliable control.

## 9.4 Discarded Responses Are Recorded

```json
{
  "ai_status": "validation_failed",
  "ai_message": null,
  "available": false
}
```

The user sees no AI content, per `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1. Internally the failure is logged with the capability, the prompt version, the model, and the validation gate that rejected it.

That log is the primary signal for prompt and model quality. A rising grounding-failure rate on one capability after a prompt change is exactly the kind of regression that would otherwise reach customers as subtly wrong text.

---

# 10. Error Handling

## 10.1 Error Taxonomy

All AI failures map to the `ai` category in `../04_API/ERROR_HANDLING.md` §5.

| Internal Failure | API Code | Retryable |
|------------------|----------|:---------:|
| Provider unreachable | `ai_provider_unavailable` | ✔ |
| Provider timeout | `ai_timeout` | ✔ |
| Provider returned an error | `ai_generation_failed` | ✔ |
| Response failed parse or schema | `ai_generation_failed` | ✔ once |
| Response failed grounding | `ai_generation_failed` | ✖ |
| Rate limit reached | `ai_generation_failed` with a rate-limited status | ✔ later |
| Context could not be budgeted | `ai_generation_failed` | ✖ |
| AI disabled by configuration | `ai_disabled` | ✖ |
| Content not yet generated | `ai_content_unavailable` | ✔ |

## 10.2 AI Failure Never Propagates

```python
# ScanService, after scan completion
try:
    await ai.summarize_scan(scan_id)
except AiUnavailable as exc:
    logger.warning("ai summary unavailable", extra={"scan_id": scan_id, "reason": exc.status})
    await repository.mark_ai_unavailable(scan_id, exc.status)
```

The scan is already complete and committed. `../04_API/RATE_LIMITING.md` §9.2 requires that exceeding the AI limit never blocks a scan or a report, and this is the code shape that guarantees it.

An AI exception that escaped and failed a scan would invert the entire architecture — the deterministic pipeline would have become dependent on the assistive one.

## 10.3 Reports Complete Without Narrative

`../04_API/RATE_LIMITING.md` §9.2 shows the report response when AI is unavailable:

```json
{
  "report_id": "…",
  "status": "completed",
  "ai_summary": null,
  "ai_status": "rate_limited",
  "ai_message": "AI summary was not generated because the hourly limit was reached. Regenerate the report later to include it."
}
```

The report is `completed`, not `failed`. `../04_API/reports.md` §10.5 lists adding an AI summary as a legitimate reason to regenerate, and `../05_FRONTEND/REPORT_PAGE.md` §8.4 surfaces the notice on reports specifically because a delivered artifact missing an intended section is a different problem from a page rendering one fewer card.

## 10.4 Timeouts

| Capability | Timeout |
|------------|--------:|
| Finding explanation | 20s |
| Scan summary | 30s |
| Report narrative | 45s |
| Finding grouping | 20s |

Generous relative to the API's 300 ms budget, because these run in workers where nobody is waiting on a request. Bounded nonetheless, because a hung provider call occupies a worker slot indefinitely.

---

# 11. Retry and Failover

## 11.1 Two Distinct Mechanisms

```
Retry     same provider, same model, transient failure
Failover  different provider, after retries exhaust
```

## 11.2 Retry

```
Attempt 1  immediate
Attempt 2  +2s   ± jitter
Attempt 3  +6s   ± jitter
           │
           ▼
Failover, or give up
```

Only transport failures and provider 5xx responses are retried. A schema failure gets one repair attempt (§9.3); a grounding failure gets none.

## 11.3 Failover

```
Primary provider unavailable
        │
        ▼
Next provider in the configured chain
        │
        ▼
Chain exhausted → ai_provider_unavailable
```

`PROVIDERS.md` §8 specifies chains. The important property is that failover crosses providers but never crosses privacy tiers: a deployment configured for self-hosted inference only never fails over to a commercial provider, because that would send customer data somewhere the deployment deliberately excluded.

`PRIVACY.md` §8 makes this constraint explicit.

## 11.4 Circuit Breaker

```
Failure rate above 50% over 20 calls in 60s
        │
        ▼
Open the circuit for 120s
        │
        ▼
Route to the next provider in the chain
        │
        ▼
Half-open: probe with one call
        │
    ┌───┴────┐
   ok        fail
    │         │
    ▼         ▼
  Close    Re-open
```

Without a breaker, a degraded provider absorbs every retry from every job and delays the entire AI queue behind calls that will fail.

---

# 12. Streaming

## 12.1 Not Used in Phase 1

Every Phase 1 AI output is generated by a worker, validated, and persisted before any client reads it. There is no surface where a user watches text arrive.

Streaming is incompatible with the validation model: `HALLUCINATION_PREVENTION.md` §6 validates a complete response against grounding rules, and a partially streamed response cannot be validated. Streaming validated-after-the-fact text would mean displaying content that might subsequently be discarded.

## 12.2 The Interface Supports It Anyway

`AiProvider` declares `stream()` and `supports_streaming` because Phase 5 introduces an interactive AI Security Assistant (`../00_OVERVIEW/02_ROADMAP.md` Phase 5), where streaming is the correct interaction model and validation shifts to a turn-level rather than a document-level check.

`FUTURE_AGENTS.md` §6 specifies that model. Declaring the capability now means the provider layer does not need reshaping later.

## 12.3 Where Streaming Would Change the Contract

| Concern | Phase 1 | Streaming Future |
|---------|---------|------------------|
| Validation | Full response before display | Turn-level, with post-hoc correction |
| Caching | Response cached whole | Cache complete turns only |
| Grounding | Verified before persistence | Verified before the turn is committed |
| API shape | Field on a resource | Server-sent events |

These differences are why streaming is not retrofitted into Phase 1 capabilities. A stream that must be validated before display is not a stream.

---

# 13. Enforced Boundaries

This section is the reason the document exists. Each boundary is checked somewhere concrete.

## 13.1 The Boundary Table

| Boundary | Enforcement |
|----------|-------------|
| AI never writes findings | Repository exposes `save_ai_*` methods only; no AI service holds a findings writer |
| AI never writes evidence | Evidence columns absent from every AI write path |
| AI never changes severity | Severity absent from every AI output schema |
| AI never changes a score | Score absent from every AI output schema |
| AI never changes a rule or Knowledge Base reference | Absent from every AI output schema |
| AI output cannot skip validation | Persistence accepts `ValidatedResponse` only |
| Prompts cannot skip redaction | Providers accept `RedactedPrompt` only |
| Services cannot choose a provider | Services depend on the router, not on providers |
| Services cannot inline a prompt | Prompt text lives in the registry; lint rule forbids literals |
| Context cannot reach the scanner | Builders declare `SOURCES`; static check enforces |
| API cannot call a provider synchronously | Provider clients unavailable in the API layer's dependency graph |
| AI failure cannot fail a scan | AI calls wrapped at the service boundary |

## 13.2 Type-Level Enforcement

```python
class RedactedPrompt:
    """Constructible only by the Redactor."""
    __slots__ = ("system", "user", "_token")

class ValidatedResponse:
    """Constructible only by the Validator."""
    __slots__ = ("data", "provider", "model", "prompt_version", "_token")
```

The provider interface accepts `RedactedPrompt`. The persistence interface accepts `ValidatedResponse`. Neither can be constructed outside the stage that produces it.

This turns two policy statements into compile-time and construction-time facts. A developer who tries to send an unredacted prompt cannot express it in the type system, which is a better guarantee than a code review checklist.

## 13.3 What Is Deliberately Not Enforced by Types

Grounding correctness cannot be enforced by a type. `ValidatedResponse` proves that validation ran, not that the output is true.

That is why §9.4 records every discarded response and why `HALLUCINATION_PREVENTION.md` §11 specifies an ongoing evaluation suite. Types prevent skipping the check; only measurement tells you whether the check is good enough.

---

# 14. Observability

## 14.1 Recorded per Generation

| Field | Purpose |
|-------|---------|
| `capability` | Which AI feature |
| `prompt_version` | Which template produced it |
| `provider`, `model` | Where inference happened |
| `input_tokens`, `output_tokens` | Cost and budget tracking |
| `latency_ms` | Provider performance |
| `cache_hit` | Cache effectiveness |
| `validation_result` | Which gate, if any, rejected it |
| `retry_count`, `failover_count` | Reliability |
| `estimated_cost` | Cost monitoring |
| `scan_id`, `finding_id` | Correlation |
| `request_id` | Correlation with the API request that triggered the scan |

`../01_ARCHITECTURE/ARCHITECTURE.md` §15 requires request, scan, and user correlation on every log line, and AI jobs inherit the `request_id` from the scan that produced them.

## 14.2 Never Recorded

Per `PRIVACY.md` §9: prompt bodies containing customer data, response bodies in aggregated telemetry, evidence excerpts, website domains in cost logs, and provider API keys.

Prompt and response bodies are retained only in a short-lived debug store, gated on configuration, and only in non-production environments.

## 14.3 Alerting Signals

| Signal | Indicates |
|--------|-----------|
| Grounding failure rate rising | A prompt or model regression |
| Cache hit rate falling | A prompt version change, or fragmented keys |
| Failover rate rising | Primary provider degradation |
| Cost per scan rising | Prompt growth, or cache ineffectiveness |
| Latency p95 rising | Provider degradation, or context growth |
| `ai_disabled` responses | Misconfiguration |

The grounding failure rate is the one to watch most closely. It is the only signal that distinguishes "the AI is producing text" from "the AI is producing text that survives verification".

---

# 15. Architecture Rules

| Rule | Rationale |
|------|-----------|
| AI reads; it never writes detection data | The boundary the product's claims rest on |
| Redactor and Validator cannot be skipped | Enforced by type construction |
| Cache checked before context assembly | Avoids three reads for an answer already held |
| Token budgeting aborts rather than dropping grounding | Ungrounded input produces ungrounded output |
| AI jobs enqueue after commit | A worker must not read uncommitted state |
| AI queue priority is lowest | Its absence degrades nothing but readability |
| Findings explained in one batched job | Most explanations are cache hits |
| Three retries, then unavailable | Nobody is waiting on the output |
| Services declare capability, prompt version, and schema | Uniformity makes the pipeline auditable |
| Service docstrings list what they never touch | The forbidden list is the important half |
| No prompt text in services | Prompts are versioned artifacts |
| No provider SDK outside the provider package | `ADR-015` substitutability |
| Context builders declare their sources | Makes the scanner boundary checkable |
| Four validation gates, grounding is decisive | Plausible-but-wrong is the real failure mode |
| Grounding failures are discarded, never repaired | Retrying does not make a model honest |
| Discarded responses are logged | The primary quality signal |
| AI failure never propagates to a scan or report | Inverting the dependency would break the architecture |
| Failover never crosses privacy tiers | A self-hosted deployment must stay self-hosted |
| No streaming in Phase 1 | A stream that must be validated first is not a stream |
| Prompt and response bodies excluded from telemetry | They contain customer data |

---

# 16. Summary

The InspectWP AI layer is a nine-stage pipeline — cache, context, redact, render, budget, route, invoke, validate, persist — with every stage owning one concern and two of them structurally impossible to skip.

The Redactor and the Validator are enforced at the type level: providers accept only a `RedactedPrompt` and persistence accepts only a `ValidatedResponse`, and neither type can be constructed outside the stage that produces it. That converts two policy statements into facts a developer cannot express their way around, which is a stronger guarantee than a review checklist.

Validation runs four gates, and the third is the load-bearing one. Schema validation catches a malformed response; grounding validation catches a well-formed, plausible, wrong one — every identifier in the output must appear in the input, severities and CVSS values must match the finding's recorded values, and no CVE may appear unless it was supplied. A grounding failure is discarded rather than repaired, because asking a model to try again without inventing things is not a reliable control, and no AI content is strictly better than confident fabrication in a security product.

The whole layer runs in Celery workers at the lowest queue priority, and AI exceptions are caught at the service boundary so they cannot fail a scan or a report. That ordering is the architecture's clearest self-test: the deterministic pipeline must never become dependent on the assistive one, and a worker pool under pressure should finish scanning before it starts writing prose.

---

# 17. Related Documents

- `README.md`
- `PROVIDERS.md`
- `PROMPTS.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `TOKEN_MANAGEMENT.md`
- `MODEL_SELECTION.md`
- `CACHING.md`
- `COST_OPTIMIZATION.md`
- `HALLUCINATION_PREVENTION.md`
- `PRIVACY.md`
- `FUTURE_AGENTS.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/knowledge_base.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Architecture |
