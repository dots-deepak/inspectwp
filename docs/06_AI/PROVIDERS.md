# InspectWP - AI Providers

**Project:** InspectWP  
**Document:** AI Provider Abstraction  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the provider abstraction layer: the interface every AI provider implements, the five supported providers, how they are configured, and how the platform fails over between them.

`ADR-015` fixes the decision: use an abstraction layer for AI providers, with Ollama in development and provider abstraction supporting multiple LLMs in production, in order to avoid vendor lock-in.

That decision is more consequential for InspectWP than for a typical product. `PRIVACY.md` establishes that AI prompts contain findings, evidence shapes, and website metadata — customer security data. Some customers will not accept that data reaching a commercial provider at all, which means self-hosted inference is not a development convenience but a deployment mode the platform must support in production. An architecture coupled to one commercial API could not offer it.

---

# 2. Scope

## In Scope

- The provider interface
- The five supported providers and their characteristics
- Configuration
- Provider selection
- Failover chains and privacy tiers
- Health checking and circuit breaking
- Token counting per provider
- Adding a provider

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Which model a capability uses | `MODEL_SELECTION.md` |
| Prompt content | `PROMPTS.md` |
| What may be sent to a provider | `PRIVACY.md` |
| Cost per provider | `COST_OPTIMIZATION.md` |
| Retry and circuit-breaker placement | `AI_ARCHITECTURE.md` §11 |
| Deployment of self-hosted inference | `../10_DEPLOYMENT/` |

---

# 3. The Provider Interface

## 3.1 Definition

```python
# backend/app/ai/providers/base.py

from typing import Protocol, AsyncIterator


class AiProvider(Protocol):
    """Transport to a language model.

    Implementations own request shaping, authentication, and response
    normalization for exactly one provider. They own nothing else:
    no prompt construction, no context assembly, no validation,
    no caching, no model choice.
    """

    name: str
    privacy_tier: PrivacyTier
    supports_streaming: bool
    supports_json_mode: bool
    supports_system_prompt: bool

    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Single-shot completion. Raises ProviderError on failure."""
        ...

    async def stream(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        """Streaming completion. Phase 5 — see AI_ARCHITECTURE.md §12."""
        ...

    async def health(self) -> ProviderHealth:
        """Cheap reachability and readiness check."""
        ...

    def count_tokens(self, text: str, model: str) -> int:
        """Provider-accurate token count for budgeting."""
        ...

    def estimate_cost(self, usage: TokenUsage, model: str) -> Decimal:
        """Estimated cost in USD. Zero for self-hosted providers."""
        ...
```

## 3.2 Normalized Request

```python
@dataclass(frozen=True)
class CompletionRequest:
    prompt: RedactedPrompt          # constructible only by the Redactor
    model: str
    max_output_tokens: int
    temperature: float
    json_schema: dict | None        # provider-enforced structure where supported
    timeout_seconds: float
    capability: str                 # for telemetry only
    correlation_id: str
```

`prompt` is a `RedactedPrompt`, per `AI_ARCHITECTURE.md` §13.2. A provider cannot be invoked with unredacted content, because the type cannot be constructed outside the Redactor.

## 3.3 Normalized Response

```python
@dataclass(frozen=True)
class CompletionResponse:
    text: str
    usage: TokenUsage
    model: str
    provider: str
    finish_reason: FinishReason     # complete · length · content_filter · error
    latency_ms: int
    raw_id: str | None              # provider request id, for support
```

Every provider returns this shape. The router, the validator, and the telemetry pipeline are provider-agnostic because of it.

## 3.4 Normalized Errors

```python
class ProviderError(Exception):
    provider: str
    kind: ProviderErrorKind
    retryable: bool
    retry_after_seconds: float | None
```

| `kind` | Retryable | Typical Cause |
|--------|:---------:|---------------|
| `unreachable` | ✔ | Network failure, provider down |
| `timeout` | ✔ | Slow inference |
| `rate_limited` | ✔ | Provider quota; honour `retry_after_seconds` |
| `server_error` | ✔ | Provider 5xx |
| `authentication` | ✖ | Bad or missing credentials |
| `invalid_request` | ✖ | Malformed request; a platform defect |
| `context_too_long` | ✖ | Budgeting failed upstream |
| `content_filtered` | ✖ | Provider refused the request |
| `model_not_found` | ✖ | Misconfiguration |

