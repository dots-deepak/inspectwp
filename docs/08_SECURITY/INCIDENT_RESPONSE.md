# InspectWP - Incident Response

**Project:** InspectWP  
**Document:** Incident Response  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Every other document in this folder describes a control that prevents something. This one describes what happens when prevention has already failed.

The distinguishing feature of an InspectWP incident is that a breach may harm people who are not InspectWP's customers. Findings are a catalogue of exploitable weaknesses in third-party websites, and evidence may contain third-party credentials — `SECURITY_ARCHITECTURE.md` §3.1. So the notification obligation in §8 extends beyond customers in a way most SaaS incident plans do not have to consider.

This document specifies severity classification, the response lifecycle, containment playbooks per threat, notification, and the postmortem process. It is written to be usable at 03:00 by someone who did not write it.

---

# 2. Scope

## In Scope

- Severity classification and its consequences
- The response lifecycle
- Roles during an incident
- Detection sources
- Scoping and investigation
- Containment playbooks per threat
- Eradication and recovery
- Notification, including the third-party case
- Postmortem process
- Exercises

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Preventive controls | The rest of this folder |
| Detection signal definitions | `AUDIT_LOGGING.md` §10 |
| Monitoring and alerting infrastructure | `../10_DEPLOYMENT/MONITORING.md` |
| Rotation mechanics | `SECRETS_MANAGEMENT.md` §12, `JWT.md` §8 |
| Backup and restore procedures | `../10_DEPLOYMENT/BACKUPS.md` |
| Legal notification drafting | Legal counsel |

---

# 3. Definitions

| Term | Meaning |
|------|---------|
| **Event** | Anything logged. Most events are routine. |
| **Alert** | An event or pattern that triggered a notification. |
| **Incident** | A confirmed or suspected compromise of confidentiality, integrity, or availability. |
| **Breach** | An incident involving unauthorized access to personal data. |
| **Incident Commander** | The single person accountable for the response. |
| **Containment** | Stopping ongoing harm. Not the same as fixing the cause. |
| **Eradication** | Removing the cause and any attacker persistence. |

## 3.1 Containment Precedes Eradication, Always

The most common failure in incident response is investigating while an attacker remains active.

Understanding the root cause is necessary and it is not urgent. Stopping ongoing data exfiltration is urgent. §6 comes before §7 in this document because it comes before it in practice.

## 3.2 Not Every Alert Is an Incident

An alert is a signal that something *may* be wrong. Declaring an incident has real costs — people are paged, work stops, customers may be notified.

The triage step in §5.2 exists to make that determination deliberately. Under-declaring is the more common and more damaging error, which is why §4.3 sets the default toward declaring.

---

# 4. Severity Classification

| Severity | Definition | Response | Notification |
|----------|-----------|----------|--------------|
| **SEV-1** | Confirmed unauthorized access to customer data, or platform-wide compromise | Immediate, all hands | Customers within 24h; regulators within 72h if a breach |
| **SEV-2** | Suspected unauthorized access; or total platform unavailability | Immediate, on-call plus security | Customers if confirmed; status page immediately |
| **SEV-3** | A security control has failed but no access is evidenced | Same business day | Internal; customers if scope expands |
| **SEV-4** | A vulnerability found without evidence of exploitation | Next business day | Internal |

## 4.1 Examples

| Situation | Severity |
|-----------|----------|
| Evidence of cross-tenant data being read | SEV-1 |
| Database credential confirmed leaked and used | SEV-1 |
| Signing key confirmed leaked | SEV-1 |
| Audit hash chain broken | SEV-1 until explained |
| Report artifacts accessible without authorization | SEV-1 |
| Refresh reuse detected on multiple accounts | SEV-2 |
| Successful SSRF reaching an internal service | SEV-2 |
| Certificate expired; platform unreachable | SEV-2 |
| Secret found in a public repository | SEV-2 |
| Rate limiter failed open for an extended period | SEV-3 |
| A dependency vulnerability with a known exploit | SEV-3 |
| CSP violation spike with no other indicator | SEV-3 |
| A dependency vulnerability without a public exploit | SEV-4 |
| A researcher report of a reproducible issue, unexploited | SEV-4 |

