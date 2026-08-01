# InspectWP - Docker Compose

**Project:** InspectWP  
**Document:** Service Composition  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/SYSTEM_DESIGN.md` §18 sketches the Compose topology. `ARCHITECTURE.md` specifies the deployed reality. This document is the composition itself: service definitions, network attachments, volumes, startup ordering, and the security options that make the network segmentation and container hardening actually apply.

Two things in this document are load-bearing rather than routine. The **network attachments** in §4 are what enforce the egress restrictions that `../08_SECURITY/INPUT_VALIDATION.md` §6.6 identifies as the compensating control for the DNS rebinding race — a service on the wrong network silently removes a defence. And the **security options** in §5 are what make `DOCKER.md`'s non-root, read-only, no-new-privileges properties real at runtime rather than only declared at build time.

---

# 2. Scope

## In Scope

- Compose file organization and overrides
- Service definitions
- Network definitions and attachments
- Volume definitions
- Security options per service
- Startup ordering and dependency conditions
- Resource limits
- Restart policies
- Local development differences
- Production considerations

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Image construction | `DOCKER.md` |
| Network reachability rationale | `ARCHITECTURE.md` §4, §7 |
| Configuration values | `ENVIRONMENT_VARIABLES.md` |
| Per-service tuning | `DATABASE.md`, `REDIS.md`, `CELERY.md`, `NGINX.md` |
| Deployment procedure | `CI_CD.md` |

---

# 3. File Organization

## 3.1 A Base File Plus Overrides

```
compose.yaml                  the base — production-shaped
compose.override.yaml         local development, applied automatically
compose.staging.yaml          staging differences
compose.production.yaml       production differences
```

| Environment | Command |
|-------------|---------|
| Local | `docker compose up` — override applies automatically |
| Staging | `docker compose -f compose.yaml -f compose.staging.yaml up -d` |
| Production | `docker compose -f compose.yaml -f compose.production.yaml up -d` |

## 3.2 The Base File Is Production-Shaped, Not Development-Shaped

The base defines the secure configuration: non-root, read-only filesystems, restricted networks, no exposed ports beyond Nginx.

Local development *relaxes* specific properties by override. The alternative — a permissive base that production tightens — means a forgotten override in production is a security failure, whereas a forgotten override locally is an inconvenience.

`ENVIRONMENT_VARIABLES.md` §9's local-versus-production table follows the same direction: local differs from production, not the reverse.

## 3.3 Network Segmentation Is Never Overridden

`ARCHITECTURE.md` §11.4 requires identical topology in every environment, and §11.3 requires egress restrictions locally.

So no override file changes a network attachment or an egress rule. A developer machine permitting a worker to reach internal addresses would let an SSRF defence be removed from application code and still pass local testing.

## 3.4 Overrides Change Four Things

| Overridable | Not Overridable |
|-------------|-----------------|
| Replica counts | Network attachments |
| Resource limits | Egress rules |
| Exposed ports for debugging | Security options |
| Log levels and volume mounts for hot reload | User IDs |

---

# 4. Networks

## 4.1 Definitions

```yaml
networks:
  edge:
    driver: bridge
    driver_opts:
      com.docker.network.bridge.name: iwp-edge

  app:
    driver: bridge
    internal: false          # the API needs SMTP and storage egress
    driver_opts:
      com.docker.network.bridge.name: iwp-app

  data:
    driver: bridge
    internal: true           # ── NO external route at all ──
    driver_opts:
      com.docker.network.bridge.name: iwp-data

  worker:
    driver: bridge
    driver_opts:
      com.docker.network.bridge.name: iwp-worker

  worker-report:
    driver: bridge
    internal: true           # ── NO external route ──
    driver_opts:
      com.docker.network.bridge.name: iwp-worker-report