Normalization is what allows the retry logic in `AI_ARCHITECTURE.md` §11 to exist once rather than per provider. Each provider's SDK signals these conditions differently; each implementation translates them.

## 3.5 `content_filtered` Deserves Comment

A commercial provider's safety filter may refuse a prompt describing a security vulnerability.

This is a real operational concern rather than a hypothetical. Prompts contain phrases like "environment file publicly accessible, database credentials exposed", which pattern-match against categories some filters treat as sensitive.

It is marked non-retryable because retrying identical content will be refused identically. `PROMPTS.md` §6.4 specifies the framing that minimizes it — the system prompt establishes a defensive-security context and the task as explanatory rather than exploitative — and `MODEL_SELECTION.md` §8 records filter behaviour as a model selection criterion.

When it occurs, the capability degrades per `AI_ARCHITECTURE.md` §10.2. It never fails a scan.

---

# 4. Privacy Tiers

## 4.1 The Classification

```python
class PrivacyTier(IntEnum):
    SELF_HOSTED = 1      # inference within the deployment's own infrastructure
    PRIVATE_CLOUD = 2    # dedicated tenancy, contractual no-training guarantee
    PUBLIC_API = 3       # shared commercial API
```

| Tier | Providers |
|-----:|-----------|
| 1 | Ollama |
| 2 | Azure OpenAI |
| 3 | OpenAI, Anthropic, Google Gemini |

## 4.2 Why the Tier Is a Provider Property

A deployment declares a maximum acceptable tier. The router never selects a provider above it, and failover never escalates across it.

`PRIVACY.md` §8 specifies the constraint, and the reason is direct: a customer who chose self-hosted inference chose it so their security findings never leave their infrastructure. A failover that silently promoted a request to a public API during an Ollama outage would violate that choice at exactly the moment nobody was watching — and would be indistinguishable, from the customer's side, from the platform having lied about its data handling.

Tier is therefore a first-class property of the interface rather than a deployment note.

---

# 5. Supported Providers

## 5.1 Overview

| Provider | Tier | Role | Streaming | JSON Mode | Cost |
|----------|-----:|------|:---------:|:---------:|------|
| Ollama | 1 | Development default; self-hosted production | ✔ | ✔ | None |
| OpenAI | 3 | Commercial production | ✔ | ✔ | Per token |
| Anthropic | 3 | Commercial production | ✔ | ✔ | Per token |
| Azure OpenAI | 2 | Enterprise production | ✔ | ✔ | Per token |
| Google Gemini | 3 | Commercial production | ✔ | ✔ | Per token |

## 5.2 Ollama

```python
class OllamaProvider:
    name = "ollama"
    privacy_tier = PrivacyTier.SELF_HOSTED
    supports_streaming = True
    supports_json_mode = True
    supports_system_prompt = True
```

| Property | Value |
|----------|-------|
| Transport | HTTP to a local or in-cluster Ollama server |
| Authentication | None; network-scoped |
| Models | Any locally pulled model; defaults in `MODEL_SELECTION.md` §4 |
| Cost | Zero marginal; infrastructure only |
| Token counting | Provider endpoint, with a heuristic fallback |
| Structured output | `format: json` with a schema |

`ADR-015` names Ollama as the development provider, and `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §18 includes it in the Docker Compose topology.

Its production role is the more interesting one. A deployment configured for tier 1 only is fully functional: every Phase 1 capability works, quality is lower than a frontier model, and no customer data leaves the deployment. `PRIVACY.md` §7 treats this as a supported enterprise mode rather than a degraded one.

**Operational note.** Ollama's failure modes differ from a commercial API. It has no rate limit but finite concurrency, and an overloaded instance produces timeouts rather than `429`s. `MODEL_SELECTION.md` §9 sets concurrency lower for self-hosted inference than the AI limits in `../04_API/RATE_LIMITING.md` §9.2 would allow.

## 5.3 OpenAI

```python
class OpenAiProvider:
    name = "openai"
    privacy_tier = PrivacyTier.PUBLIC_API
    supports_streaming = True
    supports_json_mode = True
    supports_system_prompt = True
