"""Celery application. Configuration only — NO TASKS IN STEP 2.

docs/10_DEPLOYMENT/CELERY.md. The settings below are not defaults; several
are deliberate departures from Celery's defaults, and each one prevents a
specific failure.

Queues are declared now because docs/10_DEPLOYMENT/CELERY.md §4.2 requires
routing to be EXPLICIT per task: a report task falling through to the default
queue would run on a scan worker without Chromium, and a scan-adjacent task
falling through would run correctly while being invisible to queue-depth
monitoring for `scans` — the second being the dangerous case.
"""

from __future__ import annotations

from celery import Celery
from celery.signals import worker_process_init

from app.config.settings import get_settings

settings = get_settings()

celery_app = Celery("inspectwp")

celery_app.conf.update(
    broker_url=settings.celery_broker,
    result_backend=settings.celery_backend,
    # ── Serialization ────────────────────────────────────────────────
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Pickle would let a compromised broker execute arbitrary code on a
    # worker. JSON also enforces CELERY.md §6.6: task arguments are
    # IDENTIFIERS, never ORM objects — a serialized object is a snapshot
    # taken before the transaction committed, while an id makes the worker
    # re-read current state.
    timezone="UTC",
    enable_utc=True,
    # ── Delivery guarantees ──────────────────────────────────────────
    # Acknowledge on COMPLETION, not receipt. A worker killed mid-task then
    # leaves the message unacknowledged and the broker redelivers it;
    # without this, a killed worker loses the task silently (CELERY.md §6.3).
    task_acks_late=True,
    # Completes the guarantee: without it, a message whose worker died is
    # acknowledged as failed rather than redelivered (§6.5).
    task_reject_on_worker_lost=True,
    # Celery's default reserves several messages per worker process. For
    # tasks lasting tens of seconds that is actively harmful: a worker holds
    # tasks it has not started, blocking a free worker, and a restart
    # re-queues all of them. It also confuses the per-domain scan accounting
    # between "queued" and "running" (§6.2).
    worker_prefetch_multiplier=1,
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    # ── Bounds ───────────────────────────────────────────────────────
    # A hostile target that accepts a connection and sends one byte per
    # minute would otherwise hold a worker forever; a handful of them
    # exhausts the pool — a denial of service delivered by the sites we scan
    # (docs/09_TESTING/LOAD_TESTING.md §10.4).
    task_time_limit=180,
    # The SOFT limit fires first so the task can record a failure reason
    # before the hard limit terminates the child. That is the difference
    # between a scan that failed with `timeout` and one that vanished (§10.6).
    task_soft_time_limit=150,
    # Recycle children to bound memory growth. A mitigation, not a fix —
    # docs/10_DEPLOYMENT/DOCKER.md §6.3.
    worker_max_tasks_per_child=200,
    result_expires=3600,
    # ── Queues ───────────────────────────────────────────────────────
    task_default_queue="default",
    # Explicit routing arrives with the tasks themselves. A task landing in
    # `default` unrouted is logged at WARNING rather than silently accepted
    # (§4.3).
    task_routes={
        "app.workers.tasks.scan.*": {"queue": "scans"},
        "app.workers.tasks.verification.*": {"queue": "scans"},
        "app.workers.tasks.report.*": {"queue": "reports"},
        # A DEDICATED QUEUE, not `default`. An SMTP handshake blocks for seconds
        # against a sick provider, and a mail backlog on `default` would delay
        # maintenance tasks behind it. It also makes queue depth for "is mail
        # flowing" answerable on its own.
        "app.workers.tasks.email.*": {"queue": "emails"},
        "app.workers.tasks.ai.*": {"queue": "default"},
        "app.workers.tasks.maintenance.*": {"queue": "default"},
    },
    # ── Logging ──────────────────────────────────────────────────────
    # Do not let Celery replace the structlog configuration with its own
    # format. `worker_redirect_stdouts=False` matters most: with it enabled a
    # stray `print()` in task code becomes an unstructured WARNING line and
    # is a plausible route for an unredacted value to appear
    # (docs/10_DEPLOYMENT/LOGGING.md §7.4).
    worker_hijack_root_logger=False,
    worker_redirect_stdouts=False,
)

# Task modules are imported EXPLICITLY rather than autodiscovered.
#
# `autodiscover_tasks()` fails silently when a module is missing or raises on
# import: the worker starts, the task is simply unregistered, and the first
# symptom is a message sitting in the queue forever. An explicit import fails
# at worker startup instead, where it is visible.
#
# CELERY.md §4.3 applies the same reasoning to routing — an unrouted task is a
# configuration error, not a default.
# EVERY TASK MODULE MUST BE LISTED HERE. `app.workers.tasks.email` was added with
# the mailer and not added to this tuple, so the worker started cleanly, refused
# every queued message with "Received unregistered task of type
# app.workers.tasks.email.send", and the mail sat in Redis. That is exactly the
# silent failure the explicit-import argument above is meant to prevent — the
# argument only holds if the list is kept complete, which a test now enforces.
celery_app.conf.imports = (
    "app.workers.tasks.scan",
    "app.workers.tasks.email",
)


@worker_process_init.connect
def _load_scanner(**_: object) -> None:
    """Register every rule pack and scanner module in each worker process.

    THE WORKER IS WHERE SCANS ACTUALLY RUN, so it needs both registries populated.
    `app.main`'s lifespan does not run here — a Celery worker never constructs the
    FastAPI app — and a worker with an empty registry would execute scans that
    found nothing and completed successfully, which is the worst possible failure
    mode for a security scanner.

    BOTH REGISTRIES, NOT JUST THE RULES. An empty MODULE registry is the same
    failure with a different cause: the orchestrator runs zero modules, so no
    evidence is collected and no rule is reached, and the scan still reports
    `completed`.

    `worker_process_init` rather than `worker_init`, because the prefork pool
    forks after `worker_init`: registering in the parent would rely on the
    registries surviving a fork intact. They would, today, but the dependency is
    invisible and would break the moment the pool changed to spawn.

    Both loaders are idempotent, so a solo-pool worker that somehow triggers both
    signals registers once.
    """
    from app.scanners.modules import load_modules
    from app.scanners.rules import load_all

    load_all()
    load_modules()


__all__ = ["celery_app"]
