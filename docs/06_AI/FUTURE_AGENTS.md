# InspectWP - Future AI Agents

**Project:** InspectWP  
**Document:** Future AI Capabilities  
**Version:** 1.0  
**Status:** Approved — Forward-Looking Design  
**Owner:** AI & Product Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document describes AI capabilities planned for Phase 2 and beyond, and separates them clearly from what Phase 1 implements.

**Nothing in sections 4 through 8 is built.** They are design commitments recorded so that the Phase 1 architecture does not require reshaping when they arrive, and so that a reader cannot mistake a roadmap item for a shipped feature.

`../00_OVERVIEW/02_ROADMAP.md` places AI capability across four phases, and the trajectory is toward more autonomy. The purpose of writing this now is to establish which architectural boundaries move and which do not — because the answer to the second question is: the one in `README.md` §2.3 never moves. Detection stays deterministic in every phase, including Phase 5.

---

# 2. Scope

## In Scope

- What Phase 1 implements, restated for contrast
- Phase 2 capabilities
- Phase 3 capabilities
- Phase 4 capabilities
- Phase 5 capabilities
- The boundaries that hold across every phase
- What each phase requires from the Phase 1 architecture

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Phase 1 implementation | Every other document in this folder |
| Product phase definitions | `../00_OVERVIEW/02_ROADMAP.md` |
| Phase ordering decisions | `ADR-020` |

---

# 3. Phase 1 — What Exists

For contrast. `AI_SUMMARIES.md` §3 is the authoritative catalog.

| Capability | Autonomy |
|------------|----------|
| Finding explanation | Restates supplied guidance |
| Priority rationale | Explains a supplied ranking |
| Executive summary | Summarizes supplied findings |
| Risk narrative | Orders and relates supplied findings |
| Recommended priorities | Phrases a supplied ranking |
| Score explanation | Explains supplied category weights |
| Finding grouping | Names groups over supplied relationships |
| Business impact narrative | Restates supplied impact fields |
| Verification narrative | Describes supplied comparison groups |

Every Phase 1 capability is **restatement or summarization of data it was given**. None makes a decision, initiates an action, holds state across calls, or produces output the user acts on without reading the underlying finding.

That is the baseline the later phases depart from, and §9 records what must remain true as they do.

---

# 4. Phase 2 — Assistive

`../00_OVERVIEW/02_ROADMAP.md` Phase 2 lists AI Prioritization, AI Security Recommendations, and AI Trend Analysis.

## 4.1 Remediation Assistant

**What it is.** A capability that turns a scan's findings into a sequenced work plan with grouped tasks, effort estimates, and dependency ordering.

**What it adds over Phase 1.** `AI_SUMMARIES.md` §6 groups findings and `REPORT_GENERATION.md` §7.3 renders a suggested sequence. The assistant extends this to dependency awareness — recognizing that HSTS should not be enabled with `includeSubDomains` before every subdomain supports HTTPS, which `../04_API/knowledge_base.md` §7.3 records as a common mistake.

**What it does not do.** Apply a fix, generate configuration, or verify a fix. `RISK_PRIORITIZATION.md` §5 still computes the ranking.

**Architectural requirement.** Dependency relationships between rules, stored on Security Checks. `../03_DATABASE/security_checks.md` §21 places rule dependencies in Phase 3, so this capability either waits or derives dependencies from `related_checks`.

## 4.2 Security Advisor

**What it is.** A capability that answers a bounded set of questions about a specific scan: which finding to fix first, what a category means, why a score changed.

**What it adds.** A question-answering surface over data the user already has, without the open-ended conversation of Phase 5.

**What it does not do.** Answer questions outside the supplied scan, retrieve external information, or hold conversation state.

**Architectural requirement.** A question-classification step routing to a bounded set of templates. `PROMPTS.md` §3.3's registry supports this; the question classifier is new.

**Why it is bounded rather than conversational.** An open-ended assistant cannot be grounding-validated the way `HALLUCINATION_PREVENTION.md` §6 validates a document, because the space of possible claims is unbounded. A fixed question set has a fixed set of grounding checks.

## 4.3 Trend Analysis

