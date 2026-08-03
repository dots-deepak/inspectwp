"""Celery tasks.

One module per domain, routed by name per docs/10_DEPLOYMENT/CELERY.md §4.2:

    backend.tasks.scan.*         -> `scans`
    backend.tasks.verification.* -> `scans`
    backend.tasks.report.*       -> `reports`
    backend.tasks.ai.*           -> `default`

§4.3 makes an unrouted task a CONFIGURATION ERROR rather than a default: a task
that lands on the wrong queue is consumed by a worker sized for different work,
and a scan on the report queue would block report rendering behind a
thirty-second HTTP fetch.
"""
