"""The worker must know about every task, and route every task it knows.

WHY THIS FILE EXISTS. `app.workers.tasks.email` was written, routed to its own
queue, and never added to `celery_app.conf.imports`. Nothing failed. The worker
started cleanly, the API queued messages successfully, and every one of them was
refused at the far end with:

    Received unregistered task of type 'app.workers.tasks.email.send'

The mail then sat in Redis. No test covered it because every email test patched
the queue rather than running a worker, and the API side of the call genuinely
worked — the break was between two halves that were each fine.

`celery_app.py` argues for explicit imports over `autodiscover_tasks()` on the
grounds that an explicit list "fails at worker startup instead, where it is
visible". That argument only holds while the list is complete, and nothing was
checking. This is what checks.
"""

from __future__ import annotations

import pkgutil

import app.workers.tasks as tasks_package
from app.workers.celery_app import celery_app


def _task_modules() -> set[str]:
    """Every module under `app.workers.tasks` that defines a Celery task."""
    found: set[str] = set()
    for info in pkgutil.iter_modules(tasks_package.__path__):
        if info.name.startswith("_"):
            continue
        module_name = f"{tasks_package.__name__}.{info.name}"
        module = __import__(module_name, fromlist=["x"])
        # A module counts if anything in it carries Celery's task marker.
        if any(hasattr(getattr(module, name, None), "delay") for name in dir(module)):
            found.add(module_name)
    return found


class TestTaskRegistration:
    def test_every_task_module_is_imported_by_the_worker(self) -> None:
        """THE ONE THAT WOULD HAVE CAUGHT THE EMAIL BUG.

        A module on disk that is missing from `conf.imports` produces a worker
        that starts, accepts the connection, and refuses the message — a failure
        visible only in worker logs nobody is reading at the time.
        """
        declared = set(celery_app.conf.imports or ())
        on_disk = _task_modules()

        missing = sorted(on_disk - declared)
        assert missing == [], (
            f"{len(missing)} task module(s) exist but are not in "
            f"`celery_app.conf.imports`, so the worker will refuse their messages: {missing}"
        )

    def test_no_declared_module_is_missing_from_disk(self) -> None:
        """The reverse. A stale entry stops the worker at startup with an import
        error, which is loud — but it stops it, and the message is about a module
        rather than about the deployment that deleted it."""
        for module_name in celery_app.conf.imports or ():
            __import__(module_name, fromlist=["x"])

    def test_every_registered_task_has_an_explicit_route(self) -> None:
        """`CELERY.md` §4.3: an unrouted task is a configuration error, not a
        default.

        A task falling through to `default` runs on whatever worker happens to be
        listening — an email task on a scan worker occupies a slot sized for
        thirty-second HTTP work, and its queue depth stops meaning anything.
        """
        # Import so the registry is populated in this process.
        for module_name in celery_app.conf.imports or ():
            __import__(module_name, fromlist=["x"])

        routes = celery_app.conf.task_routes or {}
        unrouted = []
        for name in celery_app.tasks:
            if not name.startswith("app."):
                continue
            prefix = name.rsplit(".", 1)[0] + ".*"
            if prefix not in routes:
                unrouted.append(name)

        assert unrouted == [], f"tasks with no explicit route: {sorted(unrouted)}"

    def test_the_queues_a_worker_must_consume_are_discoverable(self) -> None:
        """Every routed queue named in one place, so starting a worker that
        consumes only some of them is a visible choice rather than an oversight.

        A worker started without `emails` looks healthy and silently never sends
        mail — the same shape of failure as the unregistered task.
        """
        routes = celery_app.conf.task_routes or {}
        queues = {route["queue"] for route in routes.values()}

        assert queues == {"scans", "reports", "emails", "default"}, queues
