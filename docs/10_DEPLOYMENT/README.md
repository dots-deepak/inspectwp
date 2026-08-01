# InspectWP - Deployment Documentation

**Project:** InspectWP  
**Document:** Deployment Documentation Overview  
**Folder:** `docs/10_DEPLOYMENT`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder is the operations handbook: how InspectWP is provisioned, deployed, observed, scaled, and recovered.

Every other folder describes what the platform *is*. This one describes what it takes to run, and it is the folder where several earlier decisions stop being architecture and become configuration that either holds or does not. Three examples recur throughout:

- `../08_SECURITY/INPUT_VALIDATION.md` §6.6 states that the DNS rebinding window cannot be closed in application code, and that **network segmentation** is the control that contains it. That segmentation is configured here — `ARCHITECTURE.md` §7.
- `../08_SECURITY/JWT.md` §9.6 makes Redis availability an **authentication dependency**, because the token denylist fails closed. That changes how Redis is monitored and how its failure is escalated — `REDIS.md` §9, `MONITORING.md` §6.
- `../09_TESTING/TEST_STRATEGY.md` §5.1 requires **staging to match production** for everything the self-scan observes, because the release gate scans staging with InspectWP itself. That is an infrastructure requirement, not a testing preference — `ARCHITECTURE.md` §11.

A deployment that gets those wrong produces a platform that passes every test and is not actually protected.

---

# 2. Deployment Philosophy

## 2.1 Reproducible From Source Control

Production must be reconstructable from the repository plus a secret store. Nothing exists only because someone once ran a command on a host.

`DOCKER.md`, `DOCKER_COMPOSE.md`, and `NGINX.md` keep every image definition, service topology, and proxy configuration in version control. `ENVIRONMENT_VARIABLES.md` keeps the *shape* of configuration in version control while the values stay out of it, per `../08_SECURITY/SECRETS_MANAGEMENT.md` §6.

The test of this property is uncomfortable and worth stating: if the production host were lost entirely, could it be rebuilt from the repository and the secret store alone? `BACKUPS.md` §9 makes that a quarterly exercise rather than a hope.

## 2.2 Automated, With One Human Decision

Every step from a merged commit to a running staging deployment is automated. `CI_CD.md` covers it.

The one human step is production approval — `RELEASE_PROCESS.md` §6. Automated gates establish that nothing *known* is broken; they cannot establish that this is a good moment to deploy, and `../09_TESTING/CI_PIPELINE.md` §11.4 makes the same point.

## 2.3 Secure by Configuration, Not by Convention

A container that runs as root, a database reachable from the internet, or a worker with unrestricted egress are configuration facts. No amount of application-layer care compensates for them.

`../08_SECURITY/`'s controls assume specific infrastructure properties, and this folder is where those assumptions are either satisfied or quietly violated. `PRODUCTION_CHECKLIST.md` enumerates them so the violation cannot be quiet.

## 2.4 Observable Before It Is Optimized

`MONITORING.md` and `OBSERVABILITY.md` come before `SCALING.md` in the reading order deliberately.

A capacity decision made without measurement is a guess, and `../09_TESTING/LOAD_TESTING.md` §11 derives capacity from measured per-unit figures rather than estimates. You cannot scale what you cannot see.

## 2.5 Zero-Downtime Where Practical, and Honest Where Not

| Operation | Downtime |
|-----------|---------:|
| Application deployment | None |
| Frontend deployment | None |
| Worker deployment | None — tasks drain |
| Nginx configuration reload | None |
| Additive migration | None |
| Destructive migration | Coordinated; `DATABASE.md` §7 |
| PostgreSQL major upgrade | Planned window; `DATABASE.md` §10 |
| Emergency signing key rotation | Brief token invalidation; `../08_SECURITY/JWT.md` §8.7 |

Claiming universal zero-downtime would be false. Naming the exceptions means they get planned rather than discovered.

## 2.6 Recoverable, and Proven So

A backup that has never been restored is a hypothesis.

