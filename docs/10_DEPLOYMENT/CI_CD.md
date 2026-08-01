# InspectWP - CI/CD

**Project:** InspectWP  
**Document:** Continuous Delivery Pipeline  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../09_TESTING/CI_PIPELINE.md` covers verification: linting, tests, coverage, static analysis, and the gates that block a merge. This document covers what happens after a build is green — building images, deploying, and rolling back.

The handoff point is `../09_TESTING/CI_PIPELINE.md` §11.1: a passing `main` build makes a commit *eligible* for staging. Everything from there is specified here.

Three release gates cannot run in CI at all, because they require a deployed candidate:

- **Migration testing** on a production-sized dataset — `DATABASE.md` §5.6.
- **The self-scan**, where InspectWP scans its own staging domains — `../08_SECURITY/VERIFICATION.md` §4.
- **Performance benchmarks** against a deployed instance.

Those three sit in this pipeline, and §6 is where they run. And `README.md` §2.2's one human decision — production approval — is the step that no gate replaces.

---

# 2. Scope

## In Scope

- Pipeline stages after CI
- Image building and tagging
- Environment promotion
- Deployment mechanics
- The release gates that require a deployment
- Rollback
- Migration coordination
- Deployment verification
- Secrets in the pipeline
- Failure handling

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Test and static analysis gates | `../09_TESTING/CI_PIPELINE.md` |
| Git workflow, versioning, approval | `RELEASE_PROCESS.md` |
| Image construction | `DOCKER.md` |
| Service topology | `ARCHITECTURE.md`, `DOCKER_COMPOSE.md` |
| Readiness checklist | `PRODUCTION_CHECKLIST.md` |

---

# 3. Pipeline Overview

```
Pull request
      │  ../09_TESTING/CI_PIPELINE.md §5 · ≤12 min
      ▼
Merge to main
      │  full gating suite + E2E + security suite · ≤20 min
      ▼
── HANDOFF ── main build green
      │
      ▼
Build and push images                     §4 · ~6 min
      │
      ▼
Deploy to staging                         §5 · ~4 min
      │
      ▼
Staging health verification               §5.6
      │
      ▼
Release gates requiring a deployment      §6 · ~25 min
      │  migrations · benchmarks · SELF-SCAN
      ▼
Release candidate marked eligible
      │
      ▼
── HUMAN APPROVAL ──                      RELEASE_PROCESS.md §6
      │
      ▼
Deploy to production                      §7 · ~4 min
      │
      ▼
Post-deployment verification              §8
      │
      ▼
Elevated monitoring, 1 hour               §8.5
```

## 3.1 Staging Deployment Is Automatic; Production Is Not

Every green `main` build deploys to staging without intervention.

That is what makes staging a continuous reflection of `main` rather than a snapshot someone remembered to update — and `../09_TESTING/TEST_STRATEGY.md` §5.1's requirement that staging be production-equivalent depends on it being current.

Production requires approval. `../09_TESTING/CI_PIPELINE.md` §11.4: the gates establish that nothing *known* is broken, and they cannot establish that this is a good moment to deploy.

## 3.2 A Broken `main` Blocks All Deployments

Not only the commit that broke it. `../09_TESTING/CI_PIPELINE.md` §11.2.

A broken `main` means the last known-good state is unclear, and deploying from an unclear state is how a rollback target becomes unavailable. `RELEASE_PROCESS.md` §10 covers the fix-forward policy.

## 3.3 The Pipeline Is Version-Controlled

Workflow definitions live in the repository. `README.md` §2.1's reproducibility requirement.

A pipeline configured through a web UI is lost when the CI provider is changed and is invisible in a code review — including changes that weaken a gate.

---

# 4. Image Building

## 4.1 Four Images, Built in Parallel

`DOCKER.md` §3.1: `api`, `frontend`, `worker`, `worker-report`.

Built concurrently with independent caches, so a backend dependency change does not invalidate the frontend layer — `DOCKER.md` §11.5.

## 4.2 Tagged by Commit SHA

```
ghcr.io/inspectwp/api:a3f7b91
ghcr.io/inspectwp/frontend:a3f7b91
ghcr.io/inspectwp/worker:a3f7b91
ghcr.io/inspectwp/worker-report:a3f7b91
```

Plus moving `staging` and `production` tags for human inspection. `DOCKER.md` §9.2: nothing reads the moving tags.

## 4.3 The SHA Is the Deployment Identity

`DOCKER_COMPOSE.md` §6.5 sets `IMAGE_TAG` to the SHA.

| Consequence |
|-------------|
| A restart pulls the same image, not whatever a tag now points to |
| Rollback is deploying a known SHA |
| The running version is unambiguous |
| A concurrent deployment cannot change what a restarting replica gets |

`MONITORING.md` §4.7 returns the SHA from `/health`, which is how §8.2 verifies a deployment reached every replica.

## 4.4 Build Provenance Is Recorded

Each image records the commit SHA, the build timestamp, and the workflow run identifier as OCI labels.

An image in the registry can be traced to the commit and the run that produced it. Without that, "which commit is this image" becomes a guess during an incident — and `../08_SECURITY/INCIDENT_RESPONSE.md` §5.4's scoping depends on knowing what was running.

## 4.5 Frontend Build Arguments Are Public Values Only

`DOCKER.md` §5.2. `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_APP_ENV`.

A build argument persists in image layer metadata and is readable by anyone who can pull the image. `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.2 forbids a secret in an `ARG`, and `../09_TESTING/CI_PIPELINE.md` scans built bundles and image layers.

