# InspectWP - Docker

**Project:** InspectWP  
**Document:** Container Images  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how InspectWP's container images are built: their structure, their hardening, their versioning, and their health contracts.

Two principles from `README.md` govern it. **Immutable images** — §8.2 there — means no package is installed on a running container and no configuration is patched by hand, because a manually adjusted host is no longer reproducible from source control and the invalidation is invisible until someone tries to rebuild. And **secure by configuration** — §2.3 — because a container running as root or carrying a shell into production is a configuration fact that no application-layer care compensates for.

Several security controls specified in `../08_SECURITY/` depend on image properties. `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.2 requires that no secret exist in an image layer; §10.4 relies on containers running as non-root with no shell in production. §6 and §8 here are where those become real.

---

# 2. Scope

## In Scope

- Image philosophy and structure
- The backend image
- The frontend image
- The worker images, including Chromium
- Multi-stage build strategy
- Security hardening
- Versioning and tagging
- Health checks
- Build optimization
- Image scanning

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Service composition | `DOCKER_COMPOSE.md` |
| Network topology | `ARCHITECTURE.md` §4 |
| Configuration values | `ENVIRONMENT_VARIABLES.md` |
| Build pipeline | `CI_CD.md` |
| Dependency vulnerabilities | `../09_TESTING/SECURITY_TESTING.md` §9 |

---

# 3. Philosophy

## 3.1 One Concern Per Image

| Image | Concern |
|-------|---------|
| `inspectwp-api` | HTTP request handling |
| `inspectwp-frontend` | Server-side rendering and static delivery |
| `inspectwp-worker` | Scan and general task execution |
| `inspectwp-worker-report` | Report rendering, with Chromium |

The API and worker share application code and differ in entrypoint and installed system packages. `worker-report` carries Chromium; nothing else does.

## 3.2 Chromium Is Isolated in One Image

Chromium adds roughly 300 MB and a substantial dependency surface — font libraries, graphics libraries, and a browser engine that parses attacker-influenced content.

Putting it in the API image would mean every API replica carries a browser engine it never invokes, expanding the attack surface of the platform's most exposed component for no benefit. `ARCHITECTURE.md` §3.4 places report workers on their own zero-egress network for the same reason: the renderer's blast radius is contained by keeping it in one place.

## 3.3 Images Are Never Modified in Place

No `docker exec` installing a package, no configuration file edited inside a running container, no hotfix applied by hand.

A change means a new image, a new tag, and a redeployment. `README.md` §8.2 states the consequence of the alternative, and `RELEASE_PROCESS.md` §9 covers the hotfix path — which is a fast build, not a live edit.

## 3.4 Reproducible Builds

| Requirement |
|-------------|
| Base images pinned by digest, not by tag |
| Dependencies installed from a lock file |
| No `latest` anywhere |
| No network access during a build except to package registries |
| The same commit produces the same image contents |

Pinning by digest rather than tag is the one most often skipped. `../09_TESTING/CI_PIPELINE.md` §9.5 makes the argument for test containers and it applies identically here: a tag repointed upstream silently changes what runs in production, and the resulting failure has no corresponding code change and no obvious cause.

---

# 4. The Backend Image

## 4.1 Structure

```dockerfile
# ─── Stage 1: builder ────────────────────────────────────────
FROM python:3.12-slim@sha256:<digest> AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Build-only system dependencies — absent from the runtime stage
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && \
    uv export --frozen --no-dev -o requirements.txt && \
    pip install --no-cache-dir --prefix=/install -r requirements.txt

# ─── Stage 2: runtime ────────────────────────────────────────
FROM python:3.12-slim@sha256:<digest> AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PATH=/install/bin:$PATH \
    PYTHONPATH=/install/lib/python3.12/site-packages

# Runtime system dependencies only — no compiler
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -r -g 10001 inspectwp \
    && useradd -r -u 10001 -g inspectwp -s /usr/sbin/nologin inspectwp

COPY --from=builder /install /install
WORKDIR /app
COPY --chown=inspectwp:inspectwp ./backend ./backend
COPY --chown=inspectwp:inspectwp ./alembic.ini ./

USER inspectwp

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