```

## 4.2 `internal: true` on `data` Is the Strongest Line Here

It removes the default gateway from the network, so containers on it have no route to anything outside it.

`ARCHITECTURE.md` §4.5: an exfiltration path from a compromised database has nowhere to go. `../08_SECURITY/SQL_INJECTION.md` §10.2's role restrictions prevent `COPY TO PROGRAM` and extension loading; this is the layer beneath, and it holds even if a role grant were wrong.

## 4.3 `worker-report` Is Also Internal

`ARCHITECTURE.md` §3.4. Chromium runs with networking disabled inside the browser — `../07_REPORTS/PDF_REPORT.md` §4.3 — and the container has no external route either.

Object storage egress is granted by an explicit host-level rule to the storage endpoint, not by making the network external. §4.5 covers the mechanism.

## 4.4 Worker Egress Filtering Is Host-Level, Not Compose-Level

Compose networks control *reachability between containers*. They cannot express "outbound TCP 80 and 443 to public addresses only, dropping RFC 1918".

That rule lives in the host firewall, keyed on the `iwp-worker` bridge interface:

```
# Applied at the host — see PRODUCTION_CHECKLIST.md §4
-A DOCKER-USER -i iwp-worker -d 10.0.0.0/8      -j DROP
-A DOCKER-USER -i iwp-worker -d 172.16.0.0/12   -j DROP
-A DOCKER-USER -i iwp-worker -d 192.168.0.0/16  -j DROP
-A DOCKER-USER -i iwp-worker -d 127.0.0.0/8     -j DROP
-A DOCKER-USER -i iwp-worker -d 169.254.0.0/16  -j DROP
-A DOCKER-USER -i iwp-worker -d 100.64.0.0/10   -j DROP
-A DOCKER-USER -i iwp-worker -p tcp -m multiport ! --dports 80,443 -j DROP
```

The named bridge in §4.1's `driver_opts` exists precisely so these rules can reference a stable interface name rather than a generated one.

## 4.5 The Firewall Rules Are the Reason for Named Bridges

A default Compose bridge gets a name like `br-a3f7b91c2e4d`, derived from the network ID, which changes when the network is recreated.

A firewall rule referencing a generated name silently stops applying after a `docker compose down && up`. `PRODUCTION_CHECKLIST.md` §4 verifies the rules are present and effective, and `../09_TESTING/INTEGRATION_TESTING.md` §8.6 asserts a worker cannot reach internal services — which is what catches the case where they stopped applying.

## 4.6 Attachment Matrix

| Service | edge | app | data | worker | worker-report |
|---------|:----:|:---:|:----:|:------:|:-------------:|
| `nginx` | ✔ | ✔ | | | |
| `frontend` | | ✔ | | | |
| `api` | | ✔ | ✔ | | |
| `worker-scan` | | | ✔ | ✔ | |
| `worker-beat` | | | ✔ | ✔ | |
| `worker-report` | | | ✔ | | ✔ |
| `postgres` | | | ✔ | | |
| `redis` | | | ✔ | | |
| `certbot` | ✔ | | | | |

## 4.7 A Wrong Attachment Is a Silent Security Failure

Adding `app` to `worker-scan` would give scan traffic a path that bypasses the `worker` bridge's firewall rules.

Nothing would break. Scans would work. The SSRF containment would be gone. `../09_TESTING/INTEGRATION_TESTING.md` §8.6's assertion is what turns that from silent to loud, and it is why the assertion tests the egress path rather than only container-to-container reachability.

---

# 5. Security Options

## 5.1 Applied to Every Service

```yaml
x-hardened: &hardened
  security_opt:
    - no-new-privileges:true
  cap_drop:
    - ALL
  read_only: true
  tmpfs:
    - /tmp:size=64m,mode=1777,noexec,nosuid
```

## 5.2 `no-new-privileges` Blocks `SUID` Escalation

Without it, a `SUID` binary inside the container can elevate. With it, the kernel refuses.

`DOCKER.md` §7.1 keeps `SUID` binaries out of the images; this holds if one arrives via a base image update.

## 5.3 Read-Only Root Filesystem

The application writes nothing to its own filesystem. Logs go to stdout — `LOGGING.md` §4 — data goes to PostgreSQL, and artifacts go to object storage.

A read-only root means an attacker with code execution cannot write a persistence mechanism, a modified binary, or a web shell.

Writable paths are explicit `tmpfs` mounts with `noexec` and `nosuid`, so temporary files are possible and executing them is not.

## 5.4 Report Workers Need Two Capabilities Back

Chromium's sandbox requires them.

```yaml
worker-report:
  <<: *hardened
  cap_drop: [ALL]
  cap_add:
    - SYS_ADMIN            # user namespace creation for the sandbox
  security_opt:
    - no-new-privileges:true
    - seccomp:./deploy/seccomp/chromium.json
  read_only: false         # Chromium requires a writable profile
  tmpfs:
    - /tmp:size=512m,mode=1777,noexec,nosuid
