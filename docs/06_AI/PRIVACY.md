# InspectWP - AI Privacy

**Project:** InspectWP  
**Document:** AI Privacy & Data Protection  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies exactly what data InspectWP sends to an AI provider, what it strips first, and what never leaves the platform under any configuration.

The stakes are unusual for an AI feature. `../04_API/findings.md` §6.5 notes that evidence can contain credentials — an exposed `.env` file is a Critical finding *because* it discloses secrets — and a customer's findings list is a map of their website's security weaknesses. Sending that to a third party without care would mean InspectWP had created a disclosure worse than the one it reported.

The design position is therefore restrictive by default and explicit about it. A customer must be able to read this document and know, precisely, what a commercial provider sees.

---

# 2. Scope

## In Scope

- What is sent to a provider
- What is redacted and how
- Secrets handling
- Personal data
- Website identity
- Self-hosted deployment
- Privacy tiers and their enforcement
- Provider data-handling requirements
- Telemetry exclusions
- Compliance posture

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Evidence redaction at the scanner and API layers | `../04_API/findings.md` §6.5 |
| Provider tiers and failover | `PROVIDERS.md` §4, §8 |
| Context contents | `CONTEXT_ENGINE.md` |
| Platform-wide data protection | `../08_SECURITY/` |
| Report sharing controls | `../04_API/reports.md` §13 |

---

# 3. Position

## 3.1 Three Rules

```
Rule 1  Send the minimum required for the task.
Rule 2  Never send anything that identifies the customer or their website.
Rule 3  Never send a secret, under any configuration, to any provider.
```

## 3.2 Rule 3 Has No Exception

A secret is never sent, including to a self-hosted model.

Tier 1 inference stays within the deployment's infrastructure, so sending a secret there is not a third-party disclosure. It is still forbidden, for two reasons. A secret in a prompt appears in provider logs, in debug stores, and in any inference telemetry — expanding the set of places it exists for no benefit, since the AI does not need the value to explain that a file is exposed. And a uniform rule is auditable in a way a tier-conditional one is not: "secrets are never sent" can be verified by inspecting the redactor, while "secrets are sent only to tier 1" requires verifying every routing path.

## 3.3 The AI Never Needs Identity or Secrets

`CONTEXT_ENGINE.md` §4.2 lists what a finding explanation requires: the rule, the severity, the evidence type, a summarized observation, and the Knowledge Base narrative.

It does not need the domain — the explanation is about a class of issue. It does not need the credential value — the finding is that the file is reachable. The restriction costs nothing in output quality, which is why it can be absolute.

---

# 4. What Is Sent

