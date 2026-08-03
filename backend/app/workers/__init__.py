"""Celery tasks and worker entrypoints.

Tasks accept identifiers only, never ORM objects, and are enqueued
AFTER commit (docs/10_DEPLOYMENT/CELERY.md §6.6, §6.7).
"""