```

`DOCKER.md` §6.4 explains the trade: `--no-sandbox` is the common alternative and is worse. Granting `SYS_ADMIN` with a Chromium-specific seccomp profile keeps the browser's own sandbox — the layer closest to the hostile content — functioning.

**This is the least-hardened container in the deployment and it is on the most isolated network.** `worker-report` has no external route, no route to `app` or `edge`, and Chromium itself has networking disabled. The isolation compensates for the capability.

## 5.5 The Seccomp Profile Is Explicit, Not Unconfined

Running Chromium with `seccomp:unconfined` is the other common shortcut. The profile in `deploy/seccomp/chromium.json` is Docker's default profile plus the syscalls Chromium's sandbox requires.

`PRODUCTION_CHECKLIST.md` §4 verifies the profile is loaded, because a missing file causes Docker to fall back rather than to fail.

## 5.6 PostgreSQL and Redis Need Writable Data Paths

Read-only root, with named volumes mounted read-write at the data directories. Everything outside those remains immutable.

---

# 6. Service Definitions

## 6.1 Nginx

```yaml
nginx:
  <<: *hardened
  image: nginx:1.26-alpine@sha256:<digest>
  networks: [edge, app]
  ports:
    - "80:80"
    - "443:443"
  volumes:
    - ./deploy/nginx/nginx.conf:/etc/nginx/nginx.conf:ro
    - ./deploy/nginx/conf.d:/etc/nginx/conf.d:ro
    - certs:/etc/letsencrypt:ro
    - acme-challenge:/var/www/acme:ro
    - nginx-cache:/var/cache/nginx
  tmpfs:
    - /tmp:size=64m,mode=1777,noexec,nosuid
    - /var/run:size=8m
  depends_on:
    api: { condition: service_healthy }
    frontend: { condition: service_healthy }
  restart: unless-stopped
  healthcheck:
    test: ["CMD", "nginx", "-t"]
    interval: 30s
```

## 6.2 Nginx Is the Only Service With Published Ports

Every other service is reachable only within its networks.

Publishing a port on `postgres` for debugging convenience would expose the database to the host's network interfaces — and on a cloud host, potentially to the internet. `PRODUCTION_CHECKLIST.md` §1 verifies no unexpected port is published.

## 6.3 Configuration Mounts Are Read-Only

`:ro` on every configuration mount. Nginx has no reason to write its own configuration, and a compromised Nginx that could would have a persistence mechanism.

## 6.4 API

```yaml
api:
  <<: *hardened
  image: ghcr.io/inspectwp/api:${IMAGE_TAG}
  networks: [app, data]
  env_file: [.env]
  depends_on:
    postgres: { condition: service_healthy }
    redis: { condition: service_healthy }
    migrate: { condition: service_completed_successfully }
  deploy:
    replicas: 3
    resources:
      limits: { cpus: "2.0", memory: 1G }
      reservations: { cpus: "0.25", memory: 256M }
  restart: unless-stopped
  stop_grace_period: 40s
```

## 6.5 `IMAGE_TAG` Is a Commit SHA

`DOCKER.md` §9.2. Never `latest`, never a moving tag.

A restart pulls the same image rather than whatever `production` now points to, which matters when a restart coincides with a deployment.

## 6.6 `stop_grace_period` Exceeds Gunicorn's Graceful Timeout

Forty seconds against Gunicorn's thirty — `DOCKER.md` §4.4.

Compose sends `SIGTERM`, waits the grace period, then sends `SIGKILL`. If the grace period were shorter than the graceful timeout, in-flight requests would be killed rather than drained, and `ARCHITECTURE.md` §10.2's rolling restart would drop requests.

## 6.7 Migrations Run as a One-Shot Service

```yaml
migrate:
  image: ghcr.io/inspectwp/api:${IMAGE_TAG}
  networks: [data]
  env_file: [.env]
  environment:
    DATABASE_URL: ${MIGRATION_DATABASE_URL}      # the migrate role
  depends_on:
    postgres: { condition: service_healthy }
  command: ["alembic", "upgrade", "head"]
  restart: "no"
