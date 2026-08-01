# InspectWP - Privacy

**Project:** InspectWP  
**Document:** Privacy and Data Protection  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

InspectWP holds three categories of personal data, and the third is the one that makes this document different from a standard privacy specification.

The first is **customer personal data** — email addresses, names, IP addresses. Ordinary, and handled the ordinary way. The second is **scan results about customer websites** — commercially sensitive, and belonging to the customer. The third is **personal data belonging to people who are not InspectWP's customers**: exposed email addresses found in a scanned site's configuration, usernames enumerated from an author archive, credentials captured as evidence.

Nobody in that third category ever agreed to anything. They cannot exercise a data subject right against InspectWP because they do not know it holds anything about them. `SECURITY_ARCHITECTURE.md` §3.1 records the same asymmetry from a security angle; §6 here is the privacy response.

This document also discharges the data subject request handling deferred from `../04_API/users.md` §9.4 and `../06_AI/PRIVACY.md` §10.3, recorded in `README.md` §6.2.

---

# 2. Scope

## In Scope

- The personal data inventory across all three categories
- Lawful basis and roles
- Data minimization in practice
- Third-party personal data in evidence
- Log and telemetry redaction
- Retention and deletion
- AI provider data handling
- Data subject requests
- GDPR readiness and its gaps

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| AI provider privacy tiers | `../06_AI/PRIVACY.md` |
| Audit event structure | `AUDIT_LOGGING.md` |
| Encryption | `ENCRYPTION.md` |
| Legal drafting of policies and DPAs | Legal counsel |
| Sub-processor contracts | Legal and commercial |

---

# 3. Roles

| Data | InspectWP's Role | Data Subject |
|------|-----------------|--------------|
| Account data | **Controller** | The customer |
| Scan results | **Processor** | The customer, as controller of their site |
| Personal data found in scan results | **Processor**, on behalf of the customer | A third party |
| Application logs | Controller | The customer |
| Audit events | Controller | The customer |
| AI prompts | Processor | The customer |

## 3.1 The Customer Is the Controller of Their Scan Data

When a customer scans their own website, they decide what is scanned and why. InspectWP processes on their instruction.

That places the obligation for third-party personal data found in a scan primarily on the customer — they are the controller of their own site's contents. InspectWP's obligation as processor is to minimize what it captures and retains, which is §6.

## 3.2 The Third-Party Category Has No Clean Legal Answer

Worth stating rather than glossing over. If a customer scans their site and InspectWP captures an exposed `wp-config.php` containing a database password and an administrator email, InspectWP now processes personal data about a person who has no relationship with it.

| Position | Assessment |
|----------|------------|
| The customer is the controller of that data | Correct, and it was already on their site |
| InspectWP processes it on their instruction | Correct |
| The third party can exercise rights against the customer | Correct |
| The third party can exercise rights against InspectWP | Practically, no — they do not know it exists |

The practical resolution is minimization: capture as little as possible, redact what is capturable, and retain it no longer than the scan session requires. §6 specifies it, and it is a better answer than a legal position because it reduces the amount of data the legal position has to cover.

---

# 4. Inventory

## 4.1 Category 1 — Customer Personal Data

| Data | Purpose | Retention |
|------|---------|-----------|
| Email address | Identity, notifications, recovery | Account lifetime + 30 days |
| Password hash | Authentication | Account lifetime |
| Name | Display, report attribution | Account lifetime + 30 days |
| Avatar URL | Display | Account lifetime |
| Timezone, locale | Formatting | Account lifetime |
| Plan and billing reference | Commercial | 7 years — tax obligation |
| Session metadata | Recognition, security | Session lifetime + 90 days |
| Truncated IP in logs | Diagnosis, abuse detection | 30 days |
| Truncated IP in audit events | Accountability | 7 years |
| Full IP in two event classes | Theft investigation | 90 days |

## 4.2 Category 2 — Customer Business Data

| Data | Sensitivity |
|------|------------|
| Website domains | Reveals the customer's portfolio |
| Scan history | Reveals security posture over time |
| Findings and severities | **A list of exploitable weaknesses** |
| Security scores | Commercially sensitive |
| Report artifacts | The complete picture in one file |

