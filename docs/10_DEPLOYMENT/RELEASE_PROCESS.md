# InspectWP - Release Process

**Project:** InspectWP  
**Document:** Git Workflow, Versioning, and Release Management  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`CI_CD.md` specifies the mechanics of deploying. This document specifies the human process around it: how work reaches `main`, how versions are assigned, who approves a production release, and what happens when one goes wrong.

Two constraints from elsewhere shape it more than anything else.

`README.md` §2.2 identifies production approval as the one human decision in an otherwise automated pipeline — the gates establish that nothing *known* is broken, and they cannot establish that this is a good moment to deploy.

And `CI_CD.md` §9.3's rollback safety depends entirely on a rule enforced here: **a release must contain only additive migrations to be rollback-eligible**. That is a release-planning constraint rather than a deployment one, and §8 is where it lives.

---

# 2. Scope

## In Scope

- Git workflow and branch model
- Commit conventions
- Pull request requirements
- Versioning
- The changelog
- Release preparation and validation
- Approval
- Rollback decisions
- Hotfixes
- Version identifier coordination

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Deployment mechanics | `CI_CD.md` |
| CI gates | `../09_TESTING/CI_PIPELINE.md` |
| Definition of Done | `../09_TESTING/TEST_STRATEGY.md` §9 |
| Incident procedure | `../08_SECURITY/INCIDENT_RESPONSE.md` |
| Readiness checklist | `PRODUCTION_CHECKLIST.md` |

---

# 3. Git Workflow

## 3.1 Trunk-Based With Short-Lived Branches

```
main ──●──●──●──●──●──●──●──●──►  always deployable
        \        /  \     /
         ●──●──●     ●──●         feature branches · hours to days
```

| Property | Value |
|----------|-------|
| Long-lived branches | **None** |
| Branch lifetime | Hours to a few days |
| Merge strategy | Squash |
| `main` state | Always deployable |
| Release branches | Only for a hotfix against a released version — §9 |

## 3.2 Why Not GitFlow

A `develop` branch plus release branches would add two merge points and a persistent divergence between what is tested and what is deployed.

`CI_CD.md` §3.1 deploys every green `main` build to staging, which means staging continuously reflects `main`. A `develop` branch would make staging reflect something that is not what will be released, and `../09_TESTING/TEST_STRATEGY.md` §5.1's requirement that staging be production-equivalent would lose its meaning.

## 3.3 Branches Are Short-Lived Because Long Branches Diverge

A branch open for two weeks accumulates conflicts and — more importantly — is tested against a `main` that no longer exists.

`../09_TESTING/CI_PIPELINE.md` §9's twelve-minute pull request budget exists partly to make frequent small merges practical. A forty-minute check produces batching, and batching produces long branches.

## 3.4 Squash Merge

One commit per pull request on `main`.

| Benefit |
|---------|
| `main` history is a list of changes, not of intermediate states |
| A revert reverts one commit |
| Bisecting is meaningful |
| The commit message is the pull request description, reviewed |

`CI_CD.md` §4.2 tags images by the `main` commit SHA, so one commit per change means one image per change.

## 3.5 `main` Is Protected

| Rule |
|------|
| No direct pushes |
| Pull request required |
| One approving review minimum |
| Two for a change touching auth, authz, secrets, crypto, or an outbound path |
| All CI gates passing |
| Branch up to date with `main` before merge |
| Force push disabled |
| Deletion disabled |

## 3.6 Two Reviewers for Security-Adjacent Changes

`ADR-019` requires a security review for a feature touching authentication, authorization, secrets, cryptography, or an outbound request path.

`../09_TESTING/TEST_STRATEGY.md` §10.3 additionally requires security engineering to review security *assertions*, because the property-versus-implementation distinction is genuinely hard to see from inside the code you just wrote.

The second reviewer is that review, made structural rather than remembered.

---

# 4. Commits

## 4.1 Conventional Commits

```
<type>(<scope>): <subject>

<body>

<footer>
```

| Type | Use | Version Impact |
|------|-----|----------------|
| `feat` | A new capability | Minor |
| `fix` | A defect fix | Patch |
| `perf` | A performance improvement | Patch |
| `refactor` | No behaviour change | Patch |
| `docs` | Documentation only | None |
| `test` | Tests only | None |
| `build` | Build or dependency | Patch |
| `ci` | Pipeline | None |
| `chore` | Maintenance | None |
| `security` | A security fix | Patch, or minor — §4.4 |