EXPOSE 8000
ENTRYPOINT ["gunicorn"]
CMD ["backend.main:app", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     "--workers", "2", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "120", \
     "--graceful-timeout", "30", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
```

## 4.2 The Compiler Does Not Reach the Runtime Stage

`build-essential` is installed in the builder and absent from the runtime.

An attacker with code execution in a container carrying a compiler can build tooling in place. Removing it does not stop a determined attacker who can download a binary — but the runtime has no egress to download from, per `ARCHITECTURE.md` §7.1, so the two constraints compound.

## 4.3 `curl` Is Present Only for the Health Check

The one questionable inclusion, and it is deliberate. A health check needs an HTTP client.

The alternatives are worse: a Python one-liner starts an interpreter per check, and Docker's built-in options do not cover an application-level endpoint. `curl` with no egress route is a client that can reach `localhost` and nothing else.

## 4.4 Gunicorn Manages Uvicorn Workers

`../01_ARCHITECTURE/DECISIONS.md`'s FastAPI choice runs on Uvicorn. Gunicorn supervises.

| Benefit |
|---------|
| Worker restart on crash |
| Graceful shutdown with a drain period |
| Worker recycling to bound memory growth |
| A single process to signal for a reload |

`--graceful-timeout 30` is what makes the rolling restart in `ARCHITECTURE.md` §10.2 drain rather than drop in-flight requests.

## 4.5 Two Gunicorn Workers Per Container, Three Containers

Rather than six workers in one container.

| Consideration | Many workers, one container | Few workers, many containers |
|--------------|----------------------------|------------------------------|
| Crash isolation | A container restart loses all workers | Loses two |
| Rolling deployment | All-or-nothing | One replica at a time |
| Resource limits | Per container only | Per replica |
| Nginx routing | One upstream | Multiple upstreams |

`ARCHITECTURE.md` §8.1 allocates three API replicas at two workers each. The rolling restart in §10.2 requires more than one container to be non-disruptive.

## 4.6 `PYTHONFAULTHANDLER` Is Set

A segmentation fault otherwise produces a container that exits with no output.

With the fault handler enabled, a native crash — most plausibly in a C extension parsing hostile scan content — writes a traceback to stderr, which `LOGGING.md` §5 captures. That is the difference between a diagnosable crash and a mystery.

---

# 5. The Frontend Image

## 5.1 Structure

```dockerfile
# ─── Stage 1: dependencies ───────────────────────────────────
FROM node:22-slim@sha256:<digest> AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts

# ─── Stage 2: builder ────────────────────────────────────────
FROM node:22-slim@sha256:<digest> AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Build-time public values only — NEVER a secret
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_APP_ENV
RUN npm run build

# ─── Stage 3: runtime ────────────────────────────────────────
FROM node:22-slim@sha256:<digest> AS runtime
WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000

RUN groupadd -r -g 10001 nextjs \
    && useradd -r -u 10001 -g nextjs -s /usr/sbin/nologin nextjs

# Next.js standalone output — server, minimal node_modules, static
COPY --from=builder --chown=nextjs:nextjs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nextjs /app/.next/static ./.next/static
COPY --from=builder --chown=nextjs:nextjs /app/public ./public

USER nextjs

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD node -e "fetch('http://localhost:3000/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

EXPOSE 3000
CMD ["node", "server.js"]
```

## 5.2 `ARG` Carries Only Public Values

`NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_APP_ENV`, both public by definition per `ENVIRONMENT_VARIABLES.md` §4.3.

A build argument persists in image layer metadata and is readable by anyone who can pull the image. `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.2 forbids a secret in an `ARG` for exactly this reason, and `../09_TESTING/CI_PIPELINE.md` scans built bundles and image layers for anything else.

## 5.3 `--ignore-scripts` on Install

Package install scripts execute arbitrary code from a dependency at build time.

`../08_SECURITY/XSS.md` §8.3 identifies supply-chain compromise as the residual risk that CSP cannot address, and `../09_TESTING/SECURITY_TESTING.md` §9.2 names pinning and scanning as the primary control. Disabling install scripts removes the easiest execution path for a compromised package.

Any package genuinely requiring a postinstall step is evaluated individually rather than the flag being dropped.

## 5.4 Standalone Output Excludes the Build Toolchain

Next.js standalone output contains the server, the traced subset of `node_modules`, and static assets — not the compiler, not devDependencies, not source.

The runtime image is roughly 180 MB against roughly 1.2 GB for a naïve copy. The security benefit matters more than the size: a smaller dependency surface is a smaller vulnerability surface, and the build toolchain is absent from the running container.

## 5.5 The Health Check Uses Node's Own Fetch

No `curl` in the frontend image, because Node 22 has `fetch` built in.

One fewer binary, and consistent with §7.4's minimal-surface rule.

---

# 6. The Report Worker Image

## 6.1 Structure

```dockerfile
FROM python:3.12-slim@sha256:<digest> AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/chromium

RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
        # Chromium runtime dependencies only
        libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
        libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
        libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2 \
        fonts-liberation fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -r -g 10001 inspectwp \
    && useradd -r -u 10001 -g inspectwp -s /usr/sbin/nologin inspectwp

COPY --from=builder /install /install

# Chromium pinned by Playwright version — never the system browser
RUN playwright install --with-deps chromium \
    && chown -R inspectwp:inspectwp /opt/chromium

WORKDIR /app
COPY --chown=inspectwp:inspectwp ./backend ./backend
USER inspectwp

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD celery -A backend.tasks inspect ping -d celery@$HOSTNAME || exit 1

ENTRYPOINT ["celery"]
CMD ["-A", "backend.tasks", "worker", \
     "--queues", "reports", \
     "--concurrency", "3", \
     "--max-tasks-per-child", "50", \
     "--loglevel", "INFO"]
```

## 6.2 Chromium Is Pinned by Playwright Version

Not installed from the distribution's repositories.

A distribution package updates on rebuild, changing the renderer under a report format whose output is pinned by `../09_TESTING/REGRESSION_TESTING.md` §7.3's structural baselines. A pinned browser build means a renderer change is a deliberate version bump.

## 6.3 `--max-tasks-per-child 50` Bounds Memory Growth

A worker process is recycled after fifty tasks.

`ARCHITECTURE.md` §8.5 notes that a renderer processing hostile content is a plausible source of a memory leak, and `../09_TESTING/LOAD_TESTING.md` §4.2's soak test watches for exactly that over four hours. Recycling bounds the consequence without requiring the leak to be found first.

This is a mitigation rather than a fix, and it is stated as one.

## 6.4 No `--no-sandbox`

Chromium is frequently run with `--no-sandbox` in containers because the sandbox requires privileges the container lacks. That is a real weakening, and it is avoided here.

The container runs with `seccomp` and the necessary user namespace support so Chromium's own sandbox functions. `DOCKER_COMPOSE.md` §5.4 covers the security options.

Chromium's sandbox is the boundary between a compromised renderer and the container, and the renderer parses content harvested from attacker-influenced websites — `../08_SECURITY/XSS.md` §4. Disabling it would remove the innermost layer of a three-layer defence.

## 6.5 Fonts Are Installed Deliberately, and Only Two Sets

Liberation for text and Noto Color Emoji.

A report rendering with missing glyphs is a visible product defect. A container with sixty font packages is unnecessary surface — and font parsing has a long history of memory-safety issues, which matters when the text being rendered originates from a scanned website.

---

# 7. Hardening

## 7.1 The Rules

| Rule | Reason |
|------|--------|
| Non-root user, fixed UID/GID 10001 | `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.4 |
| Login shell set to `nologin` | No interactive access |
| No shell in the production runtime where avoidable | §7.4 |
| No package manager in the runtime stage | No in-place installation |
| No compiler in the runtime stage | §4.2 |
| No secret in any layer | §8 |
| Base pinned by digest | §3.4 |
| Minimal runtime dependencies | Smaller vulnerability surface |
| Read-only root filesystem | `DOCKER_COMPOSE.md` §5.3 |
| No `SUID` binaries beyond the base | Privilege escalation |
| `.dockerignore` excludes `.env`, `.git`, tests | §8.3 |

## 7.2 A Fixed UID Matters for Volume Ownership

UID 10001, not a distribution-assigned one.

A volume written by UID 999 in one image and read by UID 1001 in another produces permission errors that appear only after a base image update. Fixing the UID across all images makes volume ownership stable.

## 7.3 Non-Root Is Not Optional

Root inside a container is not root on the host under user namespace remapping, and it is still the difference between a contained compromise and a container escape via a kernel vulnerability.

Given that scan workers process hostile content by design, the worker images are where this matters most — and they run as UID 10001 like everything else.

## 7.4 Shell Removal Is Partial and Honestly So

`python:3.12-slim` includes a shell, and removing it breaks pip's script wrappers and Docker's `CMD` shell form.

What is done instead:

| Measure |
|---------|
| The application user's login shell is `nologin` |
| `docker exec` into production containers is restricted at the host |
| No shell is invoked by any entrypoint — exec form throughout |
| Interactive access requires host-level privilege |

`../08_SECURITY/SECRETS_MANAGEMENT.md` §10.4's "no shell in production images" is therefore an aspiration partially met, and stating the gap is more useful than implying it is closed. A distroless base would close it and would complicate the Python runtime substantially; the trade is revisited when a distroless Python image with a stable ecosystem is available.

## 7.5 Exec Form Everywhere

`CMD ["gunicorn", ...]` rather than `CMD gunicorn ...`.

Shell form wraps the process in `/bin/sh -c`, which means the application is PID 2 and does not receive `SIGTERM` directly. Graceful shutdown then fails silently, and `ARCHITECTURE.md` §10.3's worker draining stops working — a worker killed rather than drained re-queues its task, and `ADR-010`'s immutability means a duplicate finding cannot be cleaned up afterwards.

## 7.6 Layer Scanning in CI

`../09_TESTING/SECURITY_TESTING.md` §9. Images are scanned on every build and weekly regardless of builds.

| Scanned For |
|-------------|
| Known vulnerabilities in OS packages |
| Known vulnerabilities in language dependencies |
| Secrets in any layer |
| A root user directive |
| A `latest` tag |
| Unexpected `SUID` binaries |

Weekly scanning independent of builds matters for the same reason daily dependency scanning does — `../08_SECURITY/VERIFICATION.md` §10.3: an image becomes vulnerable when a disclosure is published, not when it is rebuilt.

---

# 8. Secrets and Build Context

## 8.1 No Secret Reaches an Image

`../08_SECURITY/SECRETS_MANAGEMENT.md` §10.2:

| Forbidden |
|-----------|
| `ENV` with a secret value |
| `ARG` carrying a secret |
| `.env` copied into an image |
| A credential in a `RUN` command |
| A private key in any layer |

## 8.2 Layer History Is Permanent

A secret in a layer persists even if a later layer deletes the file. `docker history` and layer extraction both retrieve it.

So "add then remove" is not a mitigation. The secret must never enter a layer, and §7.6's scan verifies it.

## 8.3 `.dockerignore` Is a Security File

```
.env
.env.*
!.env.example
.git
.github
**/__pycache__
**/.pytest_cache
tests/
docs/
*.md
node_modules
.next
coverage/
*.pem
*.key
```

Without `.env` excluded, `COPY . .` places every production secret in a layer. Without `.git` excluded, the full commit history — including any secret ever committed, per `../08_SECURITY/SECRETS_MANAGEMENT.md` §6.3 — ships inside the image.

The `.git` exclusion is the one most often forgotten, and it is the one that turns a historical mistake into a shipped artifact.

## 8.4 Secrets Are Injected at Runtime

Environment variables from a `0600` root-owned host file, per `ENVIRONMENT_VARIABLES.md` §3.1.

The `_FILE` suffix convention in `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.3 is supported, so file-based delivery — Docker secrets, or a Phase 3 secret manager — requires no image change.

## 8.5 Build Caching Must Not Cache a Secret

BuildKit's `--mount=type=secret` is used where a build genuinely needs a credential — a private package registry, for instance.

A mounted secret is available during a `RUN` step and is not written to a layer. Passing the same value as an `ARG` would be.

---

# 9. Versioning

## 9.1 Tags

| Tag | Meaning | Retention |
|-----|---------|-----------|
| `<commit-sha>` | The immutable build identity | 1 year |
| `v<semver>` | A tagged release | Permanent |
| `staging` | Currently on staging | Moving |
| `production` | Currently in production | Moving |

## 9.2 Deployment References a SHA, Never a Moving Tag

`CI_CD.md` §5. A deployment pins `inspectwp-api:a3f7b91`, not `inspectwp-api:production`.

| Reason |
|--------|
| A restart pulls the same image, not whatever the tag now points to |
| Rollback is deploying a known SHA — `ARCHITECTURE.md` §10.4 |
| The running version is unambiguous |
| A concurrent deployment cannot change what a restarting container gets |

The moving tags exist for human convenience in inspecting what is deployed. Nothing reads them.

## 9.3 SHA Tags Are Retained for a Year

Rollback needs the previous image, and "previous" occasionally means several releases back.

`../09_TESTING/CI_PIPELINE.md` §10 retains benchmark results for the same span, for the same reason: a year covers enough releases to be useful.

## 9.4 `latest` Is Never Used

Not for base images, not for InspectWP images, not in development.

`latest` makes a build non-reproducible and a deployment non-deterministic. §7.6's scan fails a build containing it, which is stronger than a convention.

---

# 10. Health Checks

## 10.1 Per Image

| Image | Check | Interval | Start Period |
|-------|-------|---------:|-------------:|
| `api` | `GET /health` | 15 s | 20 s |
| `frontend` | `GET /api/health` | 15 s | 15 s |
| `worker` | Celery inspect ping | 30 s | 30 s |
| `worker-report` | Celery inspect ping | 30 s | 30 s |

## 10.2 The Start Period Prevents Restart Loops

A container that fails its health check during startup is restarted. If startup takes longer than the check allows, it restarts forever without ever becoming ready.

`--start-period` suppresses failures during initialization. Twenty seconds for the API covers connection pool establishment and the startup validation sequence in `ENVIRONMENT_VARIABLES.md` §8.1.

## 10.3 The API Health Check Verifies Dependencies

`ARCHITECTURE.md` §6.5. A container that is running but cannot reach PostgreSQL is not healthy, and Nginx should route around it.

Checking only that the process responds would mark a functionally dead replica as healthy.

## 10.4 It Reports Presence, Never Values

`../08_SECURITY/SECRETS_MANAGEMENT.md` §9.1. `"configured": true` answers whether a key is set; the key never appears, and neither does its length or a prefix.

A health endpoint is frequently unauthenticated and frequently scraped, which makes it a plausible disclosure surface.

## 10.5 Worker Health Uses Celery's Own Ping

A worker has no HTTP endpoint. `celery inspect ping` confirms the worker is connected to the broker and responsive.

Checking only that the process exists would mark a worker healthy while it was disconnected from Redis and consuming nothing.

## 10.6 The Health Check Does Not Verify Business Correctness

`GET /health` confirms reachability of dependencies. It does not run a scan, generate a report, or call an AI provider.

A health check that exercised real work would make dependency latency a restart trigger — an AI provider timing out would cycle every API container. `MONITORING.md` §5 covers deep checks separately, on a schedule, without a restart consequence.

---

# 11. Build Optimization

## 11.1 Layer Ordering

```
Base image                          rarely changes
      │
System packages                     rarely changes
      │
Dependency manifests                changes on dependency updates
      │
Installed dependencies              changes on dependency updates
      │
Application source                  changes constantly
```

Copying source before installing dependencies would invalidate the dependency layer on every commit, turning a thirty-second build into a four-minute one.

## 11.2 Cache Sources in CI

`../09_TESTING/CI_PIPELINE.md` §9.3 caches Docker layers keyed on Dockerfile and lock file hashes.

| Cached | Invalidated By |
|--------|----------------|
| Base image | A digest change |
| System package layer | A Dockerfile change |
| Dependency layer | A lock file change |
| Source layer | Any commit |

## 11.3 Image Sizes

| Image | Target | Composition |
|-------|-------:|-------------|
| `api` | 220 MB | Python slim + dependencies + source |
| `frontend` | 180 MB | Node slim + standalone output |
| `worker` | 240 MB | API plus scanner dependencies |
| `worker-report` | 550 MB | Worker plus Chromium and fonts |

## 11.4 Size Matters for Deployment Speed, Not Only Storage

A 550 MB image pulls in roughly twenty seconds on a fast link. A 1.5 GB image takes a minute, and a rolling deployment across replicas multiplies it.

`ARCHITECTURE.md` §10.2's one-replica-at-a-time restart means image size directly affects how long a deployment leaves the platform at reduced capacity.

## 11.5 A Cold Cache Must Not Break the CI Budget

`../09_TESTING/CI_PIPELINE.md` §9.4. A full rebuild of all four images takes roughly six minutes, and the build stage's three-minute budget assumes a warm cache.

The images are built in parallel and the frontend and backend caches are independent, so a lock file change in one does not invalidate the other. Designing for the warm case only means the first build after a dependency update blows the budget — which is exactly when a pull request most needs iteration.

---

# 12. Rules

| Rule |
|------|
| One concern per image; Chromium in exactly one |
| Images are never modified in place |
| Base images are pinned by digest, never by tag |
| `latest` is never used and fails a scan |
| Multi-stage builds keep compilers out of the runtime |
| Every image runs as non-root with fixed UID/GID 10001 |
| The application user's login shell is `nologin` |
| Shell removal is partial; the gap is documented |
| Exec form is used for every `ENTRYPOINT` and `CMD` |
| `PYTHONFAULTHANDLER` is enabled |
| Chromium runs with its sandbox intact; `--no-sandbox` is not used |
| Chromium is pinned by Playwright version |
| Report workers recycle after 50 tasks |
| Only the two required font sets are installed |
| No secret appears in any layer, `ENV`, or `ARG` |
| Add-then-remove is not a mitigation for a layered secret |
| `.dockerignore` excludes `.env` and `.git` |
| BuildKit secret mounts are used where a build needs a credential |
| npm installs run with `--ignore-scripts` |
| Deployments reference a SHA tag, never a moving tag |
| SHA tags are retained for one year |
| Every image declares a health check with a start period |
| The API health check verifies dependencies and reports presence only |
| Worker health uses Celery's own ping |
| Health checks never exercise business work |
| Layers are ordered from least to most volatile |
| Images are scanned on every build and weekly regardless |

---

# 13. Summary

Four images, one concern each, and the most consequential structural decision is that Chromium lives in exactly one of them. Putting a browser engine in the API image would mean every API replica carries a renderer it never invokes, expanding the attack surface of the platform's most exposed component for no benefit — and the renderer is precisely the component that parses content harvested from attacker-influenced websites.

Three hardening choices deserve emphasis. Chromium runs with its **sandbox intact**, avoiding the `--no-sandbox` flag that containerized deployments commonly reach for; that sandbox is the innermost layer of a three-layer defence around a renderer processing hostile input, and disabling it for convenience would remove the layer closest to the threat. Exec form is used for every entrypoint, because shell form makes the application PID 2 and it never receives `SIGTERM` — graceful shutdown then fails silently, worker draining stops working, and a killed worker re-queues a task whose duplicate findings cannot be cleaned up afterwards under immutability. And `PYTHONFAULTHANDLER` is enabled so a native crash, most plausibly in a C extension parsing hostile scan content, produces a traceback rather than a container that exits with no output.

One hardening rule is only partially met and is stated as such. `python:3.12-slim` includes a shell, and removing it breaks pip's script wrappers, so the security documentation's "no shell in production images" is approximated with a `nologin` login shell, restricted `docker exec` at the host, and no shell invoked by any entrypoint. A distroless base would close the gap and complicate the Python runtime substantially; naming the gap is more useful than implying it is closed.

Two secret-handling points are absolute rather than best-effort. A secret in an image layer persists even if a later layer deletes the file, so **add-then-remove is not a mitigation** — the value must never enter a layer, and a CI scan verifies it. And `.dockerignore` must exclude `.git`, which is the exclusion most often forgotten and the one that turns any secret ever committed into a shipped artifact.

Versioning is by commit SHA, and deployments reference the SHA rather than a moving tag. That means a restarting container pulls the same image rather than whatever the tag now points to, a rollback is deploying a known SHA rather than reverting and rebuilding, and a concurrent deployment cannot change what a restarting replica receives. The moving `staging` and `production` tags exist for humans to inspect; nothing reads them.

Finally, image size matters for a reason beyond storage. Because deployments replace one replica at a time, pull time directly determines how long the platform runs at reduced capacity — which is why the frontend uses Next.js standalone output at 180 MB rather than a naïve copy at 1.2 GB, and why that choice is a security benefit too: the build toolchain is absent from the running container.

---

# 14. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER_COMPOSE.md`
- `CELERY.md`
- `MONITORING.md`
- `CI_CD.md`
- `RELEASE_PROCESS.md`
- `PRODUCTION_CHECKLIST.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/VERIFICATION.md`
- `../09_TESTING/REGRESSION_TESTING.md`
- `../09_TESTING/SECURITY_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../09_TESTING/CI_PIPELINE.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Docker specification |