## 4.6 Images Are Scanned Before Push

`../09_TESTING/SECURITY_TESTING.md` §9. A Critical or High vulnerability blocks the push unless a documented exception exists.

Scanning after push would mean a vulnerable image is available in the registry — and could be deployed by a rollback to that SHA.

## 4.7 The Frontend Build Requires the Target Environment

`NEXT_PUBLIC_` values are inlined at build time, so an image built for staging has staging's API URL baked in.

That means **staging and production use different images from the same commit**. Both are tagged with the SHA plus an environment suffix:

```
ghcr.io/inspectwp/frontend:a3f7b91-staging
ghcr.io/inspectwp/frontend:a3f7b91-production
```

An easy source of confusion, and the alternative — runtime configuration for the client — would require an additional request before the application could function.

---

# 5. Staging Deployment

## 5.1 Sequence

```
Pull images by SHA
      │
      ▼
Run migrations              one-shot · must exit 0    DOCKER_COMPOSE.md §6.7
      │
      ├── non-zero ──► deployment stops · alert
      │
      ▼
Rolling restart: api        one replica at a time · start-first
      │
      ▼
Rolling restart: frontend   start-first
      │
      ▼
Drain and restart: workers  stop-first · up to 180 s   CELERY.md §9
      │
      ▼
Reload Nginx if configuration changed
      │
      ▼
Health verification         §5.6
```

## 5.2 Migrations Run Before the Application Restarts

`ARCHITECTURE.md` §10.1 and `DATABASE.md` §5.3.

Additive migrations are backward-compatible, so the previous version continues working against the new schema during the rolling restart. Starting the API against an un-migrated schema produces errors that look like application defects.

## 5.3 A Failed Migration Stops the Deployment

`DOCKER_COMPOSE.md` §6.9's `service_completed_successfully` condition.

Nothing downstream starts. A partially-migrated schema with a running application is considerably harder to diagnose than a clear migration failure.

## 5.4 API and Frontend Use `start-first`; Workers Use `stop-first`

`DOCKER_COMPOSE.md` §12.2. The asymmetry is deliberate.

| Service | Order | Reason |
|---------|-------|--------|
| `api`, `frontend` | `start-first` | Capacity must not dip |
| `worker-*` | `stop-first` | Concurrency must not briefly double |

`SCALING.md` §6.2's measured concurrency cliff is why: doubling worker concurrency during a deployment would exceed the turnover point and push scan p95 past target — and would momentarily increase concurrent outbound requests, which the per-domain limits would then absorb.

## 5.5 Workers Drain Rather Than Terminate

`CELERY.md` §9.1. A worker receiving `SIGTERM` stops accepting tasks and finishes what it holds, up to 180 seconds.

`ARCHITECTURE.md` §10.3 accepts three minutes per replica. Killing a worker mid-scan re-queues the task, and while `../09_TESTING/LOAD_TESTING.md` §10.3 asserts no duplicate findings result, `ADR-010`'s immutability means a duplicate could not be cleaned up if the idempotency check ever failed.

