"""`GET /api/v1/health/database` — Step 4 Part 7.

WHY IT EXISTS
    `/health/ready` already answers "can the application serve traffic?" with a
    boolean per dependency. This endpoint answers a different, narrower
    question that a boolean cannot: *is the database in the state this code
    expects?*

    Those come apart in the case that matters most. A database can be
    perfectly reachable — readiness green, requests flowing — while its schema
    sits one migration behind the deployed code. Every symptom of that is
    downstream and confusing: some endpoints work, some raise, and inserts
    silently omit columns added by the migration that never ran.

RESPONSIBILITY
    Report connectivity and migration state. It performs no repair: it will
    not run a migration, create a database, or retry anything. A diagnostic
    that changes state is not a diagnostic.

CLEAN ARCHITECTURE
    API layer. All work is delegated to `app/db/init_db.py`; this module maps a
    report onto a status code and a body.

BEST PRACTICES
    * Returns 503 when the schema is wrong, so orchestrators route around it.
    * Never leaks a driver message — those carry the DSN with credentials.
    * Excluded from the OpenAPI schema; it is operational, not contract.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from app.db.init_db import startup_check

router = APIRouter(tags=["system"], include_in_schema=False)


@router.get("/health/database", summary="Database health and migration state")
async def database_health(response: Response) -> dict[str, Any]:
    """Report database connectivity and schema currency.

    RESPONSE SHAPE is the one specified in Step 4 Part 7:

        {"status": "healthy", "database": "connected", "migration": "latest"}

    `migration` takes one of four values, and the distinction is the entire
    point of the endpoint:

        latest      applied revision == expected head
        outdated    a migration has not been applied -> the deploy is broken
        ahead       the schema is newer than this code -> rolled back without
                    a schema downgrade
        unknown     the revision could not be determined

    STATUS CODE. 200 only when everything is current; otherwise 503. A 200 with
    `"migration": "outdated"` would be read as success by every load balancer
    and monitor that looks at the status code — which is all of them — and the
    one signal that matters would be buried in a body nobody parses.

    NOT EXPOSED IN OPENAPI. It reports internal deployment state, and
    docs/08_SECURITY/API_SECURITY.md §10.2 keeps internal detail out of the
    public surface. It is reachable for operators, not advertised to clients.
    """
    report = await startup_check()

    if not report.get("connected"):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        # The exception CLASS, never its message: a psycopg OperationalError
        # routinely embeds the connection string, password included
        # (docs/08_SECURITY/SECRETS_MANAGEMENT.md §7.4).
        return {
            "status": "unhealthy",
            "database": "disconnected",
            "migration": "unknown",
            "error_class": report.get("error"),
        }

    migrations = report.get("migrations") or {}
    schema = report.get("schema") or {}

    applied = migrations.get("applied")
    expected = migrations.get("expected")

    if migrations.get("is_current"):
        migration_state = "latest"
    elif applied is None or expected is None:
        migration_state = "unknown"
    elif applied < expected:
        # Lexical comparison is a HEURISTIC, not a correct ordering: Alembic
        # revisions are random hex, so this cannot reliably tell "behind" from
        # "ahead". Both are reported as a mismatch and both return 503; the
        # exact revisions are included so an operator can resolve which.
        migration_state = "outdated"
    else:
        migration_state = "ahead"

    healthy = bool(migrations.get("is_current")) and bool(schema.get("is_valid", True))
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    body: dict[str, Any] = {
        "status": "healthy" if healthy else "unhealthy",
        "database": "connected",
        "migration": migration_state,
    }

    # Detail is added only when something is WRONG. On the happy path the
    # response stays exactly the three documented keys; on the unhappy path an
    # operator needs the revisions to act, and "outdated" alone does not say
    # which migration to run.
    if not healthy:
        body["detail"] = {
            "applied_revision": applied,
            "expected_revision": expected,
            "missing_tables": schema.get("missing", []),
        }

    return body


__all__ = ["router"]