```

| Property | Value |
|----------|-------|
| Authentication | API key from configuration |
| Structured output | JSON schema mode |
| Token counting | Local tokenizer for the model family |
| Rate limits | Provider-enforced; `rate_limited` carries `retry_after` |
| Organization scoping | Configured where the account requires it |

Configuration must set the account to exclude API data from training. `PRIVACY.md` §6 makes this a deployment requirement rather than a preference, and the provider implementation records the setting in its health payload so a misconfiguration is visible.

## 5.4 Anthropic

```python
class AnthropicProvider:
    name = "anthropic"
    privacy_tier = PrivacyTier.PUBLIC_API
    supports_streaming = True
    supports_json_mode = True
    supports_system_prompt = True
```

| Property | Value |
|----------|-------|
| Authentication | API key from configuration |
| System prompt | First-class parameter, separate from messages |
| Structured output | Tool-use or schema-constrained output |
| Token counting | Provider token-count endpoint |
| Long context | Suits report-level narrative |

The separate system-prompt parameter is a genuine advantage for this application. `PROMPTS.md` §7 relies on a hard separation between instructions and data as the primary prompt-injection defence, and a provider that models that separation natively is easier to reason about than one where both are concatenated into a message list.

## 5.5 Azure OpenAI

```python
class AzureOpenAiProvider:
    name = "azure_openai"
    privacy_tier = PrivacyTier.PRIVATE_CLOUD
    supports_streaming = True
    supports_json_mode = True
    supports_system_prompt = True
```

| Property | Value |
|----------|-------|
| Authentication | API key or managed identity |
| Endpoint | Tenant-specific resource endpoint |
| Model reference | Deployment name, not model name |
| Region | Configurable; supports data-residency requirements |
| Contractual position | No training on customer data |

Tier 2 rather than tier 3 because of the dedicated resource, the regional pinning, and the contractual guarantees — which together are what make it acceptable to enterprise customers who reject tier 3 but cannot operate self-hosted inference.

The deployment-name indirection is the one place a provider's model addressing differs structurally from the others. `MODEL_SELECTION.md` §7 maps logical model names to Azure deployment names in configuration, so `MODEL_SELECTION.md` routing rules remain provider-agnostic.

## 5.6 Google Gemini

```python
class GeminiProvider:
    name = "gemini"
    privacy_tier = PrivacyTier.PUBLIC_API
    supports_streaming = True
    supports_json_mode = True
    supports_system_prompt = True
```

| Property | Value |
|----------|-------|
| Authentication | API key from configuration |
| Structured output | Response schema |
| Token counting | Provider endpoint |
| Long context | Suits large Scan Artifact context |
| Safety settings | Configurable thresholds |

Gemini's configurable safety thresholds matter for the `content_filtered` concern in §3.5. Security-vulnerability prompts are legitimate defensive content, and a provider that allows the threshold to be tuned reduces spurious refusals — though `PROMPTS.md` §6.4's framing remains the primary mitigation.

---

# 6. Configuration

## 6.1 All Configuration Comes From Environment

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11 requires configuration from `.env` with no hardcoded values.

```
AI_ENABLED=true
AI_MAX_PRIVACY_TIER=3
AI_PROVIDER_CHAIN=anthropic,openai,ollama
AI_DEFAULT_TIMEOUT_SECONDS=30

OLLAMA_BASE_URL=http://ollama:11434
OLLAMA_DEFAULT_MODEL=llama3.1:8b
OLLAMA_MAX_CONCURRENCY=2

OPENAI_API_KEY=
OPENAI_ORGANIZATION=
OPENAI_BASE_URL=

ANTHROPIC_API_KEY=
ANTHROPIC_BASE_URL=

AZURE_OPENAI_API_KEY=
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_VERSION=
AZURE_OPENAI_DEPLOYMENTS=summary:gpt-4o-summary,explain:gpt-4o-mini-explain

GEMINI_API_KEY=
GEMINI_SAFETY_THRESHOLD=BLOCK_ONLY_HIGH
```

## 6.2 Configuration Is Validated at Startup

```
Application starts
      │
      ▼
AI_ENABLED?  ── false ──► every capability returns ai_disabled
      │
     true
      │
      ▼
Parse AI_PROVIDER_CHAIN
      │
      ▼
Every named provider configured?     ── no ──► fail startup
      │
      ▼
Every provider's tier ≤ AI_MAX_PRIVACY_TIER?  ── no ──► fail startup
      │
      ▼
Log the resolved chain with tiers
      │
      ▼