## 5.6 Health Verification Checks Every Replica

```
For each api replica:
      GET /health          → 200, and version == deployed SHA
For each frontend replica:
      GET /api/health      → 200
For each worker:
      celery inspect ping  → responds
Nginx:
      nginx -t             → valid
External:
      GET https://app.staging.inspectwp.com  → 200
```

## 5.7 A Replica Reporting the Previous SHA Means the Restart Did Not Complete

`MONITORING.md` §4.7. Querying every replica rather than one — a load-balanced request would hit whichever replica answered.

A partially-completed rolling restart leaves the platform serving two versions, which is safe for an additive migration and is not the intended state.

---

# 6. Release Gates Requiring a Deployment

## 6.1 The Three

| Gate | Why It Cannot Run in CI |
|------|------------------------|
| Migration forward and backward | Needs a production-sized dataset |
| Performance benchmarks | Needs a deployed instance |
| **Self-scan** | Needs a running deployment to scan |

## 6.2 Migration Testing

`DATABASE.md` §5.5 and `../09_TESTING/TEST_STRATEGY.md` §7.5.

```
A staging database restored from a production-sized snapshot
      │
      ▼
alembic upgrade head          ── fail ──► blocked
      │
      ▼
Measure lock duration         ── >1 s ──► blocked
      │
      ▼
alembic downgrade -1          ── fail ──► blocked
      │
      ▼
alembic upgrade head          ── fail ──► blocked · not idempotent
      │
      ▼
Verify data integrity
      │
      ▼
Check for invalid indexes     DATABASE.md §9.4
```

## 6.3 Lock Duration Is Measured, Not Assumed

`DATABASE.md` §5.6: a migration that is instant on a hundred rows can lock a table for minutes on a million.

The measurement is what makes the production-sized dataset worth maintaining. Without it, the test confirms the migration *runs* rather than that it runs *acceptably*.

## 6.4 The Downgrade Test Is Not Optional

`RELEASE_PROCESS.md` §8 requires a rollback-eligible release to contain only additive migrations.

A forward migration that works with a broken `downgrade` is a deployment with no escape route. Testing forward, backward, and forward again also verifies idempotency — a migration that fails on a second application would break a retried deployment.

## 6.5 Invalid Index Detection Runs After Migration

`DATABASE.md` §5.7. A `CREATE INDEX CONCURRENTLY` can fail and leave an index marked `INVALID`, which the planner silently ignores.

The query that depended on it reverts to a sequential scan with no error anywhere. `../09_TESTING/INTEGRATION_TESTING.md` §5.4's index assertion catches it in CI; this catches it against real data volumes where `CONCURRENTLY` is actually exercised.

## 6.6 Performance Benchmarks

`../09_TESTING/PERFORMANCE_TESTING.md` §11. Run against the deployed staging instance and compared to a committed baseline.

| Result | Action |
|--------|--------|
| Within ±15% | Pass |
| 15–30% slower | Warn, recorded |
| Over 30% slower | **Blocked** |
| Over 20% faster | Pass, prompts a review — §6.7 |

## 6.7 A Large Improvement Prompts a Review

`../09_TESTING/PERFORMANCE_TESTING.md` §11.3. Not for celebration.

A benchmark that suddenly runs 40% faster often means the work stopped happening — a cache always hitting because a key stopped varying, a query returning fewer rows because a join broke, a rule skipped because a guard inverted. The code still returns something, so no correctness test fails.

## 6.8 The Self-Scan

`../08_SECURITY/VERIFICATION.md` §4 and §10 of `../09_TESTING/SECURITY_TESTING.md`.

```
Register staging domains in a dedicated internal account
      │
      ▼
Full scan: app.staging · api.staging · docs.staging
      │
      ▼
Any Critical or High finding?
      │
      ├── yes ──► RELEASE BLOCKED · recorded as a finding in the platform
      │
      └── no  ──► Medium and Low tracked as issues
```

## 6.9 The Self-Scan Uses the Product's Own Severity Model

`../00_OVERVIEW/01_PRD.md` §9's risk levels, unmodified.