## 4.2 Scopes Match the Documentation Structure

`api`, `scanner`, `frontend`, `ai`, `reports`, `security`, `db`, `deploy`, `testing`.

The same divisions as `docs/`, so a change's scope indicates which documentation must be updated — `../09_TESTING/TEST_STRATEGY.md` §9.3 makes documentation part of Done.

## 4.3 Breaking Changes Are Declared in the Footer

```
feat(api): replace scan status enum values

BREAKING CHANGE: ScanStatus.PENDING renamed to ScanStatus.QUEUED.
Clients matching on status strings must update.
```

`../04_API/VERSIONING.md` §7 defines what constitutes an API breaking change, and `../09_TESTING/API_TESTING.md` §12.2's contract diff gate fails without an approved version decision.

The footer is what makes §5.4's version bump automatic rather than a judgement call at release time.

## 4.4 A `security` Commit May Not Describe the Vulnerability

`../08_SECURITY/INCIDENT_RESPONSE.md` §10.2's coordinated disclosure: a fix ships before the details are published.

```
security(api): tighten filter field validation

Hardens the filter allowlist enforcement path.
Details withheld pending coordinated disclosure. Ref: SEC-2026-004.
```

The reference points to an internal record. The commit is honest about withholding rather than misleading about what changed — a commit message claiming a refactor while fixing an exploitable defect would make the history untrustworthy.

## 4.5 Commit Messages Reference Documentation, Not Tickets Alone

A ticket number is opaque once the tracker changes. A reference to `../08_SECURITY/INPUT_VALIDATION.md` §6.5 remains meaningful.

Both are included where a ticket exists; the documentation reference is what survives.

---

# 5. Versioning

## 5.1 Semantic Versioning

`MAJOR.MINOR.PATCH`.

| Increment | Trigger |
|-----------|---------|
| **MAJOR** | An API breaking change, or a data model change requiring customer action |
| **MINOR** | A new capability, backward-compatible |
| **PATCH** | A fix, performance, or refactor |

## 5.2 The Platform Version Is Not the API Version

Two independent identifiers, and conflating them is a common mistake.

| Identifier | Meaning | Owner |
|------------|---------|-------|
| Platform version | `2.4.1` — this deployment | This document |
| API version | `v1` — the URL path | `../04_API/VERSIONING.md` |

`../04_API/VERSIONING.md` keeps `v1` stable across many platform releases. A platform MAJOR bump does not imply an API version bump, and an API version bump would be a MAJOR platform change.

## 5.3 Nine Version Identifiers Are Tracked Separately

The most consequential section here.

| Identifier | Governs | Incremented By |
|-----------|---------|----------------|
| `knowledge_base_version` | Remediation guidance | A KB entry change |
| `rule_version` | One rule's detection logic | That rule changing |
| `rule_set_version` | The rule catalogue and severities | A rule added, removed, or re-severitied |
| `scanner_version` | Scanner behaviour | Scanner engine changes |
| `score_algorithm_version` | Security score computation | The algorithm or default weights |
| `priority_algorithm_version` | Finding priority ordering | That algorithm |
| `report_version` | Report structure | A report's section model |
| `generator_version` | Report rendering | Renderer changes |
| `prompt_version` | AI prompt templates | A template change |

## 5.4 Version Bumps Are Enforced, Not Remembered

`../09_TESTING/REGRESSION_TESTING.md` §4.5 asserts it automatically: a baseline change without the corresponding version increment fails the build.

```python
if committed_severity_map != current_severity_map:
    assert CURRENT_RULE_SET_VERSION > committed["rule_set_version"]
```

The human step in `../09_TESTING/REGRESSION_TESTING.md` §4.1 — a recorded justification in the pull request — is exactly what gets skipped under deadline pressure, so the arithmetic check exists alongside it.

## 5.5 Version Pinning Is What Makes Historical Data Honest

`../09_TESTING/REGRESSION_TESTING.md` §4.4 and `../03_DATABASE/scan_sessions.md`.

A scan from March was assessed under March's rules. If a rule's severity is raised in July, the March scan must not retroactively display the new severity — that would silently rewrite history and make a trend chart meaningless.

`../07_REPORTS/REPORT_ENGINE.md` regenerates a report using the versions pinned on its scan session. So these nine identifiers are not release bookkeeping; they are what allows a customer to be told the same thing in September that they were told in March.