```

## 6.8 Migrations Use a Different Database Role

`MIGRATION_DATABASE_URL` connects as `inspectwp_migrate`, which holds DDL privileges.

`../08_SECURITY/SQL_INJECTION.md` §10.1's role separation: the application role has no DDL, so an injection cannot create a table or a function. That property is only real if migrations use a different role — otherwise the application would need DDL permanently.

`DATABASE.md` §4 defines the roles.

## 6.9 `service_completed_successfully` Gates the API on Migrations

The API does not start until migrations exit zero.

`ARCHITECTURE.md` §10.1: migrations run before the application restarts. Starting the API against an un-migrated schema produces errors that look like application bugs.

## 6.10 Workers

```yaml
worker-scan:
  <<: *hardened
  image: ghcr.io/inspectwp/worker:${IMAGE_TAG}
  networks: [data, worker]
  env_file: [.env]
  depends_on:
    redis: { condition: service_healthy }
    migrate: { condition: service_completed_successfully }
  command: ["-A", "backend.tasks", "worker", "--queues", "scans,default",
            "--concurrency", "16", "--max-tasks-per-child", "200",
            "--prefetch-multiplier", "1"]
  deploy:
    replicas: 2
    resources:
      limits: { cpus: "2.0", memory: 2G }
  restart: unless-stopped
  stop_grace_period: 180s

worker-beat:
  <<: *hardened
  image: ghcr.io/inspectwp/worker:${IMAGE_TAG}
  networks: [data, worker]
  env_file: [.env]
  command: ["-A", "backend.tasks", "beat", "--loglevel", "INFO"]
  deploy:
    replicas: 1                    # ── MUST remain 1 ──
    resources:
      limits: { cpus: "0.25", memory: 256M }
  restart: unless-stopped

worker-report:
  # see §5.4 for security options
  image: ghcr.io/inspectwp/worker-report:${IMAGE_TAG}
  networks: [data, worker-report]
  env_file: [.env]
  command: ["-A", "backend.tasks", "worker", "--queues", "reports",
            "--concurrency", "3", "--max-tasks-per-child", "50"]
  deploy:
    replicas: 1
    resources:
      limits: { cpus: "1.5", memory: 4G }
  restart: unless-stopped
  stop_grace_period: 120s
```

## 6.11 `worker-beat` Must Remain a Single Replica

`ARCHITECTURE.md` §3.2 and `CELERY.md` §7.3.

Two beat schedulers produce duplicate scheduled scans, doubling outbound traffic to customer websites. That is a **T5** amplification introduced by scaling rather than by an attacker, and `SCALING.md` §6.4 records it as a constraint.

The inline comment exists because a `replicas: 1` looks like a value someone should increase during a scaling exercise.

## 6.12 `stop_grace_period: 180s` on Scan Workers

A scan takes up to 120 seconds — `ENVIRONMENT_VARIABLES.md` §6.8.

A worker draining must be allowed to finish its in-flight scans. Killing it re-queues the task, and while `../09_TESTING/LOAD_TESTING.md` §10.3 asserts that produces no duplicate findings, draining avoids the situation — and `ADR-010`'s immutability means a duplicate could not be cleaned up afterwards.

## 6.13 `--prefetch-multiplier 1` on Scan Workers

Celery's default prefetch reserves multiple tasks per worker process.

For long-running tasks that is harmful: a worker holding four scans it has not started blocks them from a free worker, and a restart re-queues all four. One at a time means fair distribution and minimal re-queueing. `CELERY.md` §6.2 covers it.

## 6.14 Data Services

```yaml
postgres:
  image: postgres:16-alpine@sha256:<digest>
  networks: [data]
  environment:
    POSTGRES_DB: inspectwp
    POSTGRES_USER: postgres
    POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password
    POSTGRES_INITDB_ARGS: "--data-checksums"
  secrets: [postgres_password]
  volumes:
    - pgdata:/var/lib/postgresql/data
    - ./deploy/postgres/postgresql.conf:/etc/postgresql/postgresql.conf:ro
    - ./deploy/postgres/init:/docker-entrypoint-initdb.d:ro
  command: ["postgres", "-c", "config_file=/etc/postgresql/postgresql.conf"]
  security_opt: [no-new-privileges:true]
  deploy:
    resources:
      limits: { cpus: "2.0", memory: 8G }
  restart: unless-stopped
  healthcheck:
    test: ["CMD-SHELL", "pg_isready -U postgres -d inspectwp"]
    interval: 10s
    timeout: 5s
    retries: 5
    start_period: 30s

redis:
  image: redis:7-alpine@sha256:<digest>
  networks: [data]
  volumes:
    - redisdata:/data
    - ./deploy/redis/redis.conf:/usr/local/etc/redis/redis.conf:ro
  command: ["redis-server", "/usr/local/etc/redis/redis.conf"]
  security_opt: [no-new-privileges:true]
  deploy:
    resources:
      limits: { cpus: "0.5", memory: 2G }
  restart: unless-stopped
  healthcheck:
    test: ["CMD", "redis-cli", "--no-auth-warning", "ping"]
    interval: 10s