`BACKUPS.md` §8 makes restore a quarterly procedure with a named owner, and `../09_TESTING/TEST_STRATEGY.md` §12 lists it among the thirteen things nobody automates. `../08_SECURITY/ENCRYPTION.md` §5.4's requirement that the backup key live apart from the backups is verified in the same exercise — because a key stored alongside the backups makes the encryption decorative.

## 2.7 Scaled by Measurement, Constrained by Ethics

`../09_TESTING/LOAD_TESTING.md` §11.3 records an unexpected result: roughly three scan workers support five thousand accounts, because quotas bound total work and passive-only scanning means fourteen requests per scan rather than a full crawl.

`../00_OVERVIEW/00_PROJECT_VISION.md` §13's restraint toward scanned websites turns out to be the same restraint that keeps infrastructure cheap. `SCALING.md` §4 develops it.

---

# 3. Infrastructure Overview

```
                        Internet
                            │
                    ┌───────┴───────┐
                    │  DNS · TLS    │
                    └───────┬───────┘
                            │  :443
┌───────────────────────────┴────────────────────────────────────┐
│ edge network                                                    │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Nginx — TLS termination · rate limiting · static assets    │   │
│  └───────┬──────────────────────────────────┬───────────────┘   │
└──────────┼──────────────────────────────────┼───────────────────┘
           │                                  │
┌──────────┼──────────────────────────────────┼───────────────────┐
│ app network (internal, no egress except via app)                 │
│          ▼                                  ▼                    │
│  ┌───────────────┐                  ┌───────────────┐            │
│  │ Next.js       │                  │ FastAPI       │            │
│  │ Node · SSR    │                  │ Uvicorn ×N    │            │
│  └───────────────┘                  └───────┬───────┘            │
│                                             │                    │
└─────────────────────────────────────────────┼────────────────────┘
                                              │
┌─────────────────────────────────────────────┼────────────────────┐
│ data network (no internet route at all)     │                    │
│                      ┌──────────────────────┴─────┐              │
│                      ▼                            ▼              │
│              ┌───────────────┐            ┌───────────────┐       │
│              │ PostgreSQL 16 │            │ Redis 7       │       │
│              │ volume-encr.  │            │ 2 logical DBs │       │
│              └───────────────┘            └───────────────┘       │
└──────────────────────────────────────────────────────────────────┘
                                              ▲
┌─────────────────────────────────────────────┼────────────────────┐
│ worker network — RESTRICTED EGRESS          │                    │
│  ┌──────────────────────┐      ┌────────────┴─────────┐          │
│  │ Celery scan workers  │      │ Celery report workers│          │
│  │ egress: 80/443 only  │      │ Chromium · NO network│          │
│  │ NO route to data net │      │                      │          │
│  └──────────┬───────────┘      └──────────────────────┘          │
└─────────────┼────────────────────────────────────────────────────┘
              │  :80 :443 only
              ▼
      scanned websites · AI providers · object storage
```

## 3.1 Four Networks, Not One

`ARCHITECTURE.md` §7 specifies them. The segmentation is the point rather than an organizational nicety.

| Network | Reaches | Notably Cannot Reach |
|---------|---------|---------------------|
| edge | app | data, workers |
| app | data | the internet directly |
| data | nothing outbound | the internet at all |
| worker | data (writes), the internet on 80/443 | internal services by name |

## 3.2 The Worker Network Is Where a Security Claim Becomes Real

`../08_SECURITY/INPUT_VALIDATION.md` §6.6 is explicit that the DNS rebinding race cannot be eliminated without breaking TLS SNI, and that the containing control is that a scanner worker **has no route to internal services**.

`../09_TESTING/INTEGRATION_TESTING.md` §8.6 asserts a worker cannot connect to `postgres` or `redis` by name. That assertion tests this configuration, and if the configuration is wrong the assertion fails — which is the correct relationship between a test and an infrastructure control.

## 3.3 Report Workers Have No Network at All