## 5.6 A Knowledge Base Change Is a Release Event

`ADR-009` versions the knowledge base, and `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` provides remediation guidance.

Correcting an entry changes what the platform tells customers to do. `../09_TESTING/REGRESSION_TESTING.md` §8.2: a report generated in March cited March's guidance, and if the entry is corrected in July, the March report regenerating with July's text is no longer a record of what the customer was told.

So a KB-only change gets a MINOR platform version, a `knowledge_base_version` increment, and a changelog entry — not a `chore`.

## 5.7 Tags

```
v2.4.1
```

Annotated, on `main`, at the released commit. `CI_CD.md` §4.2's SHA-tagged images are the deployment identity; the semantic tag is the human-readable pointer.

---

# 6. Approval

## 6.1 What Approval Confirms

```
All automated gates pass                CI_CD.md §6
      │
      ▼
The release candidate is ELIGIBLE
      │
      ▼
A named approver confirms:
      │
      ├── the change set is understood
      ├── the timing is acceptable        §6.3
      ├── the rollback path is clear      §8
      ├── someone is available to respond §6.4
      └── customer communication, if needed
      │
      ▼
APPROVED · CI_CD.md §7 proceeds
```

## 6.2 Eligible Is Not Approved

`README.md` §2.2 and `../09_TESTING/CI_PIPELINE.md` §11.4.

Every automated gate passing establishes that nothing known is broken. It says nothing about whether now is a good time — which is a question about people, calendars, and customer context rather than about code.

## 6.3 Timing Constraints

| Do Not Deploy | Reason |
|---------------|--------|
| Friday afternoon | Nobody available for the weekend |
| Immediately before a holiday period | Same |
| During an active incident | An additional variable |
| During a scheduled maintenance window for a dependency | Attribution becomes ambiguous |
| Within one hour of a previous deployment | The monitoring window has not closed |

## 6.4 The Last Constraint Prevents Overlapping Monitoring Windows

`CI_CD.md` §8.5's one-hour elevated monitoring window.

Deploying again within it means a regression cannot be attributed to either release. §6.3's constraint exists so the attribution stays clean — which matters most when the second deployment is a fix for something the first introduced.

## 6.5 The Approver Is Not the Author for a Significant Release

For a patch containing a single fix, self-approval is acceptable.

For a MINOR or MAJOR release, or any release touching auth, authz, secrets, crypto, or an outbound path, the approver is someone other than the author.

`../08_SECURITY/INCIDENT_RESPONSE.md` §5.3's role separation makes the same argument for incidents: someone deep in the change is not evaluating whether it should ship.

## 6.6 Approval Is Recorded

Who, when, and which SHA. `../08_SECURITY/AUDIT_LOGGING.md` §5.5 records deployment as a security-operations event.

An approval that exists only as a button click in a pipeline UI is lost when the pipeline is migrated.

---

# 7. Release Preparation

## 7.1 The Sequence

```
① Confirm main is green and staging is current
② Review the commits since the last release
③ Determine the version increment            §5.1
④ Verify version identifier increments        §5.3
⑤ Generate and review the changelog           §7.3
⑥ Confirm documentation is updated
⑦ Check for destructive migrations            §8
⑧ Confirm a rollback path exists
⑨ Verify a fresh backup                       BACKUPS.md §9
⑩ Tag the release
⑪ Request approval                            §6
```

## 7.2 Step ② Is a Review, Not a Formality

Reading the commits since the last release is how a release note is written and how an unexpected change is caught.

A release assembled without anyone reading its contents is a release nobody can describe when something goes wrong — and `../08_SECURITY/INCIDENT_RESPONSE.md` §5.4's scoping begins with "what changed".

## 7.3 The Changelog Is Generated Then Edited

Generated from conventional commits, then edited for the audience.

```markdown
## 2.4.0 — 2026-07-31

### Added
- Findings can be filtered by confidence level. (#412)
- Verification reports show the delta against the previous scan. (#419)

### Changed
- **Scoring**: Medium-severity findings now carry slightly less weight.
  Existing scans retain their original scores; new scans use
  `score_algorithm_version` 1.1. (#425)

### Fixed
- Report generation no longer fails when a scan contains zero findings. (#421)

### Security
- Filter field validation hardened. (SEC-2026-004)

### Internal
- Scan worker concurrency raised to 16 following load testing. (#428)
```

## 7.4 A Scoring Change Says What Happens to Existing Data