```

## 6.15 `--data-checksums` Is Enabled at Initialization

It detects silent data corruption at the page level, and it can only be set when the cluster is created.

`BACKUPS.md` §9's verification confirms backups restore. Checksums are the complementary control: they detect corruption *before* it propagates into every backup, which is the failure mode where every retained backup contains the same corrupt page.

Enabling it later requires recreating the cluster, so it is set at initialization or not at all.

## 6.16 Redis Configuration Is a Mounted File

Not command-line flags. `REDIS.md` §6's per-logical-database eviction policy cannot be expressed as flags, and `../09_TESTING/LOAD_TESTING.md` §9.4's requirement that the token denylist never be evicted depends on that configuration being correct.

A mounted file is version-controlled and reviewable.

## 6.17 Redis Memory Limit Interacts With Eviction

Two gigabytes, and `REDIS.md` §7 sets `maxmemory` below the container limit.

If Redis's own `maxmemory` exceeded the container limit, the container would be OOM-killed rather than Redis applying its eviction policy — which would take down the token denylist entirely rather than evicting cache keys. `ARCHITECTURE.md` §9.4 explains why that is an authentication outage.

---

# 7. Volumes

```yaml
volumes:
  pgdata:
    driver: local
  redisdata:
    driver: local
  certs:
    driver: local
  acme-challenge:
    driver: local
  nginx-cache:
    driver: local
```

| Volume | Contents | Backed Up |
|--------|----------|:---------:|
| `pgdata` | PostgreSQL data directory | **Yes** — `BACKUPS.md` §4 |
| `redisdata` | Redis persistence | No — §7.2 |
| `certs` | TLS certificates and keys | **Yes** — configuration backup |
| `acme-challenge` | ACME HTTP-01 challenge files | No |
| `nginx-cache` | Static asset cache | No |

## 7.1 Application Containers Have No Named Volumes

The API, frontend, and workers write nothing persistent. That is what makes `read_only: true` in §5.3 possible and what makes them freely replaceable.

`SCALING.md` §5 depends on it: a stateless service scales by adding replicas.

## 7.2 Redis Persistence Is Not Backed Up

Redis holds sessions, rate-limit counters, the token denylist, and the AI cache. All of it is either reconstructible or acceptably lost.

| Contents | On Loss |
|----------|---------|
| Rate-limit counters | Reset — briefly permissive, self-correcting |
| AI cache | Regenerated at cost |
| Token denylist | **Revoked sessions become valid again** — §7.3 |
| Celery queue | Tasks lost; `CELERY.md` §10 covers recovery |

## 7.3 Denylist Loss Is a Security Consequence of a Redis Restart

The one entry above that is not benign.

`../08_SECURITY/JWT.md` §9.5 gives denylist entries a TTL equal to the remaining access token lifetime — at most fifteen minutes. So a Redis restart un-revokes sessions whose tokens have not yet expired, for at most fifteen minutes.

`REDIS.md` §5 enables AOF persistence specifically to narrow that window. It is a small residual exposure, it is bounded by the token lifetime, and it is recorded rather than left implicit — `MONITORING.md` §6.3 treats an unexplained Redis restart as a security-relevant event for this reason.

## 7.4 Certificates Are Backed Up

Not because they cannot be reissued — ACME reissues in seconds — but because Let's Encrypt rate-limits issuance per domain.

A rebuild that reissues certificates for several subdomains can hit that limit, turning a fast recovery into a delayed one. `HTTPS.md` §7 covers it.

---

# 8. Startup Ordering

## 8.1 The Sequence

```
postgres  ──┐
redis     ──┤  (parallel, health-gated)
            │
            ▼
        migrate                 runs once · must exit 0
            │
      ┌─────┴───────┬──────────────┬──────────────┐
      ▼             ▼              ▼              ▼
     api        worker-scan    worker-beat   worker-report
      │
      ├── frontend
      │
      ▼
    nginx                       depends on api + frontend healthy