Not personal data in most cases, and treated with equal or greater care. `AUTHORIZATION.md` §4.2's rule that administrators cannot read it follows from this row rather than from a privacy regulation.

## 4.3 Category 3 — Third-Party Personal Data in Evidence

| Source | Example |
|--------|---------|
| Exposed configuration files | Database credentials, SMTP passwords, admin email |
| WordPress user enumeration | Usernames, display names, author slugs |
| Exposed backups or database dumps | Potentially any personal data on the site |
| Comment or form data in an exposed file | Names, emails, messages |
| Certificate subject fields | Organization and contact details |
| DNS records | Administrative contacts |
| Error pages | Paths containing usernames |

`../02_SCANNER/SCANNER_CATALOG.md` §7's `FIL-` and `WP-` families are the primary sources.

---

# 5. Data Minimization

## 5.1 Minimization Is Applied at Six Points

| Point | What Is Not Collected or Retained |
|-------|----------------------------------|
| Registration | No phone, no address, no date of birth, no company required |
| Scanning | No page content beyond what a rule needs; no crawling |
| Evidence capture | Bounded excerpts; secret values redacted |
| Logging | Truncated IPs; browser families; no bodies |
| AI context | Domain removed, identifiers removed, secrets removed |
| Telemetry | No prompt bodies, no domains, no identifiers |

## 5.2 Registration Asks for Three Things

Email, password, name. Nothing else is required, and nothing optional is requested at sign-up.

`../04_API/AUTHENTICATION.md` §6 keeps the registration payload minimal. A field that is not collected cannot leak, cannot be subject to a request, and cannot be retained past its purpose — which is minimization doing real work rather than being asserted.

## 5.3 The Scanner Does Not Crawl

`ADR-006` and `../04_API/scans.md` §10.4: a scan issues roughly fourteen requests to a small set of known paths.

A crawler would collect page content across a site, and page content contains personal data — comment authors, staff pages, customer testimonials. The passive, path-targeted design means InspectWP does not hold a copy of the customer's website, which removes a large volume of third-party personal data from the platform entirely.

This is a case where the ethical constraint in `../00_OVERVIEW/00_PROJECT_VISION.md` §13 and the privacy outcome coincide: not crawling is respectful of the target's resources *and* collects less personal data.

## 5.4 Evidence Is Bounded to 4 KiB

`INPUT_VALIDATION.md` §8.2. A finding needs enough of a file to prove the file is reachable and to identify what it contains. It does not need the whole file.

A 4 KiB excerpt of an exposed database dump proves the exposure. The full dump would be the personal data of everyone in it.

---

# 6. Third-Party Personal Data in Evidence

## 6.1 Redaction at Capture

`../04_API/findings.md` §6.5: secret-shaped values are redacted while key names are preserved.

```
Observed:   DB_PASSWORD=hunter2SuperSecret
Stored:     DB_PASSWORD=[redacted]

Observed:   SMTP_USER=alerts@example.com
Stored:     SMTP_USER=[redacted]

Observed:   define('AUTH_KEY', 'x8Fj2...');
Stored:     define('AUTH_KEY', '[redacted]');
```

The finding is that the file is reachable. The key name proves what kind of secret it exposed. The value is a third party's data InspectWP has no reason to hold.

## 6.2 Redaction Runs Again Before AI

`../06_AI/PRIVACY.md` §5.2 re-checks secret patterns rather than trusting the capture-time pass.

The reasoning generalizes: a rule producing evidence in an unanticipated shape would otherwise pass a credential straight through. Two independent passes over the same patterns is cheap and covers the case where the first was incomplete.

## 6.3 Evidence Is Never Sent to an AI Provider

`../06_AI/PRIVACY.md` §3.2 forbids it under any configuration, including a self-hosted Tier 1 provider.

The self-hosted exception is the one that would be tempting to grant — the data never leaves the network. It is refused because a configuration exception becomes a default: someone deploys with a Tier 3 provider and the exception path is still in the code.

## 6.4 Evidence Never Leaves in Five Other Channels

| Channel | Control |
|---------|---------|
| Logs | `AUDIT_LOGGING.md` §6.3 |
| Audit events | `AUDIT_LOGGING.md` §6.3 |
| Webhook payloads | `../04_API/WEBHOOKS.md` §5.3 |
| Error reports | `SECRETS_MANAGEMENT.md` §8.3 |
| Telemetry | `../06_AI/PRIVACY.md` §9 |

