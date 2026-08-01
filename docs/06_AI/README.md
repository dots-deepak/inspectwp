# InspectWP - AI Documentation

**Project:** InspectWP  
**Document:** AI Documentation Overview  
**Folder:** `docs/06_AI`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder defines the AI layer of InspectWP: what it does, what it is forbidden from doing, how it is implemented, and how it is kept honest.

The single most important sentence in this folder is one already written elsewhere. `../01_ARCHITECTURE/ARCHITECTURE.md` §4 states it plainly:

> AI never performs detection.

`../00_OVERVIEW/01_PRD.md` §7 says the same thing twice: *AI should never determine whether an issue exists. AI only explains verified findings.* And `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9 lists what the AI Layer must not do — detect vulnerabilities, modify findings.

InspectWP is not an AI security scanner. It is a deterministic, rule-based, evidence-driven scanner with an AI layer bolted to its *output* for the purpose of making that output easier to read. The scanner produces findings; the Knowledge Base explains what they mean; the AI restates that explanation in plain language and helps prioritize it. Remove the AI entirely and the product still works — every finding, every score, every report remains complete and correct.

That property is not an accident of implementation. It is the design, and every document in this folder exists to keep it true.

---

# 2. AI Philosophy

## 2.1 The Pipeline Is One-Directional

```
                    Website
                       │
                       ▼
           Scanner  ·  deterministic
                       │
                       ▼
                   Evidence
                       │
                       ▼
              Knowledge Base  ·  versioned
                       │
                       ▼
              ┌─────────────────┐
              │       AI        │  ◄── reads only
              │   assistive     │
              └─────────────────┘
                       │
                       ▼
                    Reports
```

Data flows one way. The AI reads findings, evidence, and Knowledge Base articles. It writes only its own output, into fields that carry no detection weight.

There is no arrow from AI back to Evidence, to Findings, or to the Scanner. `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §8 draws the same diagram and closes it with the same rule.

## 2.2 What the AI May Do

| Capability | Phase | Source |
|------------|:-----:|--------|
| Explain a finding in plain language | 1 | `../00_OVERVIEW/02_ROADMAP.md` Phase 1 |
| Summarize remediation | 1 | Same |
| Generate a report executive summary | 1 | Same |
| Explain a security score | 1 | Same |
| Describe business impact | 1 | `../03_DATABASE/finding_instances.md` §12 |
| Suggest a remediation order | 1 | Same |
| Group related findings | 1 | `../03_DATABASE/knowledge_base.md` §9 |
| Narrate a risk summary | 1 | `../03_DATABASE/reports.md` §10 |

## 2.3 What the AI May Never Do

| Forbidden | Enforced By |
|-----------|-------------|
| Determine whether an issue exists | `../00_OVERVIEW/01_PRD.md` §7 |
| Create a finding | `../03_DATABASE/finding_instances.md` §12 |
| Modify a finding's evidence | Same |
| Change a severity | Same |
| Change a rule identifier | Same |
| Change a Knowledge Base reference | Same |
| Alter a security score | `../03_DATABASE/reports.md` §10 |
| Invent remediation contradicting the Knowledge Base | `../03_DATABASE/knowledge_base.md` §9 |
| Invent a CVE, a vulnerability, or a scanner result | `HALLUCINATION_PREVENTION.md` §4 |
| Block a scan or a report from completing | `../04_API/RATE_LIMITING.md` §9.2 |

## 2.4 Why the Boundary Is Absolute

Three reasons, in order of importance.

**Trust.** `../00_OVERVIEW/00_PROJECT_VISION.md` §4 commits InspectWP to never exaggerating findings, to backing every issue with evidence collected during the scan, and to not reporting an unverifiable finding as confirmed. A language model cannot satisfy that. It produces plausible text, and plausible-but-wrong is the exact failure mode a security product cannot tolerate.

**Reproducibility.** `ADR-010` makes completed scans immutable and `../03_DATABASE/scan_sessions.md` §22 requires every assessment to be reproducible from its Scan Artifact. A non-deterministic component in the detection path would make reproducibility impossible — the same scan would produce different findings on re-execution.

**Liability.** InspectWP tells customers their website has a critical exposure. If that claim originated from a model rather than from an observed HTTP response, the product has no defensible basis for it.

## 2.5 Degradation Is the Design

Because AI is assistive, its absence is not a failure state.