`../08_SECURITY/README.md` §2.1: a product that reports a missing `Content-Security-Policy` on a customer's site while lacking one has no argument to make. Holding the platform to a laxer standard than its own recommendations is the failure this gate exists to prevent.

## 6.10 The Self-Scan Constrains Staging

`../09_TESTING/TEST_STRATEGY.md` §5.1 and `../08_SECURITY/VERIFICATION.md` §4.3.

Because the scan checks TLS, headers, cookies, and exposed paths, staging must match production for all of them. A staging environment with a self-signed certificate produces `SSL-` findings unrelated to the release candidate — the gate fails for irrelevant reasons and is disabled within a month.

`HTTPS.md` §3.1 issues a real certificate for staging for this reason.

## 6.11 Self-Scan Findings Are Recorded in the Platform

`../08_SECURITY/VERIFICATION.md` §4.4. Same severity, same knowledge base entry, same remediation guidance a customer receives.

Not a separate checklist format. It means the tooling gets exercised on a case its authors care about, which surfaces presentation defects no synthetic fixture would.

## 6.12 The Scan Targets Staging, Never Production

Production runs the previous release. Scanning it would verify the wrong thing.

`MONITORING.md` §5.8 makes the complementary point about synthetic monitoring: scans always target InspectWP-controlled infrastructure, never a customer's, because `../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical constraint applies to the platform's own tooling.

---

# 7. Production Deployment

## 7.1 Sequence

Identical to staging — §5.1 — with three additions.

```
Human approval recorded                RELEASE_PROCESS.md §6
      │
      ▼
Pre-deployment: verify a fresh backup   BACKUPS.md §9
      │
      ▼
Pre-deployment: secret fingerprint comparison   §7.3
      │
      ▼
[ staging sequence ]
      │
      ▼
Post-deployment verification            §8
```

## 7.2 A Fresh Backup Is Verified Before Deploying

`BACKUPS.md` §9.1. Not taken — verified as recent and valid.

A deployment that requires a rollback across a migration needs a restore point. `RELEASE_PROCESS.md` §8's additive-only constraint makes that rare, and the backup is the remaining safety net.

## 7.3 Secret Fingerprints Are Compared

`../08_SECURITY/SECRETS_MANAGEMENT.md` §13.4 and `ENVIRONMENT_VARIABLES.md` §8.7.

Each service logs a truncated hash of its critical secrets at startup. If staging and production show the same fingerprint, environment separation has failed and a staging token would authenticate against production.

`PRODUCTION_CHECKLIST.md` §9 makes it a per-deployment step. It runs before deployment because the alternative is discovering it after a staging token works in production.

## 7.4 The Same Images Are Deployed, Except the Frontend

§4.7. Backend images are identical between environments; the frontend differs because `NEXT_PUBLIC_` values are inlined at build time.

A production deployment therefore uses `frontend:a3f7b91-production`, which was built in the same run as the staging variant and has passed the same gates as a build artifact — but has not itself been running on staging.

That is a real gap. It is bounded: the only difference is two inlined string constants, and `../09_TESTING/FRONTEND_TESTING.md` §8's E2E flows exercise the code paths that use them. Recorded rather than glossed over.

## 7.5 Deployment Does Not Coincide With a Migration Requiring Coordination

`DATABASE.md` §7.1's two-phase sequence for destructive changes.

A release containing a destructive migration is deployed with the application already not using the affected column — release N stops using it, release N+1 drops it. So the deployment itself is ordinary; the coordination happened one release earlier.

`RELEASE_PROCESS.md` §8 enforces the sequencing.

---

# 8. Post-Deployment Verification

## 8.1 Immediate Checks

| Check | Failure Action |
|-------|----------------|
| Every replica reports the deployed SHA | Investigate; possible rollback |
| Every health endpoint returns `200` | Rollback |
| External probe succeeds on all domains | Rollback |
| Error rate within baseline over 5 min | Rollback |
| p95 latency within 1.5× baseline | Investigate |
| Beat heartbeat present | Investigate |
| Queue draining | Investigate |
| No invalid index | Fix forward |
| Served certificate valid | Investigate |
| **Worker egress rules effective** | **Rollback** — §8.3 |

## 8.2 SHA Verification Covers Every Replica

§5.7's reasoning. A load-balanced request would hit whichever replica answered, which does not confirm the others.