## 6.5 Reports Explain the Redaction

`../07_REPORTS/TECHNICAL_REPORT.md` renders evidence with the redaction visible and explained, rather than silently omitting it.

A report that shows `DB_PASSWORD=[redacted]` and a note explaining that InspectWP does not retain the value tells the reader two useful things: what was exposed, and that the scanner did not keep it. Silent omission would leave the reader unsure whether the file contained a value at all.

## 6.6 Redaction Is Pattern-Based and Therefore Incomplete

The honest limitation. Redaction matches key names and value shapes — high-entropy strings, known key patterns, connection-string formats.

A credential in an unusual form may not match. `../04_API/findings.md` §6.5 records this, and the mitigations are the bounded excerpt in §5.4, the retention limit in §8, and the access controls in `AUTHORIZATION.md`. Pattern matching reduces exposure substantially and does not eliminate it, and claiming otherwise would be the kind of overstatement `../00_OVERVIEW/00_PROJECT_VISION.md` §4 rules out.

---

# 7. Logs and Telemetry

## 7.1 IP Truncation

`AUDIT_LOGGING.md` §7 is authoritative. Summarized:

| Context | Treatment |
|---------|-----------|
| Application logs | /24 and /48 |
| Session metadata | /24 and /48 |
| Audit events, general | /24 and /48 |
| Two security event classes | Full, 90 days, then truncated |
| Rate limiting | Full, in Redis, TTL-bounded, never persisted |

## 7.2 User Agents Are Reduced to a Family

A full user-agent string is a fingerprinting surface. `Chrome` is enough for a user to recognise a session in the listing `AUTHENTICATION.md` §10.3 provides.

## 7.3 No Behavioural Analytics

InspectWP does not track page views, click paths, session recordings, or feature engagement at an individual level.

| Collected | Not Collected |
|-----------|--------------|
| Aggregate counts of scans, reports, logins | Individual page-view sequences |
| Error rates and latency percentiles | Session recordings |
| Feature adoption as a total | Per-user feature usage |

The product does not need it, and collecting it would create a behavioural profile requiring its own lawful basis, its own retention policy, and its own place in a subject access response. `../05_FRONTEND/PERFORMANCE.md` §12 measures Core Web Vitals in aggregate for the same reason.

## 7.4 No Third-Party Trackers

No analytics scripts, no advertising pixels, no social embeds, no external fonts.

`HEADERS.md` §5.6 enforces it structurally: `connect-src` lists only our own origins, so a tracker added later would be blocked by the CSP rather than silently working. Fonts are self-hosted per `../05_FRONTEND/PERFORMANCE.md` §7, which is a performance decision with a privacy consequence — no font CDN sees a request for every page view.

## 7.5 AI Telemetry Excludes Content

`../06_AI/PRIVACY.md` §9: token counts, latency, model identifier, success or failure, and cost. Never prompt bodies, never response bodies, never domains, never identifiers.

Enough to operate and bill the AI layer; nothing that would reconstruct what a customer's findings were.

---

# 8. Retention and Deletion

## 8.1 Schedule

| Data | Retention | Trigger |
|------|-----------|---------|
| Account data | Account lifetime + 30 days | Deletion request |
| Password hash | Immediately on deletion | Deletion |
| Session records | 90 days after expiry | Time |
| Projects, websites | Account lifetime + 30 days | Deletion |
| Scan sessions and findings | Account lifetime + 30 days | Deletion |
| Report artifacts | Account lifetime + 30 days | Deletion |
| Share links | Expiry + 30 days | Time |
| Application logs | 30 days | Time |
| Audit events | 7 years | §8.5 |
| Full IP in two event classes | 90 days | Time |
| AI cache entries | 30 days | Time |
| Billing records | 7 years | Legal obligation |
| Dormant accounts | Notified at 24 months, deleted at 27 | Inactivity |

## 8.2 The 30-Day Grace Period

Deletion is not immediate. The account is deactivated, access ends, and the data is removed after thirty days.