## 4.1 Finding Explanation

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
    "occurrence_count": 1
  },
  "knowledge_base": {
    "knowledge_base_id": "KB-FIL-006",
    "version": "1.0.0",
    "summary": "…",
    "technical_explanation": "…",
    "business_impact": "…",
    "technical_impact": "…",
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

## 4.2 Classification

| Category | Sent | Identifying |
|----------|:----:|:-----------:|
| Rule metadata | ✔ | ✖ |
| Severity, confidence, CVSS, CWE, OWASP | ✔ | ✖ |
| Evidence type | ✔ | ✖ |
| Redacted detected value | ✔ | ✖ |
| Evidence summary | ✔ | ✖ |
| Knowledge Base content | ✔ | ✖ |
| Detected infrastructure | ✔ | ✖ |
| Website domain, name, URL | ✖ | ✔ |
| IP address, country | ✖ | ✔ |
| User identity, email | ✖ | ✔ |
| Project name | ✖ | ✔ |
| Resource identifiers | ✖ | ✔ |
| Secret values | ✖ | — |
| Full response bodies | ✖ | — |
| Certificate details | ✖ | Partially |
| DNS records | ✖ | ✔ |

## 4.3 Why Infrastructure Is Sent but Domain Is Not

`CONTEXT_ENGINE.md` §4.6 includes `server_software`, `hosting_provider`, `cdn`, and `waf_detected`.

None identifies a customer — many thousands of sites run Nginx on Kinsta behind Cloudflare — and they let an explanation be environment-aware and note that a WAF rule is a stopgap rather than a fix.

The domain identifies one specific customer's website and, combined with a critical finding, tells a third party that a named site has an exploitable exposure. That is the disclosure this document exists to prevent.

## 4.4 Certificate and DNS Details Are Withheld

Certificate subject and SAN fields contain domains. DNS records contain hostnames, mail servers, and SPF entries naming third-party services.

`CONTEXT_ENGINE.md` §4.5 already excludes the full evidence object, so `tls_configuration` and `dns_record` evidence never reaches a provider. The `evidence_summary` for a TLS finding states the protocol version, not the certificate.

## 4.5 Scan Summary

```json
{
  "scan": {
    "scan_type": "full_scan",
    "security_score": 82,
    "grade": "B",
    "severity_counts": { "critical": 1, "high": 3, "medium": 6, "low": 4, "info": 0 },
    "rules_executed": 47,
    "rules_passed": 33
  },
  "category_scores": [ "…" ],
  "findings": [
    { "rule_id": "FIL-006", "title": "…", "severity": "critical", "business_impact_summary": "…" }
  ],
  "website": { "platform": "wordpress", "server_software": "nginx", "hosting_provider": "Kinsta" },
  "previous_scan": { "security_score": 79, "days_ago": 1 }
}
```

A provider sees the security posture of an unidentified WordPress site on Nginx at Kinsta. It cannot determine whose.

## 4.6 Aggregation Risk Is Bounded, Not Zero

A provider retaining prompts could observe that a site with this exact rule set, score, and infrastructure was scanned at a given time. Correlating that with other knowledge could in principle identify the site.

Three factors bound it. Prompts are heavily cached (`CACHING.md` §6), so most explanations are generated once and reused across many customers — the provider sees far fewer prompts than there are scans. Timing is decoupled because AI runs at the lowest queue priority (`AI_ARCHITECTURE.md` §5.3). And §7 provides self-hosted inference for customers for whom bounded is not sufficient.

Stating the residual risk rather than claiming none is the honest position.

---

# 5. Redaction

## 5.1 Two Passes

```
Scanner and API redaction              ../04_API/findings.md §6.5
  Secret-shaped values in evidence → [redacted]
  Applied before evidence is returned by any API
        │
        ▼
AI redaction                            this document
  Domains, identifiers, personal data → placeholders
  Applied before any prompt reaches a provider
```

## 5.2 The AI Pass Is Independent

`AI_ARCHITECTURE.md` §3.1 makes the Redactor structurally unskippable: providers accept only a `RedactedPrompt`, constructible only by the Redactor.

It does not assume the first pass ran correctly. Secret patterns are re-checked, because a rule producing evidence in a shape the first pass did not anticipate would otherwise pass a credential straight through.

## 5.3 What the AI Pass Removes

| Target | Replacement |
|--------|-------------|
| Website domain and subdomains | `[REDACTED_DOMAIN]` |
| Full URLs | Path preserved, host replaced |
| IPv4 and IPv6 addresses | `[REDACTED_IP]` |
| Email addresses | `[REDACTED_EMAIL]` |
| UUIDs | Removed |
| API-key-shaped strings | `[REDACTED_KEY]` |
| JWT-shaped strings | `[REDACTED_TOKEN]` |
| Private-key blocks | `[REDACTED_KEY]` |
| Connection strings | `[REDACTED_CONNECTION]` |
| Long base64 runs | `[REDACTED_DATA]` |
| Names in `key=value` where the key looks secret | `[redacted]` |

## 5.4 Key Names Survive, Values Do Not

```
DB_HOST=localhost
DB_USER=[redacted]
DB_PASSWORD=[redacted]
```

`../04_API/findings.md` §6.5 preserves key names because they are the evidence — the finding is that the file contains database credentials, and the key names prove it. Values are the secret.

The same excerpt reaching a provider tells it a `.env` file with database keys was exposed, without telling it the password.

## 5.5 Redaction Is Applied to Every Field

Not only to evidence. `PROMPTS.md` §7.1 identifies every scanned-site-derived field as attacker-controllable, and any of them can contain a domain: a `detected_value` naming a redirect target, an `html_content` extract containing a canonical URL, a server banner with a hostname.

## 5.6 Over-Redaction Is Preferred

A string that looks like a credential is redacted even if it is not.

The cost of over-redaction is an explanation slightly less specific about an observation. The cost of under-redaction is a credential in a third party's logs. `../04_API/findings.md` §6.5 makes the same trade, and the asymmetry is not close.

## 5.7 Redaction Is Verified in Tests

| Test | Asserts |
|------|---------|
| Every provider path passes through the Redactor | Type-level, plus integration |
| Domain redaction | No configured customer domain appears in any prompt |
| Secret patterns | Each pattern in §5.3 is replaced |
| Second-pass safety | A credential surviving the first pass is caught |
| Identifier removal | No UUID appears in any prompt |
| Corpus scan | No prompt from the evaluation corpus contains an identifying value |

The corpus scan is the broad check: the `PROMPTS.md` §12.2 fixtures are rendered and scanned for anything matching an identifying pattern.

---

# 6. Provider Requirements

## 6.1 Commercial Providers Must Satisfy These

| Requirement | Why |
|-------------|-----|
| Contractual exclusion of API data from training | Customer security data must not become model weights |
| Documented retention period | Determines how long a prompt persists |
| No human review of API traffic without consent | A reviewer reading findings is a disclosure |
| Deletion capability | Supports data subject requests |
| Regional processing where required | Data residency |
| Documented sub-processors | Compliance chain |

`PROVIDERS.md` §5.3 makes training exclusion a deployment requirement rather than a preference, and records the setting in the provider health payload so a misconfiguration is visible.

## 6.2 Configuration Is Verified at Startup

```json
{
  "provider": "openai",
  "configured": true,
  "reachable": true,
  "privacy_tier": 3,
  "training_excluded": true
}
```

A tier 3 provider without confirmed training exclusion fails startup, alongside the tier-ceiling validation in `PROVIDERS.md` §6.2.

Discovering at deployment that a provider is configured to train on customer security data is far better than discovering it later.

## 6.3 Provider Terms Are Recorded per Deployment

`PROVIDERS.md` §11.1 requires a new provider's data-handling terms to be documented here. A deployment's operator must be able to state which providers are in use, their tier, their retention, and their training position.

---

# 7. Self-Hosted Deployment

## 7.1 Tier 1 Is a Complete Mode

`PROVIDERS.md` §5.2 and `MODEL_SELECTION.md` §9.1 both state it: `AI_MAX_PRIVACY_TIER=1` gives every Phase 1 capability with no customer data leaving the deployment.

## 7.2 What Changes and What Does Not

| Aspect | Tier 3 | Tier 1 |
|--------|--------|--------|
| Data leaving the deployment | Redacted prompts | None |
| Capabilities available | All | All |
| Grounding guarantees | Same | Same |
| Output fluency | Higher | Lower |
| Latency | Lower | Higher |
| Redaction applied | Yes | Yes |
| Secrets sent | Never | Never |

Grounding is identical because `MODEL_SELECTION.md` §8.1 makes it a hard gate at every class. A tier 1 deployment receives less fluent explanations, never less truthful ones.

## 7.3 Redaction Still Applies

Per §3.2. Tier 1 sends redacted prompts to a local model, not raw ones.

## 7.4 Configuration

```
AI_MAX_PRIVACY_TIER=1
AI_PROVIDER_CHAIN=ollama
OLLAMA_BASE_URL=http://ollama:11434
```

`PROVIDERS.md` §6.2 fails startup if the chain names a provider above the ceiling — a chain of `anthropic,openai,ollama` under tier 1 is a configuration mistake with a disclosure consequence.

## 7.5 Failover Never Escapes the Tier

`PROVIDERS.md` §8.3 and `MODEL_SELECTION.md` §5.3 both enforce it, and `TOKEN_MANAGEMENT.md` §5.3 extends it to context escalation.

A tier 1 deployment whose local model is down produces no AI output. It does not reach for a commercial provider, because a failover that silently promoted a request would break the customer's data-handling choice at exactly the moment nobody was watching — and would be indistinguishable, from their side, from the platform having lied.

## 7.6 AI Can Be Disabled Entirely

```
AI_ENABLED=false
```

`../04_API/ERROR_HANDLING.md` §8.11 defines `ai_disabled`, and `PROVIDERS.md` §6.2 treats it as a supported production mode.

For a customer who wants no inference of any kind, this is the answer, and the product remains complete — `README.md` §11 makes that the architecture's self-test.

---

# 8. Tier Enforcement

## 8.1 Where the Ceiling Is Checked

| Point | Check |
|-------|-------|
| Startup | Every chain provider is at or below the ceiling |
| Routing | Candidate filtering, before health and window checks |
| Failover | Candidate tier compared against the ceiling, not the current provider's |
| Context escalation | A larger-window model must be within the ceiling |

`MODEL_SELECTION.md` §5.3 places the tier filter first specifically so the constraint is structural rather than incidental.

## 8.2 The Ceiling Is Deployment-Wide

There is no per-tenant tier. A deployment serving customers with different requirements runs at the strictest.

Per-tenant tiers would mean the same finding explanation could be generated by a commercial provider for one customer and cached for another whose tier forbade it — and `CACHING.md` §6.3 makes cache keys tenant-independent, so the cached value would be served across the boundary.

Multi-tenant per-customer tiers are a Phase 3 consideration and would require tier-scoped cache namespaces. `FUTURE_AGENTS.md` §8 records it.

---

# 9. Telemetry Exclusions

## 9.1 Never Recorded

| Excluded | Reason |
|----------|--------|
| Prompt bodies | Contain redacted but still detailed customer data |
| Response bodies in aggregated telemetry | May echo context |
| Evidence excerpts | May contain redacted secrets |
| Website domains | Identifying |
| Email addresses | Personal data |
| Provider credentials | `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20 |
| Resource identifiers in cost telemetry | Correlatable |

## 9.2 What Is Recorded

From `AI_ARCHITECTURE.md` §14.1: capability, prompt version, provider, model, token counts, latency, cache hit, validation result, retry and failover counts, estimated cost, and correlation identifiers.

Scan and finding identifiers are recorded for correlation. They are internal UUIDs, resolvable only within the platform, and `../04_API/ERROR_HANDLING.md` §10.3 makes correlation the basis of the support workflow.

## 9.3 The Debug Store Is Gated and Non-Production

`AI_ARCHITECTURE.md` §14.2 permits a short-lived prompt and response store for debugging, gated on configuration and only in non-production environments.

A production store retaining prompts would recreate the retention risk this document manages in provider terms, inside InspectWP's own infrastructure.

## 9.4 Validation Failures Log Metadata, Not Content

`HALLUCINATION_PREVENTION.md` §11.4 logs the failing gate, the check, the offending detail — a fabricated CVE identifier, for instance — the capability, versions, and correlation identifiers.

The offending detail is included because it is what makes the case reproducible, and it is model output rather than customer data.

---

# 10. Personal Data

## 10.1 Almost None Is Involved

InspectWP scans public websites. `../03_DATABASE/profiles.md` §10 keeps personal data on the Profile, and `CONTEXT_ENGINE.md` §3.3 forbids context builders from reading `users` or `profiles`.

## 10.2 The Exception

`../02_SCANNER/SCANNER_MODULES.md` §17 lists email exposure among Information Disclosure checks. Such a finding's evidence may contain an email address harvested from a page.

§5.3 redacts it. The finding is that an address was exposed; the address is not needed to explain that.

## 10.3 Data Subject Requests

A request to delete a user's data does not require deleting AI-derived content, because that content contains no personal data — it is a sentence about a class of security issue.

`../04_API/users.md` §9.4 handles account closure as an archival cascade, and full erasure is an administrator operation outside the ordinary API. `../08_SECURITY/` owns the process.

---

# 11. Compliance Posture

## 11.1 What the Platform Can State

| Question | Answer |
|----------|--------|
| Is customer data sent to third-party AI providers? | Only under tier 2 or 3, redacted per §5, and only where the deployment permits it |
| Can that be prevented entirely? | Yes — tier 1, or `AI_ENABLED=false` |
| Are secrets sent to any provider? | Never, under any configuration |
| Are website domains sent? | No |
| Are customer identities sent? | No |
| Is data used to train models? | No — contractually excluded and verified at startup |
| How long is data retained by providers? | Per provider terms, documented per deployment |
| Can inference be regionally constrained? | Yes — tier 2 with regional configuration |
| Can AI be disabled? | Yes |

## 11.2 Compliance Framework Positioning

`../03_DATABASE/knowledge_base.md` §10 maps Knowledge Base articles to PCI DSS, ISO 27001, and NIST, and `../00_OVERVIEW/02_ROADMAP.md` Phase 3 introduces compliance reporting.

The AI layer's compliance relevance is narrower: it is a data-processing component whose inputs are enumerated in §4 and whose exclusions are enumerated in §9. That enumeration is what allows an auditor's question to be answered precisely.

## 11.3 No Compliance Claims Are AI-Generated

`KNOWLEDGE_BASE_USAGE.md` §5.2 withholds `compliance_mappings` from AI context, and `REPORT_GENERATION.md` §6.3 notes the consequence: Phase 1 generates no compliance narrative at all.

An executive reading a fabricated statement that a finding constitutes a regulatory breach would escalate on false information, which `HALLUCINATION_PREVENTION.md` §3.1 would classify as the most damaging output the AI layer could produce.

---

# 12. Privacy Rules

| Rule | Rationale |
|------|-----------|
| Send the minimum required | Rule 1 |
| Never send identifying data | Rule 2 |
| Never send a secret, to any provider | Rule 3, no exception |
| Redaction is structurally unskippable | Type-level enforcement |
| The AI pass re-checks secret patterns | Does not assume the first pass was complete |
| Key names preserved, values redacted | The key name is the evidence |
| Redaction applied to every scanned-site field | Any of them can carry a domain |
| Over-redaction preferred | The asymmetry is not close |
| Infrastructure sent, domain withheld | Neither identifies; one does |
| Certificate and DNS details withheld | They contain hostnames |
| Training exclusion verified at startup | A misconfiguration must fail loudly |
| Tier ceiling checked at four points | Structural, not incidental |
| Tier is deployment-wide | Per-tenant tiers break cache safety |
| Failover never escapes the tier | Would break the customer's choice unobserved |
| Context escalation never escapes the tier | A large context is not a reason to disclose |
| Prompt bodies excluded from telemetry | They contain detailed customer data |
| Debug store non-production and gated | Would recreate the retention risk internally |
| Residual aggregation risk stated, not denied | Honesty is the position |
| No AI-generated compliance claims | A fabricated breach claim is the worst output |

---

# 13. Summary

InspectWP sends a provider the rule metadata, severity, evidence type, a redacted observation, the Knowledge Base narrative, and detected infrastructure. It does not send the website domain, the customer identity, resource identifiers, certificate details, DNS records, full response bodies, or — under any configuration, to any provider — a secret.

The secrets rule has no tier exception, and the reason is worth being explicit about. A secret sent to a self-hosted model is not a third-party disclosure, but it still appears in inference logs and debug stores, expands the set of places it exists for no benefit, and makes the guarantee conditional. "Secrets are never sent" can be verified by inspecting one component; "secrets are sent only to tier 1" requires verifying every routing path.

Nothing about this restricts output quality, which is why it can be absolute. An explanation of a class of security issue does not need the domain, and a finding that a file is publicly reachable does not need the credential inside it. Key names survive redaction because the key name is the evidence — a provider learns that a `.env` file with database keys was exposed, without learning the password.

Two enforcement details matter more than they appear. The tier ceiling is checked before health and window filtering during routing, so a tier 1 deployment with a degraded local model aborts rather than reaching for a commercial provider — a failover that silently promoted a request would break the customer's data-handling choice at precisely the moment nobody was watching. And the ceiling is deployment-wide rather than per-tenant, because `CACHING.md` §6.3 makes cache keys tenant-independent, so a per-tenant tier would allow content generated commercially for one customer to be served to another whose tier forbade it.

---

# 14. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `PROVIDERS.md`
- `MODEL_SELECTION.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `PROMPTS.md`
- `CACHING.md`
- `TOKEN_MANAGEMENT.md`
- `HALLUCINATION_PREVENTION.md`
- `REPORT_GENERATION.md`
- `FUTURE_AGENTS.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../04_API/findings.md`
- `../04_API/users.md`
- `../04_API/reports.md`
- `../04_API/ERROR_HANDLING.md`
- `../03_DATABASE/profiles.md`
- `../03_DATABASE/knowledge_base.md`
- `../08_SECURITY/`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Privacy & Data Protection |