## 4.2 A Broken Audit Chain Is SEV-1 Until Explained

`AUDIT_LOGGING.md` §8.7. The benign explanations — a migration bug, storage corruption — are established by investigation, not assumed.

Treating it as SEV-1 by default means the investigation happens with the urgency appropriate to the worst case. Downgrading after establishing a benign cause costs a few hours of attention; the reverse mistake costs the ability to trust the record of everything that happened.

## 4.3 Severity Is Raised on Uncertainty, Not Lowered

If the evidence is ambiguous between SEV-2 and SEV-3, it is SEV-2.

An over-classified incident wastes attention. An under-classified one means an attacker operates longer, notification is late, and the postmortem has to explain why the signals were dismissed.

The Incident Commander may lower severity once evidence supports it, and the decision is recorded.

## 4.4 Availability Sits Alongside Confidentiality

A platform unreachable because of an expired certificate is SEV-2 even though nothing was accessed.

`ENCRYPTION.md` §9.3 classifies it, and the reason it belongs in a security document is that HSTS preload means browsers will not offer to proceed — a certificate lapse is not a degraded experience but a complete outage, caused by a security mechanism working as designed.

---

# 5. Lifecycle

```
Detection
      │  §5.1
      ▼
Triage — is this an incident?
      │  §5.2
      ├── no ──► record and close
      │
      ▼ yes
Declare · assign an Incident Commander · open a channel
      │  audit: security.incident_declared
      ▼
CONTAIN — stop ongoing harm
      │  §6 · before investigation
      ▼
Scope — what was reached, by whom, for how long?
      │  §5.4
      ▼
Eradicate — remove the cause and any persistence
      │  §7
      ▼
Recover — restore normal operation, verify
      │  §7.4
      ▼
Notify — customers, third parties, regulators
      │  §8
      ▼
Postmortem — within 5 business days
      │  §9
      ▼
Close
      │  audit: security.incident_resolved
```

## 5.1 Detection Sources

| Source | Coverage |
|--------|----------|
| Audit event alerting | `AUDIT_LOGGING.md` §10 |
| Application error rates | `../10_DEPLOYMENT/MONITORING.md` |
| Uptime and certificate monitoring | Same |
| Dependency scanning | `VERIFICATION.md` §10 |
| Self-scan at release | `VERIFICATION.md` §4 |
| Secret scanning | `SECRETS_MANAGEMENT.md` §6 |
| CSP violation reports | `HEADERS.md` §8 |
| **A user reporting an unrecognised session** | `AUTHENTICATION.md` §10.3 |
| An external researcher report | §10 |
| A provider or vendor notification | — |

## 5.2 Triage

```
Alert received
      │
      ▼
Is there evidence of unauthorized access?
      ├── yes ──► SEV-1 or SEV-2, declare
      │
      ▼ no
Has a security control failed?
      ├── yes ──► SEV-3, declare
      │
      ▼ no
Is a vulnerability present without exploitation?
      ├── yes ──► SEV-4, track
      │
      ▼ no
Record and close · no incident
```

## 5.3 Roles

| Role | Responsibility |
|------|---------------|
| **Incident Commander** | Decisions, severity, delegation, the single accountable person |
| Technical Lead | Investigation and remediation |
| Communications Lead | Status page, customer and regulator notification |
| Scribe | A timestamped record of actions and decisions |

For SEV-3 and SEV-4 one person may hold all four. For SEV-1 and SEV-2 the Commander must not also be the Technical Lead — someone deep in a terminal is not tracking notification deadlines.

## 5.4 Scoping

The question notification depends on: **what was accessed, by whom, for how long?**