| Reason |
|--------|
| Accidental deletion is recoverable |
| A deletion request made by a compromised account can be reversed |
| Billing disputes can be resolved |

The second reason is a security control disguised as a convenience: immediate irreversible deletion means an attacker with fifteen minutes of access can destroy a customer's entire scan history. The grace period plus the confirmation email in §10.3 makes that recoverable.

The grace period is disclosed at the point of deletion, so the user knows their data is not yet gone.

## 8.3 Deletion Reaches Backups Within the Backup Retention Window

Deleted data persists in backups until those backups expire. `../10_DEPLOYMENT/BACKUPS.md` retains database backups for 35 days.

| Rule |
|------|
| Backups are not edited to remove individual records |
| Deleted data ages out with the backup |
| A restore is followed by re-application of pending deletions |
| The window is disclosed in the privacy policy |

Editing backups to remove records would corrupt their integrity and their restorability, which is a worse outcome than a bounded, disclosed delay.

## 8.4 Dormant Account Deletion

Notified at 24 months of inactivity, with 90 days to act, deleted at 27 months.

Retaining data indefinitely for an account nobody uses is a minimization failure, and `PASSWORD_POLICY.md` §5.2 relies on this to bound the population of accounts holding old password-hashing parameters.

## 8.5 Audit Events Survive Deletion

`AUDIT_LOGGING.md` §9.3. A deletion request removes personal data; it does not remove the record that events occurred.

The user identifier is replaced with a stable pseudonym, so the sequence remains reconstructible and the personal data is gone. GDPR Article 17(3)(b) permits retention where necessary for compliance with a legal obligation, and the accountability requirement of Article 5(2) is that obligation.

## 8.6 Cache Entries Contain No Personal Data

`../06_AI/CACHING.md` §6.2 keys AI output by content, tenant-independently, and the cached values contain no domain and no identifier.

So a deletion request has nothing to remove from the cache — which is a design property rather than an exception. `AUTHORIZATION.md` §12 covers why the same property makes cross-tenant cache sharing safe.

---

# 9. Environment Separation

## 9.1 Production Data Never Leaves Production

| Rule |
|------|
| No production database copy in staging or development |
| No production data on a developer machine |
| No production data in a test fixture |
| No production data in a bug report or a screenshot |

## 9.2 Why This Is a Privacy Rule and Not Only a Security One

A copied production database means customer email addresses and third-party evidence on a laptop, in a staging environment with weaker controls, and inside CI logs.

Every control in this document applies to production. None of them applies to a copy someone made for debugging.

## 9.3 Test Data Is Synthetic

`../09_TESTING/TEST_DATA.md` specifies factory-generated data. Fixtures use reserved example domains and obviously-fake email addresses.

Scanner rule fixtures use recorded responses from purpose-built test sites rather than captured production scans, so no real third-party evidence enters the test corpus.

---

# 10. Data Subject Requests

This section discharges the deferral from `../04_API/users.md` §9.4 and `../06_AI/PRIVACY.md` §10.3.

## 10.1 The Rights

| Right | Article | Mechanism |
|-------|---------|-----------|
| Access | 15 | Self-service export — §10.4 |
| Rectification | 16 | Profile editing |
| Erasure | 17 | Self-service deletion — §10.5 |
| Restriction | 18 | Manual, via support |
| Portability | 20 | The same export, machine-readable |
| Objection | 21 | Manual, via support |
| Withdraw consent | 7 | Notification preferences |

## 10.2 Access, Rectification, Erasure, and Portability Are Self-Service

The four most-exercised rights require no support ticket.

A manual process is slow, creates a queue, requires a support agent to handle personal data, and — most importantly — requires the agent to be able to read customer data, which `AUTHORIZATION.md` §4.2 denies them. Self-service is both the better experience and the only approach consistent with administrators not having tenant access.

## 10.3 Every Request Is Confirmed by Email

An export request and a deletion request both send an email to the account address before completing.

| Request | Confirmation |
|---------|-------------|
| Export | A link to download, expiring in 24 hours |
| Deletion | A notice that deletion will complete in 30 days, with a cancellation link |

The deletion notice with a cancellation link is the control that makes §8.2's grace period usable. An attacker who requests deletion cannot suppress the email, and the legitimate owner can cancel.