**What it is.** Narrative over a website's score and finding trajectory across scans.

**What it adds.** `AI_SUMMARIES.md` §10.2 specifies the schema. It requires time-series context the Phase 1 Context Engine does not build.

**What it does not do.** Predict. `RISK_PRIORITIZATION.md` §8.1 keeps trend calculation deterministic, and the AI narrates a computed trajectory.

**Architectural requirement.** A `TrendContextBuilder` reading across scan sessions. `CONTEXT_ENGINE.md` §3.3's source declaration extends naturally.

## 4.4 Portfolio Summary

**What it is.** A summary across every website in a project.

**What it adds.** `AI_SUMMARIES.md` §10.3 notes this is the most valuable of the deferred summaries for the agency audience in `../00_OVERVIEW/01_PRD.md` §5.

**Architectural requirement.** Hierarchical composition rather than chunking. `TOKEN_MANAGEMENT.md` §7.4 specifies the approach: per-website summaries already exist and are cached, so a portfolio summary takes those as input rather than the underlying findings.

That keeps each call grounded in a complete input and avoids the merge step that `TOKEN_MANAGEMENT.md` §7.2 rejects. It also requires a `large` model class, which `MODEL_SELECTION.md` §3.4 defines but does not use in Phase 1.

## 4.5 Notification Summaries

**What it is.** Daily and weekly digests.

**Architectural requirement.** The notification subsystem. `../04_API/profile.md` §3.2 stores the preferences in Phase 1 and delivers in Phase 2, and `AI_SUMMARIES.md` §10.4 notes the dependency.

## 4.6 What Phase 2 Does Not Change

| Unchanged | Reason |
|-----------|--------|
| Detection remains deterministic | `README.md` §2.3 |
| AI writes no detection data | `AI_ARCHITECTURE.md` §13 |
| Priority ranking remains computed | `RISK_PRIORITIZATION.md` §9.4 |
| Grounding validation remains mandatory | `HALLUCINATION_PREVENTION.md` §6 |
| Knowledge Base remains authoritative | `KNOWLEDGE_BASE_USAGE.md` §7.1 |
| Privacy tiers remain enforced | `PRIVACY.md` §8 |

---

# 5. Phase 3 — Analytical

`../00_OVERVIEW/02_ROADMAP.md` Phase 3 covers the Enterprise Platform: organizations, compliance, advanced analytics.

## 5.1 Continuous Monitoring Assistant

**What it is.** Narrative over scheduled scan results, surfacing what changed without a user asking.

**What it adds.** Phase 2 scheduled scans (`../04_API/websites.md` §16) produce a stream of results, and this capability summarizes the stream rather than individual scans.

**What it does not do.** Decide to scan, adjust scan frequency, or take remediation action.

**Architectural requirement.** Cross-scan context and a change-significance threshold — the analogue of `RISK_PRIORITIZATION.md` §8.3's ±2 point stable band, applied to deciding what is worth mentioning.

## 5.2 Risk Analyst

**What it is.** Narrative over risk trends across a portfolio, with benchmarking against aggregate platform data.

**What it adds.** Comparative context — whether a customer's posture is typical for their infrastructure profile.

**What it requires beyond architecture.** Aggregate statistics computed across tenants. `PRIVACY.md` §4.6 already discusses aggregation risk in prompts; producing cross-tenant benchmarks raises it directly and requires a documented aggregation model with differential-privacy-style protections. That is a prerequisite, not an implementation detail.

**What it does not do.** Predict future risk. Prediction is Phase 5, and §7.2 explains why it is last.

## 5.3 Compliance Assistant

**What it is.** Narrative mapping findings to compliance framework requirements.

**What it adds.** `../03_DATABASE/knowledge_base.md` §10 maps articles to PCI DSS, ISO 27001, NIST, and OWASP ASVS, and Phase 3 introduces compliance reporting.

**Why it is not Phase 1.** `KNOWLEDGE_BASE_USAGE.md` §5.2 withholds `compliance_mappings` from Phase 1 AI context, and `REPORT_GENERATION.md` §6.3 states the reason: an executive reading a fabricated claim that a finding constitutes a regulatory breach will escalate on false information, which `HALLUCINATION_PREVENTION.md` §3.1 classifies as the most damaging possible output.