| Source | Answers |
|--------|---------|
| `audit_events` | Who acted on what, and when — `AUDIT_LOGGING.md` |
| `request_id` correlation | The full request trace behind an audit event |
| Application logs | 30 days of request detail |
| `authz.ownership_violation` records | Cross-tenant probing attempts |
| `report.downloaded` and `report.share_accessed` | Artifact access |
| Storage access logs | Object-level access |
| Database query logs | If enabled during the incident |

**The audit stream is what makes scoping possible**, and `AUDIT_LOGGING.md` §8's tamper resistance is why it can be trusted during an incident rather than being the first thing an attacker edits.

## 5.5 Assume the Worst Until Scoped

Where scope is undetermined, the response proceeds as if the maximum plausible scope applies.

An investigation that concludes "we cannot determine which records were accessed" must be treated as "all records may have been accessed" for notification purposes. Narrowing later is straightforward; a notification that understated the scope has to be retracted and reissued, which destroys the credibility of everything else said about the incident.

---

# 6. Containment

## 6.1 The Principle

Stop ongoing harm. Accept degraded service. Do not wait for understanding.

## 6.2 Universal Actions

| Action | When |
|--------|------|
| Preserve evidence — snapshot logs, capture state | Always, before changes |
| Record every action with a timestamp | Always |
| Open a dedicated channel | SEV-1, SEV-2 |
| Update the status page | Any customer-visible impact |

**Preserve before you change.** Restarting a service, rotating a credential, or clearing a cache destroys state an investigation needs. A snapshot takes a minute and its absence cannot be recovered.

## 6.3 Account Compromise — T3

```
① Revoke every session for the account
       AUTHENTICATION.md §8.4 · effective on the next request
② Denylist every sid
       JWT.md §9.3
③ Suspend the account if the attacker retains credentials
       account state is checked per request · AUTHENTICATION.md §7.6
④ Notify the account owner by email
⑤ Review that account's audit events for actions taken
⑥ If data was accessed, scope per §5.4
```

Step ③ is effective within one request cycle because `AUTHENTICATION.md` §7.6 re-checks account state on every request — the reason that per-request query cost is paid.

## 6.4 Credential or Key Exposure — T9

| Exposed | Containment |
|---------|-------------|
| `DATABASE_URL` | Rotate immediately; restart; short outage accepted |
| `JWT_SECRET_KEY` | Emergency rotation; all access tokens fail; clients refresh |
| `REDIS_URL` | Rotate; sessions survive |
| `STORAGE_ACCESS_KEY` | Rotate; artifacts unaffected |
| `STORAGE_ENCRYPTION_KEY` | **Do not discard** — see §6.5 |
| AI provider key | Revoke at the provider; rotate |
| `SMTP_PASSWORD` | Rotate; review sent mail for abuse |
| `WEBHOOK_SIGNING_KEY` | Rotate; notify subscribers |
| Any secret found in a repository | Rotate; the history rewrite is not the remedy |

`SECRETS_MANAGEMENT.md` §12.3 holds the procedures. §12.4: a pushed secret is public, and rewriting history does not un-publish it.

## 6.5 The Storage Key Exception

`ENCRYPTION.md` §8.8. Discarding the old key-encrypting key before every wrapped data key is rewrapped makes those artifacts permanently unreadable.

```
① Generate a new KEK
② Rewrap every data key at elevated priority
③ Only then destroy the old KEK
```

The exposed key remains valid during the rewrap window. That is an accepted, documented risk — the alternative is destroying customer reports as a security response, which is a worse outcome than a bounded exposure window.

## 6.6 SSRF Reaching Internal Services — T1

```
① Suspend the originating account
② Identify the internal service reached
③ Verify worker egress restrictions — the control that should have held
       ../10_DEPLOYMENT/ARCHITECTURE.md
④ Rotate any credential the reached service holds
⑤ Add the bypass payload to the URL corpus
       VERIFICATION.md §6.3
⑥ Review website.blocked_url_target and scan.target_now_private history
       for other attempts by the same or other accounts
```