The entry under **Changed** is the pattern.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment not to exaggerate applies to release communication. A customer whose score moves needs to know why, and `../09_TESTING/REGRESSION_TESTING.md` §6.2 explains the alternative: support has no way to explain a score that shifted from 68 to 61 with no change to the customer's website.

Stating that existing scans retain their original scores is the reassurance that matters, and it is only true because of §5.5's version pinning.

## 7.5 A Security Entry Names the Reference, Not the Vulnerability

§4.4's reasoning, applied to the changelog.

`../08_SECURITY/INCIDENT_RESPONSE.md` §10.2's coordinated disclosure means details follow the fix. The entry confirms a security fix shipped without providing a roadmap for anyone who has not upgraded.

## 7.6 Internal Changes Are Listed Separately

Worker concurrency, dependency updates, and pipeline changes affect nobody's usage and belong in the record.

Omitting them entirely makes the changelog an incomplete history; mixing them with customer-facing changes makes it unreadable.

---

# 8. Rollback Planning

## 8.1 Rollback Eligibility Is Determined Before Release, Not During an Incident

The section that makes `CI_CD.md` §9 work.

| Contains | Rollback |
|----------|----------|
| Only additive migrations | **Safe** — deploy the previous SHA |
| A destructive migration | **Coordinated** — `CI_CD.md` §9.4 |
| No migration | Safe |
| A data backfill | Safe if idempotent and additive |

## 8.2 Additive Migrations Only, In Any Rollback-Eligible Release

`DATABASE.md` §5.4's classification.

| Additive | Destructive |
|----------|-------------|
| Add a nullable column | Drop a column |
| Add a table | Drop a table |
| Add an index | Rename a column |
| Add a satisfied constraint | Narrow a type |
| Add an enum value | Remove an enum value |
| Widen a type | `NOT NULL` without a default |

## 8.3 Destructive Changes Are Split Across Releases

`DATABASE.md` §7.1's two-phase sequence, and it is a **release planning** decision rather than a migration one.

```
Release N     · the application stops using the column · the column remains
Release N+1   · a migration drops the column
```

Both releases are individually rollback-safe. `DATABASE.md` §7.3 notes a rename takes four releases, which is the cost of zero-downtime deployment and the reason careful naming matters up front.

## 8.4 Check Identifiers Are Never Renamed

`../09_TESTING/REGRESSION_TESTING.md` §5.4 makes it a rule rather than a four-release cost.

`../03_DATABASE/finding_instances.md` stores check identifiers on historical findings, and `../02_SCANNER/SCANNER_CATALOG.md` §12 maps them to knowledge base entries. Renaming would orphan every historical finding — a data-integrity problem rather than a migration one.

## 8.5 A Version Identifier Increment Is Not a Rollback Obstacle

Rolling back the application does not roll back a `rule_set_version` recorded on scans that ran during the release.

Those scans keep their pinned version, which §5.5 makes correct: they were assessed under the newer rules and should continue to display that way. The rolled-back application reads the pinned version and resolves the corresponding rule set.

That is precisely what version pinning is for, and it means a rollback does not corrupt data produced during the release.

## 8.6 The Rollback Path Is Stated in the Release Record

Not "we can roll back" but which SHA, and whether any coordination is required.

An approver confirming a rollback path per §6.1 needs something specific to confirm.

---

# 9. Hotfixes

## 9.1 When a Hotfix Is Warranted

| Warranted | Not Warranted |
|-----------|---------------|
| An actively exploited vulnerability | A vulnerability with no exploit |
| Data loss or corruption occurring | A cosmetic defect |
| Platform unavailability | A performance regression within tolerance |
| A wrong finding being reported at scale | A single customer's edge case |
| An expired certificate | An approaching expiry |

## 9.2 A Wrong Finding at Scale Justifies a Hotfix

The entry specific to this product.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4 and `../09_TESTING/README.md` §8.1: a rule firing incorrectly tells customers their websites have weaknesses they do not have. They investigate, may change working configurations, and trust the next report less.

That is not a cosmetic defect. It is the product's central promise failing, and it does not wait for the next scheduled release.

## 9.3 The Process