Ready
```

Failing startup on a tier violation is deliberate. A chain listing `openai` under `AI_MAX_PRIVACY_TIER=1` is a configuration mistake with a data-disclosure consequence, and the correct time to discover it is at deployment rather than during the first outage.

`AI_ENABLED=false` is a supported production mode. `../04_API/ERROR_HANDLING.md` §8.11 defines `ai_disabled`, and a deployment for a customer who wants no AI at all is a legitimate configuration rather than a broken one.

## 6.3 Secrets Are Never Logged

Provider credentials are excluded from logs, error reports, health payloads, and telemetry, per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20 and `PRIVACY.md` §9.

Health output reports only whether a credential is present:

```json
{
  "provider": "openai",
  "configured": true,
  "reachable": true,
  "privacy_tier": 3,
  "training_excluded": true
}
```

---

# 7. Provider Selection

## 7.1 The Router Decides, Not the Service

`AI_ARCHITECTURE.md` §7.3 places the router between services and providers. A service names a capability; the router chooses.

```
Capability
    │
    ▼
Candidate models for this capability      MODEL_SELECTION.md §5
    │
    ▼
Filter by AI_MAX_PRIVACY_TIER
    │
    ▼
Filter by circuit state
    │
    ▼
Filter by configured availability
    │
    ▼
Order by the configured chain
    │
    ▼
First candidate
```

## 7.2 Selection Inputs

| Input | Effect |
|-------|--------|
| Capability | Determines the model class needed |
| Tenant plan | Premium may route to a higher-quality model |
| Privacy tier ceiling | Hard filter; never exceeded |
| Circuit state | Open circuits are skipped |
| Configured chain order | Preference among eligible candidates |
| Context size | A too-large context filters out small-window models |

## 7.3 The Chain Is Ordered by Preference, Not by Cost

`AI_PROVIDER_CHAIN=anthropic,openai,ollama` expresses operator preference.

A chain ending in `ollama` is a deliberate pattern: commercial providers first for quality, self-hosted last as a floor that is always reachable. It means a total commercial outage degrades output quality rather than removing the capability — provided the deployment's tier ceiling permits tier 3 at all.

Cost-driven routing is a different mechanism and belongs to `MODEL_SELECTION.md` §6, which chooses a *model* per capability. The chain chooses a *provider* when the preferred one is unavailable.

---

# 8. Failover

## 8.1 The Chain

```
Request for capability C
      │
      ▼
Provider 1  anthropic
      │
   ┌──┴────────────────────────┐
   │                           │
success                     failure after retries
   │                           │
   ▼                           ▼
return                  Provider 2  openai
                               │
                        ┌──────┴─────────────────┐
                        │                        │
                     success                  failure
                        │                        │
                        ▼                        ▼
                     return             Provider 3  ollama
                                                │
                                         ┌──────┴───────┐
                                         │              │
                                      success        failure
                                         │              │
                                         ▼              ▼
                                      return   ai_provider_unavailable
```

## 8.2 Failover Is Attempted Only for Retryable Failures

| Failure | Failover |
|---------|:--------:|
| `unreachable` | ✔ |
| `timeout` | ✔ |
| `rate_limited` | ✔ |
| `server_error` | ✔ |
| `authentication` | ✔ — the next provider may be configured correctly |
| `model_not_found` | ✔ — configuration error for this provider only |
| `invalid_request` | ✖ — a platform defect; every provider will reject it |
| `context_too_long` | ✖ — budgeting failed upstream |
| `content_filtered` | ✔ once — a different provider's filter may permit it |

`content_filtered` failing over once is a considered choice. §3.5 notes that a security-vulnerability prompt can trip a commercial safety filter, and a different provider's filter may not. Failing over once rather than through the whole chain bounds the cost of a prompt that is genuinely being refused everywhere.

## 8.3 Failover Never Escalates Privacy Tier

```python
def eligible_for_failover(current: AiProvider, candidate: AiProvider, ceiling: PrivacyTier) -> bool:
    return candidate.privacy_tier <= ceiling