## 8.3 Worker Egress Verification Is a Rollback Condition

`MONITORING.md` §11.6, `DOCKER_COMPOSE.md` §4.5, `BACKUPS.md` §10.3.

The worker egress firewall rules are host-level, keyed on a named bridge interface. A `docker compose down && up` recreates the network — the named bridges prevent a rule from silently stopping applying, and a rule removed during troubleshooting and not restored produces a fully working platform with **no SSRF containment**.

`../08_SECURITY/INPUT_VALIDATION.md` §6.6's compensating control for DNS rebinding would simply be absent, and nothing errors.

The check attempts a connection from a scan worker to a private address and asserts it is refused. It is a rollback condition rather than an investigation because the gap is a live security exposure.

## 8.4 Failures Roll Back Rather Than Being Debugged Live

The default action for a health or error-rate failure is rollback, not investigation.

`ARCHITECTURE.md` §10.4 makes rollback a redeployment of a retained SHA-tagged image — fast, low-risk, and reversible. Debugging in production while users experience errors is a worse trade than reverting and diagnosing on staging.

## 8.5 Elevated Monitoring for One Hour

Alert thresholds tightened, and the release channel watched.

`MONITORING.md` §5's normal thresholds are set to avoid noise in steady state. A regression introduced by a deployment frequently appears within minutes and below the normal threshold, so the window is deliberately more sensitive.

## 8.6 Some Regressions Take Longer to Appear

Named because the one-hour window would otherwise imply completeness.

| Regression | Appears |
|------------|---------|
| A memory leak | Hours — `../09_TESTING/LOAD_TESTING.md` §4.2's soak profile |
| A slow query on a growing table | Days |
| A scheduled task defect | At the next scheduled run |
| An index bloat effect | Weeks |
| A retention or deletion defect | At the retention boundary |

`OBSERVABILITY.md` §12's fifteen-month metric retention is what makes these attributable to a deployment after the fact.

---

# 9. Rollback

## 9.1 Redeploying a Retained SHA

```
Rollback decision
      │
      ▼
Identify the last known-good SHA
      │
      ▼
Does the current release contain a destructive migration?
      │
      ├── yes ──► §9.4 · coordinated rollback
      │
      ▼ no
Deploy the previous SHA
      │  same sequence: rolling restart, worker drain
      ▼
Post-deployment verification              §8
      │
      ▼
The regression is diagnosed on staging
```

## 9.2 Rollback Is Not a Rebuild

`ARCHITECTURE.md` §10.4 and `DOCKER.md` §9.3: images are tagged by SHA and retained for a year.

Rollback deploys a known tag. It does not revert code, rebuild, or re-run CI — which would take fifteen minutes during an incident and would produce a *different* image from the same source if a dependency floated.

## 9.3 Migrations Are Not Rolled Back by Default

The rollback deploys the previous application version against the current schema.

`RELEASE_PROCESS.md` §8's additive-only constraint is what makes that safe: the previous version does not use the new column, and the new column being present harms nothing.

Running `alembic downgrade` during a rollback is a data-loss risk and is reserved for §9.4.

## 9.4 A Rollback Across a Destructive Migration Requires Coordination

`DATABASE.md` §7.1's two-phase sequence exists to make this unnecessary.

If it becomes necessary anyway:

```
① Declare an incident            ../08_SECURITY/INCIDENT_RESPONSE.md §5
② Stop the application
③ Assess: is a restore required, or is a downgrade sufficient?
④ If a downgrade: alembic downgrade -1 · verify integrity
⑤ If a restore: BACKUPS.md §8.1 · point-in-time to before the migration
⑥ Deploy the previous SHA
⑦ Re-apply pending deletions     BACKUPS.md §6.6
⑧ Verify
```

Step ⑦ is the one most likely to be forgotten: a restore reintroduces data a customer asked to have erased, and the violation is invisible.

## 9.5 Rollback Verification Is the Full Post-Deployment Suite

`../09_TESTING/REGRESSION_TESTING.md` §12.3: a rollback that restores a version nobody verified is a second incident.

The same checks in §8 run against the rolled-back version.

## 9.6 The Rollback Reason Is Recorded

Which SHA, why, what the symptom was, and what will be done differently.