**Architectural requirement.** Compliance claims need a stronger grounding gate than narrative claims — a mapping asserted in output must trace to a specific framework reference in a specific article version, checked exactly rather than by substring presence.

## 5.4 Per-Tenant Privacy Tiers

**What it is.** Different tenants in one deployment operating at different privacy tiers.

**Why it is deferred.** `PRIVACY.md` §8.2 explains: cache keys are tenant-independent, so content generated commercially for one tenant could be served to another whose tier forbade it.

**Architectural requirement.** Tier-scoped cache namespaces. `CACHING.md` §4.1 keys would gain a tier component, which fragments the cache and materially changes the cost model in `COST_OPTIMIZATION.md` §4.3.

This is the clearest example of a future capability with a real cost, recorded honestly rather than assumed free.

---

# 6. Phase 4 — Correlative

`../00_OVERVIEW/02_ROADMAP.md` Phase 4 covers deep scanning, threat intelligence, and automation.

## 6.1 Root Cause Analysis

**What it is.** Identifying a common underlying cause across several findings.

**What it adds.** `../03_DATABASE/finding_instances.md` §18 places AI root cause analysis in Phase 4. Where Phase 1 grouping names categories, this proposes a cause — a misconfigured reverse proxy explaining three header findings and a banner disclosure.

**What it does not do.** Assert the cause as fact. Output is framed as a hypothesis with the findings supporting it, and `HALLUCINATION_PREVENTION.md` §6 would need a gate ensuring every cited finding was supplied.

## 6.2 Threat Intelligence Correlation

**What it is.** Relating findings to known vulnerabilities and advisories.

**What it changes fundamentally.** `HALLUCINATION_PREVENTION.md` §4.4 rejects **any** CVE identifier in Phase 1 output, because Phase 1 has no CVE data and any identifier is fabricated by definition. That check is unconditional and mechanically decisive.

Phase 4 introduces CVE data through the threat intelligence feed in `../00_OVERVIEW/02_ROADMAP.md`, and the check must change from "reject all CVEs" to "reject CVEs not supplied in context". That is a materially weaker guarantee, and it is the single largest reduction in grounding strength across all four phases.

**What it requires.** A CVE reference must be verifiable against the supplied threat intelligence record, and the interface must distinguish a correlated CVE from an asserted one. `../05_FRONTEND/FINDINGS_PAGE.md` §9's marking conventions would extend to identifier-level attribution.

## 6.3 Workflow Automation

**What it is.** AI-triggered actions — opening a ticket, notifying a channel, scheduling a verification scan.

**What it does not do.** Change a website. `ADR-006` restricts InspectWP to passive analysis, and no phase changes that.

**Architectural requirement.** An action authorization layer. Every automated action needs an explicit user grant, an audit record naming the AI as actor, and a bounded action vocabulary. `../03_DATABASE/finding_instances.md` §16 already records finding lifecycle events with an actor.

**The boundary that must hold.** An automated action must never transition a finding to `resolved`. `../04_API/findings.md` §8.5 makes resolution reachable only through a Verification Scan, and that is the product's central commitment — a finding cannot be reported as fixed without evidence that it was fixed. An agent that could mark findings resolved would break it more thoroughly than any hallucination.

## 6.4 AI-Assisted Rule Authoring

**What it is.** AI drafting a Security Check manifest and detector.

**Where it appears.** `../03_DATABASE/security_checks.md` §21 lists AI-generated detection rules in Phase 4.

**The critical constraint.** A drafted rule is a **draft**. `../04_API/knowledge_base.md` §10.1 forbids rule creation through the API at all, `../03_DATABASE/security_checks.md` §14 makes `manifest.yaml` the source of truth, and `../02_SCANNER/RULE_ENGINE.md` §25 requires a human development checklist before any rule merges.

An AI-drafted rule enters at `status: draft` and passes every gate a human-authored rule does. It does not execute in a production scan until it has. This keeps the detection layer deterministic and reviewed even when its authoring is assisted.

## 6.5 AI-Assisted Knowledge Base Authoring