```

## 8.2 Conditions, Not Sleeps

| Condition | Meaning |
|-----------|---------|
| `service_healthy` | The health check passes |
| `service_completed_successfully` | A one-shot exited zero |
| `service_started` | Started — **not used** |

`service_started` is avoided entirely: a started PostgreSQL is not a ready PostgreSQL, and a sleep long enough to be safe is long enough to be wasteful.

`../09_TESTING/TEST_DATA.md` §11.4's no-sleep rule applies to infrastructure for the same reason — a sleep is either too short and flaky or too long and slow, usually both on different machines.

## 8.3 A Failed Migration Blocks Everything Downstream

`restart: "no"` on `migrate` plus `service_completed_successfully` means a non-zero exit stops the deployment.

Starting the application against a partially-migrated schema produces errors that look like application defects and are much harder to diagnose than a clear migration failure.

## 8.4 `start_period` Prevents PostgreSQL Restart Loops

Thirty seconds, because first-time initialization runs `initdb` and the init scripts.

`DOCKER.md` §10.2's argument: a container failing its health check during initialization is restarted, and if initialization takes longer than the check allows it restarts forever without ever becoming ready.

## 8.5 Nginx Starts Last

It depends on both `api` and `frontend` being healthy.

Starting Nginx first would serve `502` responses during startup. Since HSTS is set at both layers per `ARCHITECTURE.md` §5.3, those responses would be correctly headered — and they would still be errors a user could see.

---

# 9. Resource Limits

## 9.1 Limits and Reservations

| Service | CPU Limit | Memory Limit | Memory Reservation |
|---------|----------:|-------------:|-------------------:|
| `nginx` | 0.5 | 512 M | 128 M |
| `frontend` ×2 | 0.5 each | 1 G each | 256 M |
| `api` ×3 | 2.0 each | 1 G each | 256 M |
| `worker-scan` ×2 | 2.0 each | 2 G each | 512 M |
| `worker-report` | 1.5 | 4 G | 1 G |
| `worker-beat` | 0.25 | 256 M | 64 M |
| `postgres` | 2.0 | 8 G | 4 G |
| `redis` | 0.5 | 2 G | 512 M |

## 9.2 Limits Are Ceilings, Reservations Are Guarantees

`ARCHITECTURE.md` §8.2: allocated CPU limits sum above the physical core count deliberately, because the workload's peaks do not coincide — scan workers are network-idle roughly 90% of the time.

Reservations sum below capacity, so every service is guaranteed what it needs. That is the combination that makes over-allocation safe rather than optimistic.

## 9.3 A Memory Limit Prevents One Container Killing the Host

Without limits, a memory leak in one container consumes host memory until the kernel's OOM killer chooses a victim — and it may choose PostgreSQL.

With limits, the leaking container is killed and restarted. `DOCKER.md` §6.3's `--max-tasks-per-child` on the report worker is the complementary mitigation, and the soak test in `../09_TESTING/LOAD_TESTING.md` §4.2 is how a leak is found in the first place.

## 9.4 `worker-report` Gets the Largest Memory Limit

Four gigabytes for one worker at concurrency 3, because each Chromium process is memory-hungry.

`ARCHITECTURE.md` §8.5. This is also the container most likely to hit its limit, which is why it recycles processes rather than relying on the limit as a safety net.

---

# 10. Restart Policies

| Service | Policy | Reason |
|---------|--------|--------|
| `nginx` | `unless-stopped` | — |
| `frontend` | `unless-stopped` | — |
| `api` | `unless-stopped` | — |
| `worker-*` | `unless-stopped` | — |
| `postgres` | `unless-stopped` | — |
| `redis` | `unless-stopped` | — |
| `migrate` | `no` | One-shot; a failure must stop the deployment |
| `certbot` | `no` | Scheduled, not resident |

## 10.1 `unless-stopped` Rather Than `always`

`always` restarts a container even after a deliberate manual stop, including across a Docker daemon restart.

During an incident, an operator stopping a service needs it to stay stopped — `../08_SECURITY/INCIDENT_RESPONSE.md` §6.7's endpoint-disablement step depends on it. `always` would fight the operator.

## 10.2 A Startup Validation Failure Produces a Restart Loop, Visibly

`ENVIRONMENT_VARIABLES.md` §8.2's hard exit on a misconfiguration means a misconfigured container restarts repeatedly.

That is the intended behaviour: a crash loop is loud, appears immediately in `MONITORING.md` §5's container health checks, and the exit message names the variable. A container that started successfully while misconfigured would be silent.

---

# 11. Local Development

## 11.1 The Override

```yaml
# compose.override.yaml — applied automatically
services:
  api:
    build: { context: ., dockerfile: deploy/api.Dockerfile, target: runtime }
    volumes:
      - ./backend:/app/backend:ro          # hot reload
    read_only: false                        # uvicorn --reload writes
    command: ["uvicorn", "backend.main:app", "--reload",
              "--host", "0.0.0.0", "--port", "8000"]
    ports: ["8000:8000"]
    deploy: { replicas: 1 }

  frontend:
    build: { context: ., dockerfile: deploy/frontend.Dockerfile, target: builder }
    volumes:
      - ./frontend:/app:ro
      - /app/node_modules
      - /app/.next
    command: ["npm", "run", "dev"]
    ports: ["3000:3000"]
    deploy: { replicas: 1 }

  postgres:
    ports: ["5432:5432"]                    # local tooling only

  redis:
    ports: ["6379:6379"]

  mailhog:
    image: mailhog/mailhog@sha256:<digest>
    networks: [app]
    ports: ["8025:8025"]

  minio:
    image: minio/minio@sha256:<digest>
    networks: [app]
    ports: ["9000:9000", "9001:9001"]
    command: ["server", "/data", "--console-address", ":9001"]