Step ③ is the important one. A successful SSRF means both the application validation and the network segmentation failed, and `INPUT_VALIDATION.md` §6.6 identifies segmentation as the control that contains what validation misses.

## 6.7 Cross-Tenant Access — T4

```
① Identify the mechanism — a missing predicate, a cursor flaw, a cache leak
② Disable the affected endpoint if a fix is not immediate
       a 503 on one endpoint beats continued disclosure
③ Scope: which tenants' data was reached
④ Preserve the audit records establishing scope
⑤ Fix
⑥ Extend the generated cross-tenant sweep to cover the mechanism
       AUTHORIZATION.md §15.1
⑦ Notify affected tenants — §8
```

Step ② is a decision the Commander must be willing to make. A disabled endpoint is a visible, explainable degradation; continued cross-tenant disclosure while a fix is developed is not.

## 6.8 Evidence Disclosure — T6

The threat where the harmed parties are not customers.

```
① Contain the disclosure path
② Determine which findings' evidence was exposed
③ Determine which customers own those findings
④ Determine whether the evidence contained third-party secrets
       redaction should have removed them — PRIVACY.md §6
⑤ Notify affected customers with specifics
⑥ Advise those customers to rotate any credential the evidence described
       they are the controller of that data — PRIVACY.md §3.1
⑦ Review why redaction did not cover the value; extend the patterns
```

Step ⑥ is the mechanism by which third parties are protected: InspectWP notifies the customer, who is the controller and who has the relationship with the third party. §8.4 develops this.

## 6.9 Platform Used as an Attack Amplifier — T5

```
① Suspend the accounts involved
② Cancel queued scans against the targeted domain
③ Verify the per-domain ceiling — it should have held
       RATE_LIMITING.md §7
④ Determine whether the target experienced impact
⑤ If so, notify the target — §8.5
⑥ Review the domain-registration signal history
       it should have warned earlier — AUDIT_LOGGING.md §10.3
```

Step ⑤ is unusual and correct. If InspectWP contributed to a third party's degradation, that party is owed an explanation regardless of whether they are a customer — and `../00_OVERVIEW/00_PROJECT_VISION.md` §13's commitment to respecting website availability is not satisfied by a limit that failed silently.

## 6.10 Audit Chain Break — T10

```
① Preserve the current chain state
② Compare against the externally recorded head
       AUDIT_LOGGING.md §8.5
③ Head matches?
       ├── yes ──► the break is internal · corruption or a bug · SEV-2
       └── no  ──► records were rewritten · SEV-1 · assume database compromise
④ Identify the sequence range affected
⑤ Treat every audit-derived conclusion in that range as unreliable
⑥ If SEV-1: rotate all credentials, scope from external sources
```

Step ② is why `AUDIT_LOGGING.md` §8.5 records the head externally. Without it, an attacker with database control could rewrite everything and recompute a consistent chain, and this step would find nothing wrong.

---

# 7. Eradication and Recovery

## 7.1 Eradication

| Step |
|------|
| Identify the root cause, not the symptom |
| Remove the vulnerability |
| Remove any attacker-established persistence |
| Rotate every credential the attacker could have reached |
| Verify no unauthorized configuration or data change remains |
| Add an assertion covering the specific failure |

## 7.2 Rotate Broadly, Not Narrowly

If an attacker had application-level access, every secret the application can read is potentially compromised — not only the one that was obviously used.

`SECRETS_MANAGEMENT.md` §4 lists the full inventory. Rotating one credential when the attacker could read the whole environment leaves them access after the incident is declared resolved, which is the worst possible outcome of a well-run response.

## 7.3 The Assertion Is Part of Eradication

`VERIFICATION.md` §13's rule extended into incident response: the incident is not eradicated until an assertion exists that would have caught it.

Otherwise the same failure recurs after a refactor, and the postmortem's action items are the only thing preventing it — which is to say nothing prevents it.

## 7.4 Recovery

| Step |
|------|
| Restore full service |
| Verify controls are functioning — run the security suite |
| Verify audit chain integrity |
| Confirm no residual attacker access |
| Monitor at elevated attention for 7 days |
| Update the status page |