**What it is.** AI drafting a Knowledge Base article.

**Where it appears.** `../03_DATABASE/knowledge_base.md` §16 places it in Phase 4.

**The critical constraint.** `../04_API/knowledge_base.md` §10.3 requires a reviewer distinct from the publisher, and a drafted article enters at `status: draft` and follows the same workflow.

The reasoning in that document is directly relevant: a change here reaches every customer at once, which is a materially larger blast radius than any tenant-scoped action. An unreviewed AI-drafted article would put unverified remediation advice in front of every user with that finding.

---

# 7. Phase 5 — Conversational and Predictive

`../00_OVERVIEW/02_ROADMAP.md` Phase 5 covers the AI Security Platform.

## 7.1 AI Security Assistant

**What it is.** An interactive chat interface for security questions, guided remediation, and report explanation.

**What changes architecturally.** More than any other future capability.

| Aspect | Phase 1 | Conversational |
|--------|---------|----------------|
| Validation | Complete document against complete context | Per turn |
| Streaming | Not used | Required |
| State | Stateless | Conversation history |
| Context | Fixed per capability | Grows across turns |
| Grounding | Every claim traces to a supplied field | Every claim traces to the session's grounding set |
| Cost | Bounded per scan | Unbounded per session |

**Why streaming forces a different validation model.** `AI_ARCHITECTURE.md` §12.1 explains that streaming is incompatible with document-level validation: a partially streamed response cannot be validated, and displaying text that might subsequently be discarded is worse than waiting.

Conversational validation must therefore be per turn, with a turn committed only after it passes — which means the user sees a turn stream and then, rarely, sees it withdrawn. That is a genuine user-experience cost and the reason `AI_ARCHITECTURE.md` §12.3 documents streaming as a future contract change rather than a Phase 1 option.

**Cost is unbounded per session.** `COST_OPTIMIZATION.md` treats per-scan cost as the metric because Phase 1 cost is bounded by scan count. A conversation has no such bound, and Phase 5 requires per-session token budgets and plan-based conversation limits that do not exist today.

**What must not change.** The assistant answers questions about findings the scanner produced. It does not assess a website, form its own security opinion, or answer "is my site secure" — `HALLUCINATION_PREVENTION.md` §6.7 rejects security assurance, and that check must survive into a conversational context where it is far harder to enforce.

## 7.2 Risk Prediction

**What it is.** Forecasting future security posture.

**Why it is last.** Every other capability in this document restates, summarizes, relates, or correlates data the platform holds. Prediction produces a claim about something that has not happened, which cannot be grounded in supplied fields by construction.

`HALLUCINATION_PREVENTION.md` §4.1's grounding contract — every factual claim traces to a supplied field — does not apply to a prediction, because there is no field to trace to. A different validation model is required, and its shape is not obvious.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's prohibition on exaggeration also bears on it: a predicted risk stated with more confidence than a statistical model supports is exaggeration in a form the current checks would not catch.

## 7.3 Configuration Generation

**What it is.** AI generating server configuration for a specific environment.

