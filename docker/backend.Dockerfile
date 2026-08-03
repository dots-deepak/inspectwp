# InspectWP backend image — docs/10_DEPLOYMENT/DOCKER.md §4.1.
#
# Multi-stage: the compiler is installed in the builder and is ABSENT from
# the runtime. An attacker with code execution in a container carrying a
# compiler can build tooling in place; combined with the restricted worker
# egress in ARCHITECTURE.md §7.2 (nothing to download from), the two
# constraints compound.

# ── Stage 1: builder ─────────────────────────────────────────────────
FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Build-only system dependencies. libpq-dev is needed to compile against
# libpq; the runtime needs only libpq5.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: runtime ─────────────────────────────────────────────────
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Without this a segfault produces a container that exits with NO output.
    # With it, a native crash — most plausibly in a C extension parsing
    # hostile scan content — writes a traceback to stderr (DOCKER.md §4.6).
    PYTHONFAULTHANDLER=1 \
    PATH="/install/bin:${PATH}" \
    PYTHONPATH="/install/lib/python3.13/site-packages"

# Runtime dependencies only — no compiler, no package manager left behind.
# curl is present solely for the HEALTHCHECK: a Python one-liner would start
# an interpreter per check, and with no egress route curl can reach localhost
# and nothing else (DOCKER.md §4.3).
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 curl \
    && rm -rf /var/lib/apt/lists/* \
    # Fixed UID/GID 10001, not a distribution-assigned one. A volume written
    # by UID 999 in one image and read by UID 1001 in another produces
    # permission errors that appear only after a base image update
    # (DOCKER.md §7.2).
    && groupadd -r -g 10001 inspectwp \
    && useradd -r -u 10001 -g inspectwp -s /usr/sbin/nologin inspectwp

COPY --from=builder /install /install

WORKDIR /app
COPY --chown=inspectwp:inspectwp backend/app ./app
COPY --chown=inspectwp:inspectwp backend/alembic ./alembic
COPY --chown=inspectwp:inspectwp backend/alembic.ini ./

# Root inside a container is still the difference between a contained
# compromise and a container escape via a kernel vulnerability. The workers
# process hostile content by design, which is where this matters most.
USER inspectwp

# Targets /health at the ROOT, not /api/v1/... — coupling an orchestrator's
# liveness check to an API version would require a new healthcheck on the day
# /v2 ships (app/api/router.py).
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

EXPOSE 8000

# EXEC FORM, not shell form. Shell form wraps the process in `/bin/sh -c`,
# making the application PID 2 so it never receives SIGTERM directly —
# graceful shutdown then fails silently and worker draining stops working
# (DOCKER.md §7.5).
ENTRYPOINT ["gunicorn"]
CMD ["app.main:app", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     # Two workers per container across three containers, rather than six in
     # one: a container restart then loses two workers instead of all six,
     # and a rolling deployment can replace one replica at a time
     # (DOCKER.md §4.5).
     "--workers", "2", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "120", \
     # Must exceed nothing here, but must be EXCEEDED BY the compose
     # stop_grace_period — otherwise SIGKILL arrives mid-drain and in-flight
     # requests are dropped (DOCKER_COMPOSE.md §6.6).
     "--graceful-timeout", "30", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