## 10.4 The Export

| Included | Format |
|----------|--------|
| Account profile | JSON |
| Projects and websites | JSON |
| Scan session metadata | JSON |
| Findings, including evidence | JSON |
| Security scores | JSON |
| Report metadata and artifact list | JSON |
| Session history | JSON |
| The user's own audit events | JSON |

| Excluded | Reason |
|----------|--------|
| Password hash | An offline-crackable artifact in a file the user may forward — `PASSWORD_POLICY.md` §10.2 |
| Refresh and share token hashes | Credentials |
| Internal identifiers with no meaning to the user | Not their data |
| Another user's data | Obviously |
| Knowledge base content | Not personal data; publicly available |

**Evidence is included**, because it is part of the customer's scan results and they are entitled to it. It carries the same redaction applied at capture, so third-party secrets are not exported either — which is the correct outcome for both the requester and the third party.

## 10.5 Deletion

```
Request
      │
      ▼
Verify identity — current password required
      │
      ▼
Confirmation email with a cancellation link
      │
      ▼
Deactivate: revoke every session, block login
      │
      ▼
30-day grace period · cancellable
      │
      ▼
Hard delete: account, projects, websites, scans, findings, reports, artifacts
      │
      ▼
Pseudonymize audit events                         §8.5
      │
      ▼
Retain billing records                            legal obligation
      │
      ▼
Confirmation email
      │
      ▼
audit: privacy.deletion_completed
```

Requiring the current password prevents a stolen fifteen-minute session from destroying an account — the same reasoning as `AUTHENTICATION.md` §9's credential-change requirement.

## 10.6 Timelines

| Request | Target | Regulatory Maximum |
|---------|--------|-------------------|
| Access | Immediate to 1 hour | 30 days |
| Rectification | Immediate | 30 days |
| Erasure | 30 days, then complete | 30 days for the request |
| Restriction | 5 business days | 30 days |
| Objection | 5 business days | 30 days |

Self-service satisfies the first two well inside the maximum, which is the operational benefit of §10.2 beyond the access-control one.

## 10.7 Third Parties Cannot Practically Exercise Rights

§3.2's unresolved case. A person whose email appears in a customer's exposed configuration file has rights against the customer, who is the controller.

InspectWP's response is to hold as little as possible: redaction at capture, a 4 KiB bound, no crawling, retention tied to the account, and no transmission to an AI provider. If such a person did contact InspectWP, the platform would identify the controller and refer them — and would honour a deletion request received through the customer.

That is a limitation of the model, not a control. Recording it is more useful than implying the problem is solved.

---

# 11. AI Provider Data Handling

`../06_AI/PRIVACY.md` is authoritative. The privacy-relevant summary:

| Tier | Deployment | Data Leaves Our Infrastructure |
|------|-----------|:------------------------------:|
| 1 | Self-hosted — Ollama | **No** |
| 2 | Private cloud — Azure OpenAI | Yes, to a contracted region |
| 3 | Public API — OpenAI, Anthropic, Gemini | Yes |

## 11.1 The Tier Ceiling Is Never Exceeded

`../06_AI/PROVIDERS.md` §8: failover never escalates to a higher tier than configured, and context escalation never does either.

A deployment configured for Tier 1 does not silently send data to a public API because the local model was unavailable. That is the property that makes a tier configuration a commitment rather than a preference.

## 11.2 What Is Sent

| Sent | Not Sent |
|------|----------|
| Check identifiers | The website domain |
| Severities and counts | User or account identifiers |
| Knowledge base text | Evidence content |
| Redacted finding summaries | Secrets in any form |
| Score values | IP addresses |

`../06_AI/PRIVACY.md` §5 specifies the redaction. The domain is removed because it identifies the customer, and a provider retaining prompts would otherwise accumulate a list of which sites have which weaknesses.

## 11.3 Provider-Side Retention Is Contractually Constrained

Tier 3 providers require a data processing agreement with zero-retention or bounded-retention terms, and provider-side storage or training features are not used.

## 11.4 AI Can Be Disabled Entirely

`AI_ENABLED=false` is supported, and reports generate without narrative. `../07_REPORTS/REPORT_ENGINE.md` §11 keeps AI content optional in every report type.