`../08_SECURITY/INCIDENT_RESPONSE.md` §9 requires a postmortem for a SEV-1 or SEV-2, and a rollback is frequently one. Without the record, the same regression ships again.

---

# 10. Secrets in the Pipeline

## 10.1 Sources

| Secret | Source |
|--------|--------|
| Registry credentials | Provider-encrypted CI secrets |
| Deployment SSH key | Provider-encrypted CI secrets |
| Staging environment file | On the staging host, `0600` |
| Production environment file | On the production host, `0600` |

## 10.2 Application Secrets Never Enter the Pipeline

The pipeline deploys images and runs commands on hosts. It does not hold `DATABASE_URL`, `JWT_SECRET_KEY`, or any provider key.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §10.1's environment files live on the hosts. A CI system holding production database credentials is a substantial expansion of the secret's exposure surface — every workflow run, every log, and every contributor with workflow-edit access.

## 10.3 The Deployment Key Is Scoped

It can pull images, run `docker compose` in one directory, and nothing else. No shell, no sudo, no access to the environment file.

A compromised CI system should not be able to read production secrets. Scoping the key is what limits it to redeploying whatever is already configured.

## 10.4 Pipeline Logs Are Scanned

`../08_SECURITY/SECRETS_MANAGEMENT.md` §16.1 asserts against a full lifecycle log capture.

A deployment step that echoes an environment variable, or a `docker compose config` output, would place secrets in a CI log that is retained and broadly readable. The scan covers deployment logs as well as application logs.

## 10.5 Startup Fingerprints Are the Verification, Not the Values

§7.3. The pipeline compares truncated hashes.

It never reads the actual secret, which means the comparison works without the pipeline holding anything sensitive.

---

# 11. Failure Handling

## 11.1 Per Stage

| Failure | Action |
|---------|--------|
| Image build fails | Deployment does not start |
| Image scan finds Critical/High | Push blocked; deployment does not start |
| Migration fails on staging | Deployment stops; nothing restarts |
| Staging health check fails | Alert; staging left in a known state |
| Migration test fails | Release blocked |
| Benchmark regression >30% | Release blocked |
| **Self-scan Critical/High** | **Release blocked** |
| Production migration fails | Deployment stops; previous version still running |
| Production health check fails | Automatic rollback |
| Egress verification fails | Automatic rollback |
| Rollback fails | Incident; `../08_SECURITY/INCIDENT_RESPONSE.md` |

## 11.2 A Failed Production Migration Leaves the Previous Version Running

`DOCKER_COMPOSE.md` §6.9's ordering. The migration is a one-shot that runs *before* the rolling restart.

A failure means no replica was replaced, so the platform continues on the previous version. That is the safest possible outcome and it is a property of the ordering rather than of error handling.

## 11.3 Automatic Rollback Applies to Health and Egress Failures Only

Not to a latency increase or an elevated error rate that is within tolerance.

`DOCKER_COMPOSE.md` §12.3's `failure_action: rollback` handles the container level. Pipeline-level automatic rollback is deliberately narrow, because an over-eager automatic rollback during a transient dependency problem would revert a good release.

Everything else alerts and a human decides — which is §8.4's default rather than an exception.

## 11.4 A Failed Rollback Is an Incident

If the previous SHA also fails to deploy, the problem is environmental rather than in the code.

`../08_SECURITY/INCIDENT_RESPONSE.md` §5 applies, and §6.2's evidence preservation comes before further changes: restarting again destroys the state an investigation needs.

## 11.5 Staging Failures Do Not Block Merges

A staging deployment failure alerts and does not revert the merge.

`main` remains the source of truth, and `RELEASE_PROCESS.md` §10's fix-forward policy applies. Reverting a merge because a deployment failed would conflate a code problem with an environment problem.

---

# 12. Rules