```
① Declare — an incident if customer-affecting
      ../08_SECURITY/INCIDENT_RESPONSE.md §5
② Branch from the released tag, not from main       §9.4
③ Make the minimal change
④ Full CI gates — no reduction                     §9.5
⑤ Deploy to staging; verify the specific fix
⑥ Release gates: migrations · benchmarks · self-scan
⑦ Expedited approval — still a named human
⑧ Deploy to production
⑨ Post-deployment verification
⑩ Merge the fix forward to main                    §9.6
⑪ Tag as a PATCH
⑫ Postmortem if it was an incident
```

## 9.4 Branching From the Released Tag Rather Than `main`

`main` may contain unreleased changes. A hotfix built from `main` would ship them alongside the fix, unreviewed as a release.

Branching from the tag means the deployed change is the released version plus one minimal fix — which is also what makes the rollback target unambiguous.

## 9.5 CI Gates Are Not Reduced for a Hotfix

`../09_TESTING/CI_PIPELINE.md` §8.4's rule: exceptions are recorded, never configured away.

A hotfix is a change made under pressure by someone who may be tired, which is when the gates matter most. Twelve minutes of CI is not what makes an urgent fix slow.

The self-scan gate in `CI_CD.md` §6.8 also applies — a hotfix that introduced a header regression would otherwise ship it.

## 9.6 The Fix Must Merge Forward to `main`

Step ⑩, and the one most often forgotten.

A hotfix that exists only on a release branch is reintroduced by the next release. `../08_SECURITY/INCIDENT_RESPONSE.md` §7.3 requires an assertion covering the specific failure, and that assertion has to live on `main` to protect anything.

## 9.7 A Hotfix Still Gets a Postmortem If It Was an Incident

`../08_SECURITY/INCIDENT_RESPONSE.md` §9.1: SEV-1 and SEV-2 require a written postmortem within five business days.

`../08_SECURITY/INCIDENT_RESPONSE.md` §9.4 additionally requires every postmortem to produce at least one assertion — an action item that is only a process change is not sufficient, because a rule enforced by review holds until the reviewer is busy.

---

# 10. Fix Forward

## 10.1 A Broken `main` Is Fixed, Not Reverted, by Default

| Situation | Action |
|-----------|--------|
| A test fails and the cause is clear | Fix forward |
| A test fails and the cause is unclear | Revert, then investigate |
| A merge broke a gate for others | Revert immediately |
| A deployment failed on staging | Fix forward |
| A production deployment failed | **Roll back** — `CI_CD.md` §8.4 |

## 10.2 A Broken `main` Blocks Everyone

`../09_TESTING/CI_PIPELINE.md` §11.2 and `CI_CD.md` §3.2: a broken `main` blocks all deployments, not only the commit that broke it.

So the priority is restoring `main` quickly. Reverting is faster and more certain than fixing when the cause is unclear, and the revert can itself be reverted once a proper fix exists.

## 10.3 Production Failures Roll Back Rather Than Fixing Forward

The asymmetry with §10.1.

`CI_CD.md` §8.4: debugging in production while users experience errors is a worse trade than reverting and diagnosing on staging. Rollback is a redeployment of a retained image — fast, low-risk, reversible.

Fixing forward in production means shipping a change that has not been through the release gates.

---

# 11. Release Cadence

## 11.1 Continuous, Not Scheduled

Releases happen when work is ready. There is no fixed weekly or monthly window.

| Consideration | Continuous | Scheduled |
|--------------|-----------|-----------|
| Change set size per release | Small | Large |
| Attribution when something breaks | Clear | Ambiguous |
| Rollback blast radius | Small | Large |
| Pressure to include a change | Low | High — "it has to make the release" |

## 11.2 Small Releases Make Attribution Possible

`CI_CD.md` §8.5's one-hour monitoring window and §8.6's slower regressions both depend on knowing what changed.

A release containing forty commits produces a regression nobody can attribute. A release containing three makes the cause obvious.

## 11.3 The Practical Cadence Is Several Times a Week

`../09_TESTING/CI_PIPELINE.md` §9's twelve-minute pull request budget and §3.3's short-lived branches produce a steady flow rather than batches.

§6.3's timing constraints — no Friday afternoons, no overlapping monitoring windows — are what shape it in practice.

## 11.4 A Documentation-Only Change Still Follows the Process

`ADR-020`'s documentation-first principle makes documentation part of the product.

It gets a pull request, a review, and CI — markdown linting and cross-reference validation are gates in `../09_TESTING/CI_PIPELINE.md` §6.1. It does not get a version bump or a changelog entry unless it corrects something a customer relied on.

---

# 12. Rules