`../07_REPORTS/PDF_REPORT.md` §4.3 launches Chromium with networking disabled, and this is the infrastructure counterpart: the report worker's container has no egress.

Two layers, because the renderer processes content harvested from attacker-influenced websites — `../08_SECURITY/XSS.md` §4.

---

# 4. Target Stack

| Layer | Component | Version |
|-------|-----------|---------|
| Host OS | Ubuntu LTS | 24.04 |
| Container runtime | Docker Engine | 27+ |
| Orchestration | Docker Compose | v2 |
| Reverse proxy | Nginx | 1.26+ |
| Frontend runtime | Node.js | 22 LTS |
| Frontend framework | Next.js | 15+ App Router |
| Backend runtime | Python | 3.12+ |
| ASGI server | Uvicorn under Gunicorn | — |
| Backend framework | FastAPI | — |
| Database | PostgreSQL | 16 |
| Cache and broker | Redis | 7 |
| Task queue | Celery | 5 |
| Renderer | Headless Chromium | Pinned |
| TLS | Let's Encrypt via ACME | — |
| CI | GitHub Actions | — |

## 4.1 Docker Compose Rather Than Kubernetes

`../01_ARCHITECTURE/DECISIONS.md`'s Modular Monolith decision extends here.

| Consideration | Compose | Kubernetes |
|--------------|---------|-----------|
| Operational complexity | Low | High |
| Team size it suits | Small | Larger, with platform expertise |
| Single-host deployment | Natural | Overhead |
| Horizontal scaling | Manual, adequate at this scale | Automatic |
| Failure modes to learn | Few | Many |

Compose is correct for a modular monolith at InspectWP's current scale. `SCALING.md` §11 records the point at which that stops being true — and, importantly, what must be true *before* migrating, since `../08_SECURITY/ENCRYPTION.md` §4.2 notes that internal TLS becomes mandatory the moment traffic crosses a host boundary.

## 4.2 Versions Are Pinned, Including Container Digests

`../09_TESTING/CI_PIPELINE.md` §9.5 pins test container images by digest so an upstream tag repoint cannot silently change the database version.

Production applies the same rule for the same reason, and `DOCKER.md` §7 covers image versioning.

---

# 5. Environments

| Environment | Purpose | Data | Public |
|-------------|---------|------|:------:|
| **Local** | Development | Factory-generated | No |
| **CI** | Verification | Per-run, destroyed | No |
| **Staging** | Release validation | Seeded synthetic | Restricted |
| **Production** | Live | Customer | Yes |

Each is specified in `ARCHITECTURE.md` §11 with its configuration, secrets, logging, monitoring, and deployment process.

## 5.1 Staging Is Production-Equivalent for Observable Settings

Not a relaxed environment. `../09_TESTING/TEST_STRATEGY.md` §5.1 and `../08_SECURITY/VERIFICATION.md` §4.3 require it, because the release gate runs InspectWP's own scanner against staging.

A staging environment with a self-signed certificate or a loosened CSP fails the self-scan for reasons unrelated to the release candidate — and a gate that fails for irrelevant reasons is disabled within a month.

| Must Match Production | May Differ |
|----------------------|-----------|
| TLS configuration and cipher suites | Instance sizes |
| Every security header, including the CSP | Worker counts |
| Cookie attributes | Database size |
| Exposed paths | Log retention |
| Certificate validity | AI provider tier |

## 5.2 Production Data Never Leaves Production

`../08_SECURITY/PRIVACY.md` §9 and `../09_TESTING/TEST_STRATEGY.md` §5.2.

Staging is reset from seeds. A production copy would place customer email addresses and third-party evidence in an environment with weaker access controls — and every control in `../08_SECURITY/` applies to production, not to a copy someone made for debugging.

---

# 6. Folder Structure