```

The ceiling is the deployment's configured maximum, not the current provider's tier. A chain may fail over from a tier 1 provider to another tier 1 provider, but never above the ceiling.

This is the constraint from §4.2 expressed in code. `PRIVACY.md` §8 records it as a compliance guarantee, and it is the difference between a deployment promise and a deployment default.

## 8.4 Failover Is Recorded

```json
{
  "capability": "scan_summary",
  "attempted": [
    { "provider": "anthropic", "outcome": "timeout", "attempts": 3 },
    { "provider": "openai", "outcome": "success", "attempts": 1 }
  ],
  "failover_count": 1,
  "model": "…",
  "provider": "openai"
}
```

The recorded `provider` and `model` are what the response was actually generated by, and they are surfaced to the user per `../04_API/scans.md` §12.4 — because `ADR-015` mandates provider abstraction and a user should be able to tell which model produced the narrative they are reading.

A rising failover rate is an alerting signal per `AI_ARCHITECTURE.md` §14.3.

---

# 9. Health and Circuit Breaking

## 9.1 Health Checks

```python
@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    configured: bool
    reachable: bool
    latency_ms: int | None
    circuit_state: CircuitState
    privacy_tier: PrivacyTier
    checked_at: datetime
```

| Property | Value |
|----------|-------|
| Interval | 60 seconds per configured provider |
| Method | Minimal completion, or a provider health endpoint where available |
| Timeout | 5 seconds |
| Storage | Redis, shared across workers |
| Exposure | `GET /api/v1/admin/system` for administrators |

Health is shared through Redis rather than held per worker so that one worker discovering a degraded provider informs the rest, rather than each worker independently exhausting its retries.

## 9.2 Circuit Breaker

Specified in `AI_ARCHITECTURE.md` §11.4, keyed per provider and per model:

| Parameter | Value |
|-----------|-------|
| Failure threshold | 50% over 20 calls in 60 seconds |
| Open duration | 120 seconds |
| Half-open probe | One call |
| Recovery | Close on success, re-open on failure |

Keying per provider *and* model matters. A single unavailable model on an otherwise healthy provider should not open the circuit for that provider's other models, which would trigger unnecessary failover for capabilities that were working.

## 9.3 Health Checks Cost Money

A per-minute minimal completion against three commercial providers is a real, if small, recurring cost.

Health checks therefore use the smallest available model, a minimal prompt, and a low output cap — and are skipped entirely for a provider that has served a successful request within the interval. A provider in active use is demonstrably healthy, and probing it separately is waste.

`COST_OPTIMIZATION.md` §9 accounts for this.

---

# 10. Token Counting

## 10.1 Counting Is Provider-Specific

Each provider tokenizes differently, and the token budgeter in `TOKEN_MANAGEMENT.md` needs an accurate count for the model that will actually run.

| Provider | Method |
|----------|--------|
| Ollama | Provider endpoint; heuristic fallback |
| OpenAI | Local tokenizer for the model family |
| Anthropic | Provider token-count endpoint, cached |
| Azure OpenAI | Same tokenizer as the underlying OpenAI model |
| Gemini | Provider endpoint, cached |

## 10.2 Counting Happens After Routing

Budgeting cannot precede routing, because the count depends on the tokenizer of the selected model.

`AI_ARCHITECTURE.md` §4.1 orders the pipeline budget-then-route, which is a simplification: the budgeter uses the router's *provisional* selection to obtain a tokenizer, and re-checks if failover changes the model. `TOKEN_MANAGEMENT.md` §5 specifies the interaction.

A context that fits a large-window model but not a small one is a real case, and it is why the router filters candidates by context size (§7.2).

## 10.3 Remote Counting Is Cached

Providers that expose a counting endpoint charge a round trip for it. Counts are cached in Redis keyed by content hash and model, since the same context is frequently counted more than once across a retry or a failover.

Where a remote count is unavailable, a conservative local estimate with a 10% margin is used. Over-estimating is safe — it triggers compression earlier than strictly necessary — while under-estimating produces a `context_too_long` failure after the request has been paid for.

---

# 11. Adding a Provider

## 11.1 Requirements

```
☐ Implement AiProvider fully; no unimplemented methods
☐ Declare a privacy tier with written justification
☐ Normalize every error to a ProviderErrorKind
☐ Implement accurate token counting
☐ Implement cost estimation, or return zero for self-hosted
☐ Implement a health check
☐ Support system prompts, or document the emulation
☐ Support structured output, or document the fallback
☐ Add configuration keys with startup validation
☐ Add contract tests against the shared provider suite
☐ Add a grounding evaluation run for the default model
☐ Document data-handling terms in PRIVACY.md
☐ Record the addition in MODEL_SELECTION.md
```

## 11.2 The Shared Contract Test Suite

Every provider runs the same suite:

| Test | Asserts |
|------|---------|
| Basic completion | Returns a normalized response |
| System prompt honoured | Instructions take effect |
| Structured output | Response conforms to the supplied schema |
| Token counting | Within 5% of the provider's billed count |
| Timeout | Raises `timeout`, not a generic error |
| Authentication failure | Raises `authentication` |
| Unknown model | Raises `model_not_found` |
| Oversized context | Raises `context_too_long` |
| Rate limit | Raises `rate_limited` with `retry_after` where provided |
| Redaction enforced | Cannot be invoked without a `RedactedPrompt` |
| Cost estimate | Non-negative; zero for self-hosted |

A provider that passes this suite is substitutable. That substitutability is the deliverable of `ADR-015`, and a suite that every provider must pass is how it stays true as providers are added.

## 11.3 A New Provider Does Not Change Anything Above It

Adding a provider touches:

```
backend/app/ai/providers/<new>.py       new implementation
backend/app/ai/providers/registry.py    registration
config                                  keys
docs/06_AI/PROVIDERS.md                  this document
docs/06_AI/MODEL_SELECTION.md            routing entry
docs/06_AI/PRIVACY.md                    data-handling terms
```

It touches no service, no prompt, no context builder, and no validator. If a provider addition requires changes above the provider layer, the abstraction has leaked and the leak is the defect.

---

# 12. Provider Rules

| Rule | Rationale |
|------|-----------|
| One interface; no provider types above the provider package | `ADR-015` substitutability |
| Providers accept only a `RedactedPrompt` | Cannot be invoked with unredacted data |
| Every error normalized to a `ProviderErrorKind` | Retry logic exists once |
| Privacy tier is a provider property | Failover must respect it |
| Failover never exceeds the configured tier ceiling | A self-hosted deployment stays self-hosted |
| Startup fails on a tier violation | Discover it at deployment, not during an outage |
| `AI_ENABLED=false` is a supported mode | Some customers want no AI |
| Credentials never logged, including in health output | `DEVELOPMENT_BLUEPRINT.md` §20 |
| Health shared through Redis | One worker's discovery informs the rest |
| Circuit keyed per provider and model | One bad model must not disable a healthy provider |
| Health checks skipped for actively used providers | They cost money and prove nothing new |
| Token counting is provider-accurate | Budgeting depends on it |
| Remote token counts cached | They cost a round trip |
| Under-estimating tokens is worse than over-estimating | One wastes headroom, the other wastes a paid request |
| `content_filtered` fails over once, not through the chain | Bounds cost when every filter refuses |
| Every provider passes the shared contract suite | Substitutability must be verified, not assumed |
| A new provider changes nothing above the provider layer | Otherwise the abstraction has leaked |

---

# 13. Summary

InspectWP reaches every language model through one interface, and no module outside the provider package imports a provider SDK. That is `ADR-015` implemented rather than merely stated, and it is verified by a shared contract suite every provider must pass — substitutability that is asserted rather than assumed.

The abstraction carries one property most provider layers do not: a privacy tier. Ollama is tier 1 self-hosted, Azure OpenAI is tier 2 private cloud, and OpenAI, Anthropic, and Gemini are tier 3 public APIs. A deployment declares a ceiling, the router never selects above it, and failover never escalates across it. That constraint exists because a customer who chose self-hosted inference chose it so their security findings never leave their infrastructure, and a failover that silently promoted a request to a public API during an outage would break that promise at precisely the moment nobody was watching.

The chain pattern that follows from this is worth noting: commercial providers first for quality, self-hosted last as a floor that is always reachable. A total commercial outage then degrades output quality rather than removing the capability — for deployments whose ceiling permits tier 3 at all.

Two operational details matter more than they appear. Errors are normalized to a fixed taxonomy so the retry and failover logic in `AI_ARCHITECTURE.md` §11 exists once rather than per provider. And `content_filtered` is a genuine failure mode rather than a theoretical one: prompts describing exposed credentials pattern-match against categories some commercial safety filters treat as sensitive, which is why the framing in `PROMPTS.md` §6.4 establishes a defensive-security context and why filter behaviour is a model selection criterion.

---

# 14. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `MODEL_SELECTION.md`
- `PROMPTS.md`
- `TOKEN_MANAGEMENT.md`
- `COST_OPTIMIZATION.md`
- `PRIVACY.md`
- `HALLUCINATION_PREVENTION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../10_DEPLOYMENT/`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Provider Abstraction |