`../04_API/RATE_LIMITING.md` §9.2 makes this explicit: exceeding the AI limit never blocks a scan or a report, and a report generated without an AI narrative is still complete and correct. `../04_API/scans.md` §12.4 returns `available: false` with a status rather than an error, and `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1 omits the section silently rather than surfacing an alarm.

Every AI call in this system is written on the assumption that it may fail, and every consumer of AI output is written to work without it.

---

# 3. Design Principles

## 3.1 Grounded, Never Generative About Facts

The model is given findings, evidence, and Knowledge Base content, and asked to restate them. It is never asked what is wrong with a website, whether a header is missing, or how severe an issue is — those answers already exist and are authoritative.

`HALLUCINATION_PREVENTION.md` specifies the grounding contract and the validation that enforces it.

## 3.2 Provider-Agnostic

`ADR-015` mandates an abstraction layer to avoid vendor lock-in, with Ollama in development and provider abstraction in production.

No application code imports a provider SDK. Everything goes through one interface, specified in `PROVIDERS.md`.

## 3.3 The Knowledge Base Is Authoritative

`../03_DATABASE/knowledge_base.md` §9 makes the Knowledge Base the primary source of truth for AI-generated content and forbids AI from inventing remediation that contradicts it.

`KNOWLEDGE_BASE_USAGE.md` specifies how articles are retrieved at their pinned version, injected as context, and cited in output.

## 3.4 Structured Output, Validated

Every AI response conforms to a declared schema and is validated before it is stored or displayed. An unparseable or non-conforming response is discarded, not shown.

`PROMPTS.md` §8 and `HALLUCINATION_PREVENTION.md` §6 specify the mechanism.

## 3.5 Asynchronous and Out of the Critical Path

AI generation runs in Celery workers, per `ADR-016`. No API request waits on a model.

`../04_API/API_GUIDELINES.md` §19 forbids any endpoint from performing a synchronous AI call, and `AI_ARCHITECTURE.md` §5 specifies the job flow.

## 3.6 Cached Aggressively

AI output for an immutable input is itself immutable. A finding's explanation depends on the rule, the Knowledge Base version, and the evidence shape — none of which change after detection.

`CACHING.md` specifies the strategy, which is what makes the cost model in `COST_OPTIMIZATION.md` viable.

## 3.7 Privacy by Redaction

Evidence can contain credentials. `../04_API/findings.md` §6.5 redacts secret-shaped values before evidence is ever returned by the API, and the AI layer applies a second redaction pass before anything is sent to a provider.

`PRIVACY.md` specifies what is sent, what is stripped, and what never leaves the platform.

## 3.8 Cost Is a First-Class Constraint

A commercial provider charges per token. A platform generating explanations for every finding on every scan across every customer has a cost curve that must be designed rather than discovered.

`TOKEN_MANAGEMENT.md`, `MODEL_SELECTION.md`, and `COST_OPTIMIZATION.md` treat this as an engineering requirement.

---

# 4. Folder Structure

```
docs/06_AI/

├── README.md                        ← this document
│
│   ── Architecture ──
├── AI_ARCHITECTURE.md
├── PROVIDERS.md
├── MODEL_SELECTION.md
│
│   ── Input ──
├── CONTEXT_ENGINE.md
├── KNOWLEDGE_BASE_USAGE.md
├── PROMPTS.md
├── TOKEN_MANAGEMENT.md
│
│   ── Output ──
├── AI_SUMMARIES.md
├── REPORT_GENERATION.md
├── RISK_PRIORITIZATION.md
│
│   ── Constraints ──
├── HALLUCINATION_PREVENTION.md
├── PRIVACY.md
│
│   ── Operations ──
├── CACHING.md
├── COST_OPTIMIZATION.md
│
└── FUTURE_AGENTS.md
```

---

# 5. Document Index

| Document | Defines |
|----------|---------|
| `AI_ARCHITECTURE.md` | The AI pipeline, services, prompt and context flow, error handling, retry, streaming, response validation, and the enforced AI boundaries |
| `PROVIDERS.md` | The provider interface, the five supported providers, configuration, failover, and selection |
| `PROMPTS.md` | Prompt architecture, templates, versioning, variables, system and user prompts, output formatting, and validation |
| `CONTEXT_ENGINE.md` | How finding, Knowledge Base, website, scan, and report context is assembled, compressed, and bounded |
| `KNOWLEDGE_BASE_USAGE.md` | Article retrieval at pinned versions, context injection, citation, AI constraints, and immutable references |
| `REPORT_GENERATION.md` | The AI report flow, executive and technical and business summaries, recommendation ordering, and multi-format output |
| `AI_SUMMARIES.md` | The summary catalog: website, scan, executive, risk, trend, and daily |
| `RISK_PRIORITIZATION.md` | The deterministic priority algorithm and the AI's explanatory role in it |
| `TOKEN_MANAGEMENT.md` | Token counting, chunking, truncation, compression, large-context handling, and cost awareness |
| `MODEL_SELECTION.md` | Model comparison, routing, latency, cost, accuracy, and offline models |
| `COST_OPTIMIZATION.md` | Caching, prompt and context reuse, batching, token reduction, and cost monitoring |
| `CACHING.md` | Redis cache layers, response and prompt and context caching, invalidation, and expiry |
| `HALLUCINATION_PREVENTION.md` | Grounding, validation, structured output, confidence, source attribution, and guardrails |
| `PRIVACY.md` | What is sent to providers, redaction, secrets, personal data, self-hosting, and compliance |
| `FUTURE_AGENTS.md` | Phase 2 through Phase 4 AI capabilities, clearly separated from Phase 1 |

---

# 6. Reading Order

```
1.  AI_ARCHITECTURE.md          ← the pipeline everything else fits into
        │