## 7.5 Restoring From Backup Requires Re-Applying Deletions

`PRIVACY.md` §8.3: a restore may reintroduce data that was deleted after the backup was taken.

Pending deletions must be re-applied after any restore. Otherwise a recovery action silently violates a customer's erasure request, and the violation is invisible.

---

# 8. Notification

## 8.1 Timelines

| Audience | Trigger | Timeline |
|----------|---------|----------|
| Status page | Any customer-visible impact | Immediate |
| Affected customers | Confirmed unauthorized access to their data | 24 hours |
| All customers | Platform-wide incident | 24 hours |
| Supervisory authority | A personal data breach | **72 hours** — GDPR Article 33 |
| Affected data subjects | High risk to rights and freedoms | Without undue delay — Article 34 |
| A scanned third party | InspectWP contributed to impact on them | 48 hours |
| Researcher | Their report | Per §10 |

## 8.2 What a Notification Contains

| Include | Exclude |
|---------|---------|
| What happened, in plain language | Speculation about attribution |
| Which of the customer's data was affected | Details enabling reproduction, pre-fix |
| When it occurred and when it was detected | Internal system names |
| What has been done | Blame |
| What the customer should do | Reassurance not supported by evidence |
| How to get more information | — |

## 8.3 Notifications State Uncertainty Plainly

If scope is undetermined, the notification says so.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment not to exaggerate cuts both ways: it forbids overstating a finding's severity, and it forbids understating an incident's scope. "We are still determining which records were accessed" is a worse message than a bounded scope and a better one than a bound that later turns out to be wrong.

§5.5 is the operational form of this: an undetermined scope is treated as the maximum plausible scope.

## 8.4 The Third-Party Case

The obligation most SaaS incident plans do not have.

A breach of finding evidence may disclose personal data and credentials belonging to people who are not InspectWP's customers — the third category in `PRIVACY.md` §4.3.

| Position |
|----------|
| The customer is the controller of their site's contents — `PRIVACY.md` §3.1 |
| InspectWP is the processor |
| InspectWP notifies the customer with specifics about what evidence was exposed |
| InspectWP advises the customer to rotate any credential the evidence described |
| The customer holds the relationship with, and the obligation to, the third party |
| InspectWP supports the customer's notification with whatever detail they need |

InspectWP cannot notify the third party directly — it does not know who they are beyond what evidence captured, and contacting them would itself be a disclosure. Supporting the controller's notification is the correct and the only available path.

## 8.5 Notifying a Scanned Website

If InspectWP's platform contributed to degradation of a website it scanned, that website's operator is notified within 48 hours.