```
docs/10_DEPLOYMENT/

├── README.md                   ← this document
│
│   ── Foundation ──
├── ARCHITECTURE.md
├── ENVIRONMENT_VARIABLES.md
│
│   ── Containers ──
├── DOCKER.md
├── DOCKER_COMPOSE.md
│
│   ── Services ──
├── DATABASE.md
├── REDIS.md
├── CELERY.md
├── NGINX.md
├── HTTPS.md
│
│   ── Operations ──
├── BACKUPS.md
├── LOGGING.md
├── MONITORING.md
├── OBSERVABILITY.md
├── SCALING.md
│
│   ── Delivery ──
├── CI_CD.md
├── RELEASE_PROCESS.md
└── PRODUCTION_CHECKLIST.md
```

---

# 7. Document Index

| Document | Defines |
|----------|---------|
| `ARCHITECTURE.md` | Infrastructure topology, networks, request flow, service communication, high availability |
| `ENVIRONMENT_VARIABLES.md` | Configuration strategy, naming, the required set, validation, the `.env` template |
| `DOCKER.md` | Image design, multi-stage builds, hardening, versioning, health checks |
| `DOCKER_COMPOSE.md` | Service definitions, networks, volumes, startup ordering, dependencies |
| `DATABASE.md` | PostgreSQL deployment, pooling, migrations, maintenance, tuning, upgrades |
| `REDIS.md` | Logical database separation, eviction policy, persistence, memory |
| `CELERY.md` | Worker topology, queues, concurrency, retries, scheduling, recovery |
| `NGINX.md` | Reverse proxy, TLS termination, compression, static assets, headers, edge rate limiting |
| `HTTPS.md` | TLS configuration, certificates, renewal, HSTS, monitoring |
| `BACKUPS.md` | What is backed up, retention, restore procedures, recovery objectives, verification |
| `LOGGING.md` | Structured logging, levels, per-service configuration, correlation, rotation, retention |
| `MONITORING.md` | Health checks, uptime, application and queue monitoring, alerting, escalation |
| `OBSERVABILITY.md` | Metrics, tracing, dashboards, and the business and scan metrics that matter |
| `SCALING.md` | Horizontal and vertical scaling, worker sizing, bottleneck analysis, capacity |
| `CI_CD.md` | The delivery pipeline from a passing build to a running deployment, and rollback |
| `RELEASE_PROCESS.md` | Git workflow, versioning, changelog, approval, rollback, hotfixes |
| `PRODUCTION_CHECKLIST.md` | The complete readiness checklist across twenty areas |

---

# 8. Design Principles

| Principle | Concrete Expression |
|-----------|--------------------|
| **Infrastructure as code** | Every image, service, and proxy definition in version control |
| **Configuration, not code** | All environment-specific values from the environment |
| **Least privilege** | Non-root containers; per-component database roles; restricted egress |
| **Segmentation** | Four networks; data has no internet route |
| **Immutable images** | Never patched in place; rebuilt and redeployed |
| **Explicit dependencies** | Health-gated startup ordering, not sleeps |
| **Fail visibly** | Startup validation exits; it never warns |
| **Observable by default** | Structured logs and metrics from day one |
| **Recoverable** | Restore tested quarterly, into an isolated environment |
| **Reversible** | Every deployment has a rollback path |

## 8.1 Fail Visibly Is the Principle This Folder Enforces Most

`../08_SECURITY/SECRETS_MANAGEMENT.md` §13.2's argument, applied to infrastructure: a warning about a weak signing key is a warning nobody reads, so the application exits instead.

`ENVIRONMENT_VARIABLES.md` §8 extends it to every required variable, every configured minimum, and the `DEBUG`-in-production case. A service that starts successfully while misconfigured is the worst outcome available, because everything appears to work.

## 8.2 Immutable Images Are Not Negotiable

No `apt install` on a running container, no code edited in place, no configuration patched by hand.

A host that has been manually adjusted is no longer reproducible from source control, which invalidates §2.1 — and the invalidation is invisible until someone tries to rebuild.

---

# 9. Related Documentation