| Rule |
|------|
| CI verifies; this pipeline delivers |
| Staging deploys automatically on every green `main` build |
| Production requires recorded human approval |
| A broken `main` blocks all deployments |
| Pipeline definitions are version-controlled |
| Images are tagged by commit SHA and retained one year |
| Deployments reference a SHA, never a moving tag |
| Build provenance is recorded as OCI labels |
| Only public values are build arguments |
| Images are scanned before push |
| Frontend images differ per environment; the gap is documented |
| Migrations run before the application restarts |
| A failed migration stops the deployment |
| API and frontend use `start-first`; workers use `stop-first` |
| Workers drain rather than terminate |
| Health verification queries every replica for the deployed SHA |
| Migration tests measure lock duration on production-sized data |
| The downgrade path is tested, and idempotency verified |
| Invalid indexes are checked after migration |
| A >30% benchmark regression blocks; a >20% improvement prompts review |
| **A Critical or High self-scan finding blocks the release** |
| The self-scan uses the product's own severity model |
| Self-scan findings are recorded in the platform |
| The self-scan targets staging, never production or a customer |
| A fresh backup is verified before a production deployment |
| Secret fingerprints are compared before deploying |
| **Worker egress verification failure triggers rollback** |
| Health and egress failures roll back; others alert |
| Elevated monitoring for one hour, with slower regressions named |
| Rollback redeploys a retained SHA; it never rebuilds |
| Migrations are not downgraded by default |
| A rollback across a destructive migration re-applies pending deletions |
| Rollback runs the full post-deployment verification |
| Application secrets never enter the pipeline |
| The deployment key is scoped to redeployment only |
| Pipeline logs are scanned for secrets |

---

# 13. Summary

This pipeline begins where CI ends: a green `main` build makes a commit eligible, and everything from image building to production verification happens here. Three release gates live in this pipeline rather than in CI because they require a deployed candidate — migration testing on production-sized data, performance benchmarks, and the self-scan where InspectWP points its own scanner at its own staging domains.

The self-scan gate is the one with a consequence outside this document. Because it checks TLS, headers, cookies, and exposed paths using the product's own severity model, it forces staging to match production for all of them — a staging environment with a self-signed certificate would fail for reasons unrelated to the release candidate, and a gate that fails irrelevantly gets disabled within a month. So a testing requirement becomes an infrastructure requirement.

Deployment mechanics encode two asymmetries. API and frontend replicas use `start-first` so capacity never dips, while workers use `stop-first` so concurrency never briefly doubles — doubling would cross the measured concurrency cliff and would momentarily increase concurrent outbound requests against customer websites. And a failed migration leaves the previous version fully running, which is a property of running migrations *before* the rolling restart rather than a property of error handling.

Two verification steps are less obvious than the health checks. Every replica is queried individually for the deployed SHA, because a load-balanced request confirms only whichever replica answered — a partially-completed rolling restart otherwise leaves two versions serving. And **worker egress verification is a rollback condition**, because the firewall rules that contain DNS rebinding live at the host level, and a rule removed during troubleshooting produces a fully working platform with no SSRF containment and no error anywhere.

Rollback is a redeployment of a retained SHA-tagged image rather than a revert and rebuild — which would take fifteen minutes during an incident and could produce a different image from the same source. Migrations are not downgraded by default, which is safe only because releases are constrained to additive migrations; the previous application version simply does not use the new column. The step most likely to be forgotten in the rare coordinated case is re-applying pending deletions after a restore, because a restore reintroduces data a customer asked to have erased and the violation is silent.

Two gaps are recorded rather than smoothed over. Frontend images differ between staging and production because `NEXT_PUBLIC_` values are inlined at build time, so the production frontend image has not itself run on staging — bounded to two string constants and stated plainly. And the one-hour elevated monitoring window does not catch memory leaks, slow queries on growing tables, scheduled-task defects, or retention bugs; those are named so the window does not imply completeness.

Finally, application secrets never enter the pipeline. It deploys images and runs a scoped command on a host, and the environment files stay on the hosts — because a CI system holding production database credentials expands that secret's exposure to every workflow run, every log, and every contributor who can edit a workflow.

---

# 14. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `CELERY.md`
- `NGINX.md`
- `HTTPS.md`
- `BACKUPS.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `SCALING.md`
- `RELEASE_PROCESS.md`
- `PRODUCTION_CHECKLIST.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../08_SECURITY/README.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/TEST_STRATEGY.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/FRONTEND_TESTING.md`
- `../09_TESTING/SECURITY_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../09_TESTING/REGRESSION_TESTING.md`
- `../09_TESTING/CI_PIPELINE.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial CI/CD specification |