This matters for customers with a policy against third-party inference. It is also the reason `../06_AI/COST_OPTIMIZATION.md` §9's degradation path exists — a platform where AI is optional for privacy reasons must also work when AI is unavailable for budget reasons.

---

# 12. GDPR Readiness

## 12.1 What Is in Place

| Requirement | Status |
|-------------|--------|
| Lawful basis identified per category | §3 |
| Data minimization | §5 |
| Purpose limitation | §4 |
| Storage limitation | §8 |
| Integrity and confidentiality | The rest of this folder |
| Accountability through audit | `AUDIT_LOGGING.md` |
| Subject access, self-service | §10.4 |
| Erasure, self-service | §10.5 |
| Portability, machine-readable | §10.4 |
| Breach detection | `AUDIT_LOGGING.md` §10 |
| Breach notification procedure | `INCIDENT_RESPONSE.md` §8 |
| Encryption in transit and at rest | `ENCRYPTION.md` |
| Privacy by design | §5.2, §5.3, §8.6 |

## 12.2 What Phase 3 Adds

`../00_OVERVIEW/02_ROADMAP.md` places compliance work in Phase 3.

| Item | Reason for Deferral |
|------|--------------------|
| Formal Records of Processing Activities | Requires a stable processing inventory |
| Data Protection Impact Assessment | Formal document, legal review |
| Sub-processor register with published list | Commercial contracts |
| Data residency selection | Multi-region infrastructure |
| Formal breach notification workflow tooling | Procedure exists; tooling does not |
| Consent management for optional processing | No optional processing exists yet |
| DPO appointment | Threshold-dependent |

## 12.3 The Honest Statement of Position

InspectWP is **GDPR-ready by design** and does not claim formal certification.