They are not a customer. They have no contract. `../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits the platform to respecting website availability, and a commitment that produces no obligation when it is broken is not a commitment.

The notification states what happened, what the limits were meant to prevent, and what has changed.

## 8.6 Regulatory Notification Is a 72-Hour Clock From Awareness

Not from confirmation, and not from the end of the investigation. GDPR Article 33 starts the clock at awareness of a breach.

`PRIVACY.md` §12.2 records that formal breach notification tooling is Phase 3 while the procedure exists now. The Communications Lead role in §5.3 exists partly so this deadline has an owner from the moment an incident is declared, rather than being noticed on day three.

---

# 9. Postmortem

## 9.1 Within Five Business Days

Every SEV-1 and SEV-2 gets a written postmortem. SEV-3 gets one if a control failed. SEV-4 gets a tracked issue.

## 9.2 Structure

| Section | Content |
|---------|---------|
| Summary | What happened, in five sentences |
| Impact | Who and what was affected, quantified |
| Timeline | Detection, declaration, containment, eradication, recovery, notification |
| Root cause | The actual cause, not the triggering event |
| Detection | How it was found; how it could have been found sooner |
| Response | What worked; what did not |
| Contributing factors | Everything that made it possible or worse |
| Action items | Owner and date for each |
| Threat model changes | New or revised threats for `SECURITY_ARCHITECTURE.md` §6 |

## 9.3 Blameless, and Specific About Systems

The postmortem identifies systems and processes that permitted the failure, not individuals who made a mistake.

This is not politeness. A blameful postmortem produces defensive accounts, and a defensive account omits the detail that would prevent recurrence. The engineer who understands what happened is the one least likely to say so if saying so is punished.

## 9.4 Every Postmortem Produces at Least One Assertion

Per §7.3. An action item that is only a process change — "be more careful", "add to the checklist" — is not sufficient on its own.

`VERIFICATION.md` §5.2's argument applies: a rule enforced by review holds until the reviewer is busy.

## 9.5 Threat Model Updates Are Mandatory

If the incident involved a threat not in `SECURITY_ARCHITECTURE.md` §6, the threat model is extended and the identifier is added to the affected documents' control tables.

`README.md` §10.2 requires threats to be documented before their controls. An incident is the case where that ordering was violated by reality, and the postmortem is where it is corrected.

## 9.6 Action Items Have Owners and Dates

An action item without both is a wish. `VERIFICATION.md` §11 applies the same rule to manual procedures.

Open items are reviewed monthly until closed.

---

# 10. External Reports

## 10.1 Reporting Channel

`security@inspectwp.com`, published in a `security.txt` file at the well-known location, with a PGP key.

`../02_SCANNER/SCANNER_CATALOG.md` includes checks for a security contact — `README.md` §2.1's standard means InspectWP must have one.

## 10.2 Response Commitments

| Stage | Timeline |
|-------|----------|
| Acknowledgement | 2 business days |
| Initial assessment | 5 business days |
| Status updates | Every 10 business days |
| Fix for Critical or High | 30 days |
| Fix for Medium or Low | 90 days |
| Coordinated disclosure | After the fix, by agreement |

## 10.3 Good-Faith Research Is Not Pursued

Researchers acting in good faith — testing only their own accounts, not exfiltrating data beyond what proves the issue, not degrading service, reporting privately — will not face legal action.

`../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical framing applies inward as well: a platform that scans other people's websites and threatens the people who examine it would be inconsistent.

## 10.4 A Researcher Report Follows the Same Lifecycle

Triaged, classified, and if it warrants an incident, declared as one. `VERIFICATION.md` §6.3 adds the payload to the relevant corpus.

A report is a detection source that happens to arrive by email rather than through monitoring. Treating it as a separate, lesser track is how a valid report sits unactioned for months.

---

# 11. Exercises

## 11.1 Semi-Annual Tabletop

| Scenario | Exercises |
|----------|-----------|
| Leaked database credential | §6.4, broad rotation, scoping, notification |
| Cross-tenant disclosure via a code defect | §6.7, endpoint disablement, customer notification |
| Evidence exposure | §6.8, the third-party notification path |
| SSRF reaching internal services | §6.6, segmentation verification |
| Audit chain break | §6.10, the external head comparison |
| Platform used against a third party | §6.9, notifying a non-customer |

## 11.2 What the Exercises Actually Test

Not the technical controls — `VERIFICATION.md` asserts those.

They test the human path: whether the on-call engineer can find this document, whether the escalation contact answers, whether the Commander is comfortable disabling an endpoint, whether anyone knows where the external audit head is recorded, and whether the notification deadlines are tracked from declaration.

`VERIFICATION.md` §11.2 names this as the procedure most likely to be skipped and the one whose absence is discovered at the worst moment.

## 11.3 Rotation Is Practised Quarterly Regardless

`SECRETS_MANAGEMENT.md` §12.2 and `JWT.md` §8.5. Scheduled rotation is the rehearsal for emergency rotation.

An emergency procedure performed for the first time during an incident is untested, and the failure mode is discovering mid-incident that a step does not work.

---

# 12. Rules