| Document | What Deployment Must Satisfy |
|----------|-----------------------------|
| `../00_OVERVIEW/00_PROJECT_VISION.md` | §13's ethical limits, including outbound traffic restraint |
| `../00_OVERVIEW/02_ROADMAP.md` | Which capabilities belong to which phase |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | The six layers and their boundaries |
| `../01_ARCHITECTURE/SYSTEM_DESIGN.md` | §18's Compose topology |
| `../01_ARCHITECTURE/DECISIONS.md` | Modular Monolith; the technology set |
| `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` | §11 configuration from the environment; §21 performance targets |
| `../03_DATABASE/DATABASE_SCHEMA.md` | §19 transactions, §23 backups, §24 roles |
| `../04_API/RATE_LIMITING.md` | The limits Nginx and Redis must support |
| `../05_FRONTEND/PERFORMANCE.md` | Asset and caching requirements |
| `../06_AI/PROVIDERS.md` | Provider configuration and the privacy tier |
| `../07_REPORTS/STORAGE.md` | Object storage requirements and permissions |
| `../08_SECURITY/` | Every infrastructure-level control |
| `../09_TESTING/CI_PIPELINE.md` | Where CI hands off to delivery |
| `../09_TESTING/LOAD_TESTING.md` | The measured capacity figures |

---

# 10. Reading Order

```
1.  ARCHITECTURE.md              ← topology and networks
2.  ENVIRONMENT_VARIABLES.md     ← configuration
        │
3.  DOCKER.md
4.  DOCKER_COMPOSE.md            ← containers
        │
5.  DATABASE.md
6.  REDIS.md
7.  CELERY.md
8.  NGINX.md
9.  HTTPS.md                     ← services
        │
10. LOGGING.md
11. MONITORING.md
12. OBSERVABILITY.md             ← visibility
        │
13. BACKUPS.md
14. SCALING.md                   ← resilience and growth
        │
15. CI_CD.md
16. RELEASE_PROCESS.md           ← delivery
        │
17. PRODUCTION_CHECKLIST.md      ← the gate
```

`PRODUCTION_CHECKLIST.md` is last because it references every document before it.

---

# 11. Summary

This folder is where several security claims made elsewhere stop being architecture and become configuration that either holds or does not. Three matter most. The DNS rebinding window cannot be closed in application code, so the containing control is that a scanner worker has **no route to internal services** — configured here, and asserted by an integration test that fails if the configuration is wrong. Redis is an **authentication dependency** rather than a cache, because the token denylist fails closed, which changes how its failure is monitored and escalated. And staging must match production for every setting the self-scan observes, because the release gate points InspectWP's own scanner at staging — making that an infrastructure requirement rather than a testing preference.

The topology is four networks rather than one, and the segmentation carries real weight. The data network has no internet route at all. The scanner worker network permits outbound 80 and 443 and cannot reach internal services by name. The report worker network has no egress whatsoever, which is the infrastructure counterpart to launching Chromium with networking disabled — two layers, because the renderer processes content harvested from attacker-influenced websites.

Docker Compose rather than Kubernetes follows from the Modular Monolith decision and is correct at this scale. What matters is that `SCALING.md` records the point at which it stops being correct, and what must be true before migrating — internal TLS becomes mandatory the moment traffic crosses a host boundary, which is a prerequisite rather than a later improvement.

Two philosophy points are enforced rather than aspirational. **Fail visibly**: startup validation exits rather than warning, because a service that starts successfully while misconfigured is the worst available outcome — everything appears to work. And **immutable images**: no package installed on a running container, no configuration patched by hand, because a manually adjusted host is no longer reproducible from source control and the invalidation is invisible until someone tries to rebuild.

Finally, an unexpected result from load testing shapes the capacity chapter. Roughly three scan workers support five thousand accounts, because quotas bound total work and passive-only scanning means fourteen requests per scan rather than a full crawl. The ethical restraint the Project Vision applies to scanned websites turns out to be the same restraint that keeps InspectWP's own infrastructure inexpensive.

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Deployment Documentation Overview |