**Why it is Phase 5 rather than Phase 1.** `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §5 already supplies hosting-specific configuration for eleven environments, reviewed and cited. `KNOWLEDGE_BASE_USAGE.md` §5.2 withholds it from AI context precisely so the AI cannot restate or alter it.

Generated configuration would be applied to a production website. `HALLUCINATION_PREVENTION.md` §6.8 rejects directives absent from the Knowledge Base for this reason: a generated Nginx block that partially works is worse than the reviewed one, and a user who applies it and sees the finding persist has followed the product's own advice to a wrong outcome.

Phase 5 could support it only with a validation model that verifies generated configuration against the reviewed article — which is close to a proof obligation rather than a text check.

## 7.4 Multi-Agent Collaboration

**What it is.** Several specialized agents cooperating on a task.

**The architectural concern.** Grounding is verifiable when one call has one context and one output. A pipeline where agent A's output becomes agent B's context creates derived grounding: B's claims trace to A's output, which traces to real data, but B cannot verify A's fidelity.

Phase 1 rejects this at a smaller scale. `TOKEN_MANAGEMENT.md` §7.2 declines chunking because merging partial results introduces an ungrounded synthesis step, and multi-agent composition is the same problem generalized.

If it is adopted, every inter-agent handoff needs the same validation as a user-facing output, which means the cost is at least the number of agents rather than one call.

---

# 8. Boundaries That Hold Across Every Phase

These do not change, in any phase, for any capability.

| Boundary | Source |
|----------|--------|
| Detection is deterministic and rule-based | `../01_ARCHITECTURE/ARCHITECTURE.md` §4, `README.md` §2.3 |
| AI never creates, modifies, or deletes a finding | `../03_DATABASE/finding_instances.md` §12 |
| AI never alters evidence, severity, CVSS, or a score | Same, and `../03_DATABASE/reports.md` §10 |
| AI never determines whether an issue exists | `../00_OVERVIEW/01_PRD.md` §7 |
| Resolution requires a Verification Scan | `../04_API/findings.md` §8.5 |
| Scanning remains passive | `ADR-006` |
| Secrets are never sent to any provider | `PRIVACY.md` §3.2 |
| Privacy tier ceilings are never exceeded | `PRIVACY.md` §8 |
| Every output is validated before display | `AI_ARCHITECTURE.md` §9 |
| The Knowledge Base remains authoritative | `../03_DATABASE/knowledge_base.md` §9 |
| Rules and articles require human review before production | `../02_SCANNER/RULE_ENGINE.md` §25, `../04_API/knowledge_base.md` §10.3 |
| AI failure never blocks a scan or report | `../04_API/RATE_LIMITING.md` §9.2 |
| AI content is marked and attributed | `../05_FRONTEND/REPORT_PAGE.md` §8.2 |

## 8.1 The Resolution Boundary Is the Most Load-Bearing

Of everything in the table, the requirement that resolution comes only from a Verification Scan is the one most likely to be argued against as autonomy increases.

A Phase 4 workflow agent that opens a ticket, watches a deployment, and observes the fix would seem well-placed to mark the finding resolved. It must not, because `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires evidence for every claim, and the only evidence that a finding is fixed is a scan that no longer detects it.

An agent marking findings resolved would make the security score, the dashboard, every project summary, and every report reflect claims rather than observations — which is precisely the failure the whole architecture is built to prevent, arriving through the door of convenience rather than through hallucination.

## 8.2 The Phase 4 CVE Change Is the Largest Grounding Reduction

§6.2 notes it, and it is worth isolating.

Phase 1's CVE check is unconditional: any CVE identifier is fabricated, so a regular expression is decisive. Phase 4 weakens it to "not supplied in context", which requires the supplied set to be correct and the check to compare rather than reject.

That is the one place across four phases where a grounding guarantee becomes materially weaker rather than merely broader. It should be recognized as a cost of the threat intelligence capability and reviewed as such when Phase 4 is planned.

---

# 9. Phase Comparison

| Dimension | Phase 1 | Phase 2 | Phase 3 | Phase 4 | Phase 5 |
|-----------|---------|---------|---------|---------|---------|
| Autonomy | Restates | Assists | Analyses | Correlates | Converses |
| State | None | None | Cross-scan | Cross-scan | Session |
| Validation | Document | Document | Document | Document + mapping | Per turn |
| Streaming | No | No | No | No | Yes |
| Cost bound | Per scan | Per scan | Per period | Per period | Per session |
| Model class | small, standard | + large | large | large | large |
| Writes detection data | Never | Never | Never | Never | Never |
| Initiates action | Never | Never | Never | Bounded, granted | Bounded, granted |
| Detection deterministic | Yes | Yes | Yes | Yes | Yes |

The last two rows are the point of the table.

---

# 10. What Phase 1 Got Right for Later Phases

| Decision | Enables |
|----------|---------|
| Provider abstraction — `ADR-015` | Any model, any phase, without refactoring |
| Prompt registry with versioning | New capabilities are new templates |
| Declared context sources | New builders extend the pattern |
| `large` class defined but unused | Portfolio and conversational work has a home |
| `stream()` on the provider interface | Phase 5 needs no provider reshaping |
| Structured output with schemas | New capabilities declare a schema |
| Grounding gates as independent checks | New checks are added, not retrofitted |
| Privacy tiers as a provider property | Per-tenant tiers extend a concept, not invent one |
| Content-derived cache keys | New capabilities inherit caching |
| AI output separate from detection fields | Every phase writes to the same safe place |