| Rule |
|------|
| Containment precedes investigation |
| Evidence is preserved before any changing action |
| Severity is raised on uncertainty, never lowered |
| A broken audit chain is SEV-1 until explained |
| Every incident has a single Incident Commander |
| For SEV-1 and SEV-2 the Commander is not the Technical Lead |
| Every action is recorded with a timestamp |
| An undetermined scope is treated as the maximum plausible scope |
| Credentials are rotated broadly, not narrowly |
| An exposed storage KEK is retained until rewrapping completes |
| An endpoint is disabled rather than left disclosing data |
| A restore is followed by re-applying pending deletions |
| An incident is not eradicated until an assertion exists that would catch it |
| Notifications state uncertainty plainly |
| Regulatory notification runs from awareness, not confirmation |
| Third-party evidence disclosure is notified via the customer as controller |
| A scanned website affected by the platform is notified within 48 hours |
| Postmortems are blameless and specific about systems |
| Every postmortem produces at least one assertion |
| A threat not in the threat model is added by the postmortem |
| Action items have an owner and a date |
| Good-faith researchers are not pursued |
| A researcher report follows the same lifecycle as any detection |
| Tabletop exercises run semi-annually |
| Rotation procedures are practised quarterly |

---

# 13. Summary

This is the document for after prevention failed, and its ordering reflects a hard-won operational fact: containment comes before investigation. Understanding the root cause is necessary and not urgent; stopping ongoing exfiltration is urgent. The most common failure in incident response is investigating thoroughly while an attacker remains active.

Two classification rules do disproportionate work. Severity is **raised** on uncertainty rather than lowered, because an over-classified incident wastes attention while an under-classified one means the attacker operates longer, notification is late, and the postmortem has to explain why signals were dismissed. And a broken audit chain is SEV-1 until explained — the benign causes are established by investigation, not assumed, because downgrading later costs a few hours while the reverse mistake costs the ability to trust the record of everything that happened.

Three containment steps are counter-intuitive and correct. Preserve state before changing anything, because restarting a service or rotating a credential destroys what the investigation needs and a snapshot takes a minute. Rotate credentials **broadly** rather than narrowly, because an attacker with application-level access could read the whole environment, and rotating only the obviously-used secret leaves them access after the incident is declared resolved. And an exposed storage key-encrypting key is *retained* until every wrapped data key is rewrapped — destroying it immediately would make customer reports permanently unreadable, which is a data-loss event caused by a security response.

The notification obligations extend past the customer base in two ways most SaaS plans never have to consider. Evidence disclosure may harm people who are not InspectWP's customers, and since they cannot be contacted directly — the platform does not know who they are, and contacting them would itself be a disclosure — the path is to notify the customer with specifics and advise credential rotation, because the customer is the controller and holds the relationship. And if the platform contributed to degrading a website it scanned, that operator is notified within 48 hours despite having no contract and no account, because a commitment to respecting website availability that produces no obligation when broken is not a commitment.

Two rules keep the process from decaying. An incident is not eradicated until an assertion exists that would have caught it — otherwise the same failure recurs after a refactor and only the postmortem's action items prevent it, which is to say nothing does. And postmortems are blameless not out of politeness but because a blameful one produces defensive accounts, and a defensive account omits exactly the detail that would prevent recurrence.

Finally, the exercises test what no automated assertion can: whether the on-call engineer can find this document, whether the escalation contact answers, whether the Commander will actually disable an endpoint, and whether anyone remembers where the external audit chain head is recorded. That is the procedure most likely to be skipped and the one whose absence is discovered at precisely the worst moment.

---

# 14. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `PASSWORD_POLICY.md`
- `JWT.md`
- `API_SECURITY.md`
- `RATE_LIMITING.md`
- `INPUT_VALIDATION.md`
- `SQL_INJECTION.md`
- `XSS.md`
- `HEADERS.md`
- `SECRETS_MANAGEMENT.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../10_DEPLOYMENT/ARCHITECTURE.md`
- `../10_DEPLOYMENT/MONITORING.md`
- `../10_DEPLOYMENT/BACKUPS.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Incident Response specification |