The technical measures are in place. The formal documentation — RoPA, DPIA, published sub-processor register — is Phase 3, and until then the platform should not be described as certified or fully compliant. `../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment not to exaggerate applies to the platform's own claims about itself as much as to its findings about customer websites.

---

# 13. Rules

| Rule | Basis |
|------|-------|
| Registration collects email, password, and name only | Minimization |
| The scanner does not crawl | Minimization, ethics |
| Evidence excerpts are bounded to 4 KiB | Minimization |
| Secret-shaped evidence values are redacted at capture | Third-party protection |
| Redaction runs again before AI transmission | Defence in depth |
| Evidence is never sent to any AI provider, self-hosted included | Third-party protection |
| Evidence never appears in logs, audit events, webhooks, error reports, or telemetry | Third-party protection |
| Reports explain redaction rather than silently omitting | Transparency |
| Redaction is pattern-based and its incompleteness is documented | Honesty |
| IP addresses are truncated except in two named event classes | Minimization |
| User agents are reduced to a family | Anti-fingerprinting |
| No behavioural analytics at an individual level | Minimization |
| No third-party trackers; enforced by CSP | Minimization |
| AI telemetry excludes all content | Minimization |
| Production data never leaves production | Integrity |
| Test data is synthetic | Integrity |
| Deletion has a disclosed 30-day grace period | Recoverability |
| Deletion requires the current password | Security |
| Every subject request is confirmed by email | Security |
| Access, rectification, erasure, and portability are self-service | Practicality, access control |
| The export excludes password and token hashes | Security |
| The export includes evidence, redacted | Entitlement |
| Audit events are pseudonymized on erasure, not deleted | Accountability |
| Deleted data ages out of backups; backups are never edited | Integrity |
| Dormant accounts are notified at 24 months and deleted at 27 | Minimization |
| The AI privacy tier ceiling is never exceeded by failover | Commitment |
| AI can be disabled entirely | Customer choice |
| The platform is described as GDPR-ready, never as certified | Honesty |

---

# 14. Verification

| Assertion | Type |
|-----------|------|
| Registration rejects fields beyond the documented set | Automated |
| A scan issues no requests beyond the documented path set | Automated |
| An evidence excerpt exceeding 4 KiB is truncated | Automated |
| A known secret pattern in evidence is redacted at capture | Automated |
| A redaction-evading value is caught by the second pass before AI | Automated |
| No AI request payload contains evidence content | Automated |
| No AI request payload contains a domain or identifier | Automated |
| No log line contains evidence content | Automated, corpus scan |
| No audit record contains evidence content | Automated |
| No webhook payload contains evidence content | Automated |
| Audit and log IP values are prefixes | Automated |
| No user-agent string is stored in full | Automated |
| The built client bundle contains no third-party script origin | Automated |
| A `fetch` to a third-party origin from the app is blocked | Automated, Playwright |
| A deletion request without the current password is rejected | Automated |
| A deletion request sends a confirmation email with a cancellation link | Automated |
| Cancellation within 30 days restores the account | Automated |
| Deletion after 30 days removes account, resources, and artifacts | Automated |
| Audit events for a deleted user are pseudonymized, not absent | Automated |
| The export contains no password or token hash | Automated |
| The export contains no other user's data | Automated |
| The export is valid, parseable JSON | Automated |
| An export link expires after 24 hours | Automated |
| A Tier 1 configuration never calls a Tier 3 provider on failover | Automated |
| With `AI_ENABLED=false`, every report type still generates | Automated |
| No test fixture contains a real email address or domain | Automated |
| Dormant account notification fires at 24 months | Automated, time-shifted |

---

# 15. Summary

InspectWP holds three categories of personal data, and the third has no clean legal answer. Customer account data is ordinary. Customer scan results are commercially sensitive and belong to the customer. But an exposed configuration file captured as evidence contains personal data about someone who never agreed to anything, does not know InspectWP holds it, and cannot practically exercise a right against it. The customer is the controller of their own site's contents, which places the obligation with them — and that legal position is less useful than the practical response, which is to hold as little as possible.

So minimization here is structural rather than declared. Registration asks for three fields. The scanner does not crawl, which means InspectWP never holds a copy of a customer's website and therefore never holds the comment authors, staff pages, and testimonials a crawl would collect — a case where the ethical constraint on respecting a target's resources and the privacy outcome coincide exactly. Evidence excerpts are bounded to 4 KiB, because proving a database dump is reachable does not require the dump. And secret-shaped values are redacted at capture with key names preserved, so `DB_PASSWORD=[redacted]` proves what was exposed without retaining it.

The redaction limitation is stated rather than glossed: it is pattern-based, so a credential in an unusual form may not match. The mitigations are the bounded excerpt, the retention limit, and the access controls — pattern matching reduces exposure substantially and does not eliminate it, and claiming otherwise would violate the same no-exaggeration commitment the product applies to its findings.

Two design decisions turn out to have privacy consequences their authors may not have framed that way. Self-hosted fonts and a CSP that lists only our own origins in `connect-src` mean a third-party tracker added later is *blocked* rather than silently working. And content-derived, tenant-independent AI cache keys mean a deletion request has nothing to remove from the cache — the same property that makes cross-tenant cache sharing safe makes it invisible to erasure.

Data subject requests are self-service for the four rights most exercised, and that is not merely a convenience. A manual process requires a support agent who can read customer data, which the authorization model denies them. Self-service is the only approach consistent with administrators not having tenant access. The deletion flow requires the current password and sends a cancellable confirmation email, which together mean a stolen fifteen-minute session cannot destroy a customer's scan history — a security control wearing the clothes of a usability feature.

Finally, the position on compliance is stated plainly: the technical measures are in place and the formal documentation is Phase 3, so the platform is **GDPR-ready by design** and is not described as certified. The commitment not to exaggerate applies to what InspectWP says about itself, not only to what it says about customer websites.

---

# 16. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `PASSWORD_POLICY.md`
- `INPUT_VALIDATION.md`
- `SECRETS_MANAGEMENT.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `HEADERS.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../03_DATABASE/users.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/users.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/WEBHOOKS.md`
- `../05_FRONTEND/PERFORMANCE.md`
- `../06_AI/PRIVACY.md`
- `../06_AI/PROVIDERS.md`
- `../06_AI/CACHING.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/TECHNICAL_REPORT.md`
- `../09_TESTING/TEST_DATA.md`
- `../10_DEPLOYMENT/BACKUPS.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Privacy specification; discharges data subject request handling deferred from `../04_API/users.md` §9.4 and `../06_AI/PRIVACY.md` §10.3 |
