"""API version 1.

The `/v1` segment is MANDATORY — there is no unversioned alias
(docs/04_API/API_GUIDELINES.md §4.1, docs/04_API/VERSIONING.md). A client
that pins nothing would otherwise break silently on a major version.

Resource routers (websites, scans, findings, reports) are registered here as
they are implemented. The empty stub modules `auth.py`, `scan.py`,
`website.py`, and `report.py` are intentionally NOT imported: they belong to
features excluded from this step.
"""

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    comparison,
    findings,
    health,
    health_database,
    projects,
    scans,
    scores,
    system,
    verification,
    websites,
)

router = APIRouter()

# Step 5 — docs/04_API/AUTHENTICATION.md §5. Every route is public except
# `/auth/logout`, `/auth/logout-all`, and `/auth/me`, which declare their own
# dependency. §14 lists the public set.
router.include_router(auth.router)

# Step 6 — docs/04_API/projects.md. Every route requires authentication;
# ownership resolves as `projects.owner_id = current_user` (§13.1).
router.include_router(projects.router)

# Step 7 — docs/04_API/websites.md. Ownership resolves through the project:
# `websites -> projects.owner_id = current_user` (§13.1).
router.include_router(websites.router)

# Step 8 — docs/04_API/websites.md §8. Registered AFTER websites.router so the
# more specific `/websites/{id}/verification*` paths are matched by their own
# routes; Starlette matches in registration order and the two do not overlap.
router.include_router(verification.router)

# Step 9 — docs/04_API/scans.md. Ownership resolves through
# `scan_sessions -> websites -> projects.owner_id` (§13.1 of AUTHENTICATION.md).
router.include_router(scans.router)

# Step 20 — docs/04_API/findings.md. Ownership resolves through
# `finding_instances -> websites -> projects.owner_id`, which §11.1 calls "the deepest
# chain in the platform".
router.include_router(findings.router)

# The nested collections `/websites/{id}/findings` and `/scans/{id}/findings` (§5.6).
# Registered AFTER the websites and scans routers so each specific path is matched by
# its own route; Starlette matches in registration order and none of these overlap.
router.include_router(findings.nested_router)

# Step 22 — the Security Score Engine's read surface. Three nested routers,
# registered AFTER the scans, websites and projects routers so each specific
# `/score` path is matched by its own route.
router.include_router(scores.scan_router)
router.include_router(scores.website_router)
router.include_router(scores.project_router)

# Step 22 — docs/04_API/scans.md §11. Scan comparison. Registered AFTER the scans
# router so `/scans/{id}/comparison` is matched by its own route; the two aliases the
# Step 24 brief asks for live alongside it and call the same service.
router.include_router(comparison.router)

# Documented contract — docs/04_API/API_GUIDELINES.md §2.
router.include_router(system.router)

# Explicitly requested in Step 2 §7. See health.py for the divergence note.
router.include_router(health.router)

# Step 4 Part 7 — `/api/v1/health/database`. Registered AFTER health.py so the
# more specific path is matched by its own route rather than shadowed; Starlette
# matches in registration order, and `/health` does not pattern-match
# `/health/database`, so the two coexist without ambiguity.
router.include_router(health_database.router)

__all__ = ["router"]