```

## 11.2 The Override Relaxes Four Things and Nothing Else

| Relaxed | Reason |
|---------|--------|
| `read_only` on `api` and `frontend` | Hot reload writes |
| Published ports | Direct access for debugging |
| Replicas reduced to 1 | Resource use |
| Local email and storage substitutes | No external dependency |

Network attachments, egress rules, security options, and user IDs are untouched — §3.3 and §3.4.

## 11.3 Published Ports on `postgres` Are Local-Only

Convenient for a database client, and it is the single most dangerous line in the override.

`compose.production.yaml` does not include it, and `PRODUCTION_CHECKLIST.md` §1 verifies no unexpected port is published in production. A `docker compose ps` showing `5432` bound in production means the override file was applied by mistake.

## 11.4 Local Email Is Captured

MailHog. `ENVIRONMENT_VARIABLES.md` §9.2: a misconfigured local environment must not be able to send mail to a real address, particularly since password-reset confirmation emails are triggered by test flows.

## 11.5 Local Storage Is MinIO

S3-compatible, so `../07_REPORTS/STORAGE.md`'s interface is exercised rather than stubbed.

A filesystem stub would not exercise the credential scoping — `../07_REPORTS/STORAGE.md` §9.3's credentials lacking `List` — which is a property worth having in the local path.

---

# 12. Production Considerations

## 12.1 The Production Override

```yaml
# compose.production.yaml
services:
  api:
    deploy:
      replicas: 3
      update_config:
        parallelism: 1                # one replica at a time
        order: start-first            # new starts before old stops
        failure_action: rollback
        delay: 10s
    logging: &prodlog
      driver: json-file
      options: { max-size: "50m", max-file: "5", compress: "true" }

  worker-scan:
    deploy:
      replicas: 2
      update_config: { parallelism: 1, order: stop-first }
    logging: *prodlog