## 10.1 Two Things Were Deliberately Not Built

`AI_ARCHITECTURE.md` §12.2 declares `stream()` on the provider interface and does not use it. `MODEL_SELECTION.md` §3.4 defines the `large` class and routes nothing to it.

Both are cheap to declare and expensive to retrofit. Declaring them costs a line of interface and a table row; retrofitting streaming into a provider layer designed without it, or adding a class to a routing algorithm that assumed two, would touch every provider and every routing rule.

## 10.2 One Thing Will Need Rework

Per-tenant privacy tiers (§5.4) require tier-scoped cache namespaces, which fragments the cache and changes the cost model.

`PRIVACY.md` §8.2 records the coupling honestly rather than claiming the design accommodates it freely. Recognizing a future cost is more useful than asserting there is none.

---

# 11. Rules for Future Capabilities

| Rule | Rationale |
|------|-----------|
| Detection stays deterministic in every phase | The product's claims rest on it |
| AI never writes detection data, in any phase | `AI_ARCHITECTURE.md` §13 |
| Resolution always requires a Verification Scan | Claims are not observations |
| Scanning stays passive | `ADR-006` |
| Every output is validated before display | Including conversational turns |
| Drafted rules and articles enter as drafts | Human review before production |
| Secrets are never sent, in any phase | `PRIVACY.md` §3.2 |
| Tier ceilings are never exceeded | Including by new capabilities |
| A capability that cannot be grounded is deferred | Prediction is last for this reason |
| Inter-agent handoffs need their own validation | Derived grounding is not grounding |
| Grounding reductions are recognized as costs | The Phase 4 CVE change is the example |
| Extension points are declared early, not retrofitted | Streaming and the `large` class |
| Known future costs are recorded, not assumed away | Per-tenant tiers fragment the cache |

---

# 12. Summary

InspectWP's AI capability grows across four future phases from assistance to analysis to correlation to conversation, and the trajectory is toward more autonomy. What does not grow is the AI's authority over detection: in every phase, including Phase 5, the scanner detects deterministically, evidence proves, the Knowledge Base explains, and the AI restates.

Two constraints will come under the most pressure as autonomy increases, and both are worth naming now. A Phase 4 workflow agent that opens a ticket, watches a deployment, and observes a fix will seem well-placed to mark the finding resolved — and it must not, because the only evidence that a finding is fixed is a scan that no longer detects it. An agent with that power would make the score, the dashboard, and every report reflect claims rather than observations, arriving at the failure the architecture prevents through the door of convenience rather than hallucination.

The second is the Phase 4 CVE change. Phase 1's rejection of any CVE identifier is unconditional and mechanically decisive, because the platform has no CVE data and every identifier is therefore fabricated. Threat intelligence correlation weakens that to "not supplied in context", which is the single largest reduction in grounding strength across all four phases and should be planned as a cost rather than assumed as a feature.

Two things were deliberately declared in Phase 1 and left unused — `stream()` on the provider interface and the `large` model class — because both are cheap to declare and expensive to retrofit. One thing is honestly recorded as requiring rework: per-tenant privacy tiers need tier-scoped cache namespaces, which fragments the cache and changes the cost model. Recognizing that cost is more useful than claiming the design absorbs it freely.

---

# 13. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `PROVIDERS.md`
- `MODEL_SELECTION.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `PROMPTS.md`
- `AI_SUMMARIES.md`
- `RISK_PRIORITIZATION.md`
- `REPORT_GENERATION.md`
- `TOKEN_MANAGEMENT.md`
- `CACHING.md`
- `COST_OPTIMIZATION.md`
- `HALLUCINATION_PREVENTION.md`
- `PRIVACY.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/findings.md`
- `../04_API/knowledge_base.md`
- `../04_API/websites.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/knowledge_base.md`
- `../03_DATABASE/security_checks.md`
- `../03_DATABASE/reports.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Future AI Capabilities |