2.  HALLUCINATION_PREVENTION.md ← the constraints that shape every design below
        │
3.  PROVIDERS.md
4.  MODEL_SELECTION.md          ← where inference happens
        │
5.  KNOWLEDGE_BASE_USAGE.md
6.  CONTEXT_ENGINE.md
7.  PROMPTS.md                  ← what goes in
8.  TOKEN_MANAGEMENT.md
        │
9.  AI_SUMMARIES.md
10. RISK_PRIORITIZATION.md
11. REPORT_GENERATION.md        ← what comes out
        │
12. CACHING.md
13. COST_OPTIMIZATION.md        ← how it stays affordable
        │
14. PRIVACY.md                  ← what must never leave
        │
15. FUTURE_AGENTS.md            ← what comes later
```

`HALLUCINATION_PREVENTION.md` is second rather than last on purpose. Its constraints are not a review step applied to a finished design — they determine the prompt structure, the context contents, the output schemas, and the validation pipeline. Reading it after those documents would present its rules as restrictions rather than as the reason those documents look the way they do.

---

# 7. Where the AI Layer Sits

```
        ┌──────────────────────────────────────────────┐
        │              Scanner Layer                   │
        │   Rule Engine · Evidence Collection          │
        │   Deterministic · Passive · Versioned         │
        └──────────────────────────────────────────────┘
                            │
                            │  Findings + Evidence + Scan Artifact
                            ▼
        ┌──────────────────────────────────────────────┐
        │            Knowledge Base Layer              │
        │   Versioned security guidance                 │
        └──────────────────────────────────────────────┘
                            │
                            │  Article at pinned version
                            ▼
        ┌──────────────────────────────────────────────┐
        │                 AI Layer                     │
        │                                              │
        │   Context Engine    assembles input          │
        │   Prompt Registry   versioned templates      │
        │   Provider Layer    abstraction over models   │
        │   Validator         schema + grounding        │
        │   Cache             Redis                    │
        └──────────────────────────────────────────────┘
                            │
                            │  Validated, attributed narrative
                            ▼
        ┌──────────────────────────────────────────────┐
        │        Report Layer  ·  API  ·  Frontend      │
        └──────────────────────────────────────────────┘
```

The AI Layer sits between the Knowledge Base and the presentation layers. It has no upstream write path, which is the structural expression of §2.1.

## 7.1 Backend Placement

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §7 places the AI layer at `backend/app/ai/`:

```
backend/app/ai/
├── providers/           provider implementations
│   ├── base.py          the interface
│   ├── ollama.py
│   ├── openai.py
│   ├── anthropic.py
│   ├── azure_openai.py
│   └── gemini.py
├── prompts/             versioned templates
├── context/             context builders
├── validators/          schema and grounding validation
├── services/            orchestration per capability
├── cache.py
├── tokens.py
├── router.py            model selection
└── redaction.py
```

## 7.2 Layer Rules

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9 and §10 apply without exception:

```
Allowed

Service Layer  →  AI Layer  →  Provider

AI Layer  →  Knowledge Base Layer   (read)
AI Layer  →  Repository Layer       (read findings, write AI output only)


Forbidden