| Rule |
|------|
| Trunk-based with short-lived branches; no long-lived branches |
| `main` is always deployable and is protected |
| Squash merge; one commit per pull request |
| Two reviewers for auth, authz, secrets, crypto, or outbound changes |
| Conventional commits, with scopes matching the documentation structure |
| Breaking changes are declared in the commit footer |
| A `security` commit may withhold details, and says so |
| Commit messages reference documentation, not only tickets |
| The platform version is distinct from the API version |
| **Nine version identifiers are tracked and enforced separately** |
| A baseline change without a version increment fails the build |
| A knowledge base change is a release event, not a chore |
| Eligible is not approved |
| Approval is by a named human and is recorded |
| The approver is not the author for a MINOR, MAJOR, or security release |
| No deployment within one hour of the previous one |
| The changelog is generated then edited for the audience |
| A scoring change states what happens to existing data |
| A security entry names a reference, not the vulnerability |
| **Rollback eligibility is determined before release** |
| A rollback-eligible release contains only additive migrations |
| Destructive changes are split across two releases |
| Check identifiers are never renamed |
| A version identifier increment is not a rollback obstacle |
| The rollback path is stated specifically in the release record |
| A wrong finding at scale justifies a hotfix |
| Hotfixes branch from the released tag, never from `main` |
| CI gates are not reduced for a hotfix |
| A hotfix must merge forward to `main` |
| A broken `main` is fixed forward, or reverted when the cause is unclear |
| A production failure rolls back rather than fixing forward |
| Releases are continuous, not scheduled |

---

# 13. Summary

The release process is trunk-based with short-lived branches, and the reason is that staging continuously reflects `main` — a `develop` branch would make staging reflect something other than what will be released, which would remove the meaning from the requirement that staging be production-equivalent.

The most consequential section is version identifier tracking. Nine identifiers — knowledge base, rule, rule set, scanner, score algorithm, priority algorithm, report, generator, and prompt — are incremented independently of the platform version, and a baseline change without the corresponding increment fails the build rather than relying on someone remembering. These are not release bookkeeping: they are what allows a scan from March to keep displaying the severities that produced it after a rule changes in July. Without them, a severity change would silently rewrite history and make every trend chart meaningless.

That same pinning is what makes rollback safe in a way that is easy to miss. Rolling back the application does not roll back a `rule_set_version` recorded on scans that ran during the release — those scans keep their pinned version and continue to resolve the newer rules correctly. So a rollback does not corrupt data produced during the release.

**Rollback eligibility is determined before release, not during an incident.** A release containing only additive migrations can be rolled back by redeploying the previous image; a destructive migration requires coordination. So destructive changes are split across two releases — the application stops using a column in release N, and release N+1 drops it — making both individually rollback-safe. That is a release-planning decision rather than a migration one, and it is the constraint the deployment pipeline's rollback path depends on entirely.

Two decisions treat the human step as real rather than ceremonial. Eligible is not approved: every gate passing establishes that nothing known is broken, and says nothing about whether now is a good time — a question about people and calendars. And no deployment happens within an hour of the previous one, so the elevated monitoring windows do not overlap and a regression stays attributable to one release.

One hotfix trigger is specific to this product: **a wrong finding being reported at scale**. A rule firing incorrectly tells customers their websites have weaknesses they do not have, costs them investigation time, and spends trust that later correct findings do not recover. That is the central promise failing, not a cosmetic defect, and it does not wait for the next scheduled release. Hotfixes branch from the released tag rather than from `main` — so the deployed change is the released version plus one minimal fix — and they run the full CI suite unreduced, because a hotfix is a change made under pressure by someone who may be tired, which is when gates matter most.

Finally, the asymmetry between fixing forward and rolling back. A broken `main` is fixed forward because it blocks every deployment, and reverting is the faster path only when the cause is unclear. A broken production deployment rolls back, because debugging live while users experience errors is a worse trade than reverting and diagnosing on staging.

---

# 14. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DATABASE.md`
- `BACKUPS.md`
- `MONITORING.md`
- `CI_CD.md`
- `PRODUCTION_CHECKLIST.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/finding_instances.md`
- `../04_API/VERSIONING.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/README.md`
- `../09_TESTING/TEST_STRATEGY.md`
- `../09_TESTING/API_TESTING.md`
- `../09_TESTING/REGRESSION_TESTING.md`
- `../09_TESTING/CI_PIPELINE.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Release Process specification |