```

## 12.2 `start-first` for the API, `stop-first` for Workers

The distinction matters.

| Service | Order | Reason |
|---------|-------|--------|
| `api` | `start-first` | A new replica must be healthy before the old one stops, or capacity dips |
| `worker-scan` | `stop-first` | A draining worker must finish before its replacement starts, or concurrency briefly doubles |

Doubling worker concurrency during a deployment would exceed the measured turnover in `../09_TESTING/LOAD_TESTING.md` §8.1 and could push scan p95 past its target — and it would briefly increase concurrent outbound requests, which the per-domain limits would then have to absorb.

## 12.3 `failure_action: rollback`

A replica failing its health check after an update reverts the whole update.

`CI_CD.md` §8 covers the deployment-level rollback. This is the container-level one, and it means a broken image does not progressively replace every healthy replica.

## 12.4 Log Rotation Is Configured Per Service

Fifty megabytes across five files, compressed. `LOGGING.md` §8 covers retention.

Without rotation, a container's JSON log file grows until the disk fills — and a full disk stops PostgreSQL, which is a total outage caused by a logging default.

## 12.5 What Compose Does Not Provide

Stated so the gaps are known rather than assumed covered.

| Missing | Consequence | Mitigation |
|---------|-------------|-----------|
| Automatic host failover | A host failure is an outage | `BACKUPS.md` §7's recovery objectives |
| Cross-host scheduling | Single-host only | `SCALING.md` §11's migration path |
| Automatic horizontal scaling | Replica counts are manual | `SCALING.md` §5, driven by measurement |
| Secret rotation without restart | A rotation restarts services | `../08_SECURITY/SECRETS_MANAGEMENT.md` §12.3 |
| Built-in service mesh mTLS | Internal hops are plaintext | `../08_SECURITY/ENCRYPTION.md` §4.2, single-host only |

`README.md` §4.1 records why Compose is nonetheless correct at this scale, and `SCALING.md` §11 records when it stops being.

---

# 13. Rules

| Rule |
|------|
| The base file is production-shaped; local relaxes by override |
| Network attachments and egress rules are never overridden |
| `data` and `worker-report` networks are `internal: true` |
| Bridges are explicitly named so firewall rules reference a stable interface |
| Worker egress filtering is host-level and verified |
| Every service drops all capabilities and sets `no-new-privileges` |
| Root filesystems are read-only except where a service requires otherwise |
| `tmpfs` mounts carry `noexec` and `nosuid` |
| `worker-report` regains only `SYS_ADMIN`, with an explicit seccomp profile |
| Chromium's sandbox is preserved; `seccomp:unconfined` is not used |
| Nginx is the only service with published ports in production |
| Configuration mounts are read-only |
| `IMAGE_TAG` is a commit SHA |
| `stop_grace_period` exceeds each service's internal graceful timeout |
| Migrations run as a one-shot service under a separate database role |
| `restart: "no"` on migrations; a failure stops the deployment |
| `worker-beat` remains a single replica |
| Scan workers use `--prefetch-multiplier 1` |
| PostgreSQL is initialized with `--data-checksums` |
| Redis configuration is a mounted file, not flags |
| Redis `maxmemory` sits below the container memory limit |
| Application containers have no named volumes |
| Startup uses health conditions, never sleeps or `service_started` |
| `unless-stopped` rather than `always` |
| Limits are ceilings; reservations sum below capacity |
| API updates are `start-first`; worker updates are `stop-first` |
| `failure_action: rollback` on updates |
| Log rotation is configured per service |
| What Compose does not provide is stated explicitly |

---

# 14. Summary

The composition is production-shaped by default, with local development relaxing specific properties by override. That direction matters: a permissive base that production tightens means a forgotten override in production is a security failure, while a forgotten override locally is an inconvenience. And four things are never overridden anywhere — network attachments, egress rules, security options, and user IDs — because a developer machine that let a worker reach internal addresses would allow an SSRF defence to be deleted from application code and still pass local testing.

Two configuration details are load-bearing in ways that are easy to miss. The `data` and `worker-report` networks are `internal: true`, which removes the default gateway entirely, so an exfiltration path from a compromised database has nowhere to go regardless of whether a role grant was correct. And the bridges are **explicitly named**, because the host firewall rules that implement worker egress filtering must reference a stable interface — a default Compose bridge gets a generated name that changes on recreation, so a rule referencing it silently stops applying after a `down && up`.

The least-hardened container is `worker-report`, and it sits on the most isolated network. Chromium's sandbox requires `SYS_ADMIN` and a writable filesystem, and the common shortcuts — `--no-sandbox` and `seccomp:unconfined` — are both refused because that sandbox is the layer closest to the hostile content the renderer parses. The compensating isolation is total: no external route, no route to `app` or `edge`, and networking disabled inside the browser itself.

Several ordering and timing values encode a specific failure they prevent. `stop_grace_period` exceeds each service's internal graceful timeout, or `SIGKILL` arrives mid-drain and in-flight work is dropped. API updates are `start-first` so capacity never dips, while worker updates are `stop-first` so concurrency never briefly doubles — doubling would exceed the measured concurrency turnover and would momentarily increase outbound requests that the per-domain limits then have to absorb. And `unless-stopped` rather than `always`, because during an incident an operator stopping a service needs it to stay stopped.

One residual exposure is recorded rather than left implicit. Redis persistence is not backed up, and almost everything it holds is reconstructible — but a Redis restart un-revokes sessions whose tokens have not yet expired, for at most fifteen minutes, because denylist entries carry a TTL equal to the remaining token lifetime. AOF persistence narrows the window, the bound is the token lifetime, and an unexplained Redis restart is treated as a security-relevant event for exactly this reason.

Finally, §12.5 names what Compose does not provide — host failover, cross-host scheduling, automatic scaling, rotation without restart, and internal mTLS. Compose is the right choice at this scale, and the honest statement of its gaps is what makes the choice defensible rather than merely convenient.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `NGINX.md`
- `HTTPS.md`
- `BACKUPS.md`
- `LOGGING.md`
- `MONITORING.md`
- `SCALING.md`
- `CI_CD.md`
- `PRODUCTION_CHECKLIST.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../07_REPORTS/STORAGE.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/TEST_DATA.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Docker Compose specification |