AI Layer  →  Scanner Layer
AI Layer  →  writing findings, evidence, severity, or scores
Scanner Layer  →  AI Layer
API Layer  →  Provider   (synchronous)
```

The last two matter most. A scanner that consulted a model would make detection non-deterministic; an API route that called a provider synchronously would make a 300 ms budget dependent on an external service that can take ten seconds.

---

# 8. Phase 1 Capabilities

`../00_OVERVIEW/02_ROADMAP.md` Phase 1 lists four AI features. Each maps to a surface already specified in the API contract.

| Capability | Output | API Surface |
|------------|--------|-------------|
| AI Issue Explanation | Plain-language explanation, priority rationale | `../04_API/findings.md` §7.3 `ai_explanation` |
| AI Remediation Summary | Condensed remediation narrative | Same |
| AI Report Summary | Executive summary, risk narrative, recommended priorities | `../04_API/scans.md` §12.3 `ai_summary` |
| AI Security Score Explanation | Why the score is what it is | Same, within the risk narrative |

Nothing else is generated in Phase 1. Chat, agents, autonomous remediation, and rule generation are Phase 2 and later, and `FUTURE_AGENTS.md` keeps them clearly separated.

---

# 9. Related Documentation

| Document | Constraint It Imposes |
|----------|-----------------------|
| `../00_OVERVIEW/00_PROJECT_VISION.md` | Trust, accuracy, no exaggeration, AI-assisted guidance with a deterministic engine |
| `../00_OVERVIEW/01_PRD.md` | AI never determines whether an issue exists; only explains verified findings |
| `../00_OVERVIEW/02_ROADMAP.md` | Which AI capabilities belong to which phase |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | AI Layer responsibilities; AI never performs detection |
| `../01_ARCHITECTURE/SYSTEM_DESIGN.md` | The AI workflow diagram |
| `../01_ARCHITECTURE/DECISIONS.md` | `ADR-015` provider abstraction, `ADR-016` background processing, `ADR-010` immutability |
| `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` | Layer boundaries, forbidden dependencies, folder placement |
| `../02_SCANNER/RULE_ENGINE.md` | Deterministic rules; the AI has no role in execution |
| `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` | The Knowledge Base as structured AI context |
| `../03_DATABASE/knowledge_base.md` | The Knowledge Base is authoritative; AI must not contradict it |
| `../03_DATABASE/finding_instances.md` | AI output is supplemental and may not modify detection data |
| `../03_DATABASE/scan_sessions.md` | AI outputs derive from the Scan Artifact |
| `../03_DATABASE/reports.md` | AI may not alter findings, evidence, severity, or score |
| `../04_API/scans.md`, `findings.md`, `reports.md` | The exact shape of AI output on the wire |
| `../04_API/RATE_LIMITING.md` | AI limits, and that AI failure never blocks a scan or report |
| `../04_API/ERROR_HANDLING.md` | The `ai` error category and its graceful-degradation rule |
| `../05_FRONTEND/FINDINGS_PAGE.md`, `REPORT_PAGE.md` | How AI output is presented, marked, and attributed |
| `../07_REPORTS/` | Where AI narrative appears in a report |
| `../08_SECURITY/` | Secret handling and data protection |

---

# 10. Change Management

```
Proposed AI change
        │
        ▼
Does it affect detection in any way?
        │
        ├── yes ──►  REJECT
        │            The boundary is not negotiable
        │
        └── no
             │
             ▼
Does it send new data to a provider?
        │
        ├── yes ──►  PRIVACY.md review required
        │
        └── no
             │
             ▼
Update the relevant 06_AI document
        │
        ▼
Version the prompt if the prompt changed
        │
        ▼
Update output schema and validators
        │
        ▼
Grounding tests pass
        │
        ▼
Cost impact assessed
        │
        ▼
Release
```

The first branch is the one that matters. A proposal that would let the AI influence detection is rejected regardless of how attractive the capability is, because `../00_OVERVIEW/01_PRD.md` §7 and `../01_ARCHITECTURE/ARCHITECTURE.md` §4 are not implementation details — they are what makes the product's claims defensible.

---

# 11. Summary

The `06_AI` folder specifies an AI layer that reads and never writes anything the product's correctness depends on.

InspectWP is a deterministic, rule-based scanner. The scanner detects, evidence proves, the Knowledge Base explains, and the AI restates that explanation in plain language and helps prioritize it. The pipeline is one-directional — there is no arrow from AI back to findings, evidence, or the scanner — and that is a structural property enforced by layer rules rather than a convention maintained by discipline.

The boundary is absolute for three reasons. Trust, because `../00_OVERVIEW/00_PROJECT_VISION.md` §4 forbids exaggeration and requires every finding to rest on collected evidence, and a language model produces plausible text rather than verified observation. Reproducibility, because `ADR-010` makes scans immutable and a non-deterministic detection component would make re-execution produce different results. And liability, because a product that tells a customer their credentials are exposed needs an observed HTTP response behind that claim, not a generated sentence.

Because the AI is assistive, its absence degrades presentation rather than correctness. `../04_API/RATE_LIMITING.md` §9.2 makes AI failure incapable of blocking a scan or a report, and every consumer of AI output in this system is written to work without it. That is the clearest test of whether the architecture is right: switch the AI layer off, and InspectWP remains a complete, accurate, evidence-based WordPress security auditing platform — just a less readable one.

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Documentation Overview |
