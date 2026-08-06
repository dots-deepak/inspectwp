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
    admin,
    auth,
    catalog,
    comparison,
    findings,
    health,
    health_database,
    knowledge_base,
    profile,
    projects,
    scans,
    scores,
    system,
    users,
    verification,
    websites,
)

router = APIRouter()

# Step 5 — docs/04_API/AUTHENTICATION.md §5. Every route is public except
# `/auth/logout`, `/auth/logout-all`, and `/auth/me`, which declare their own
# dependency. §14 lists the public set.
router.include_router(auth.router)

# docs/04_API/profile.md. A singleton — `API_GUIDELINES.md` §91: it "always
# resolves to the authenticated user's profile and takes no identifier", so
# there is no object reference in any of its paths to authorize against.
#
# Registered before `projects.router` for no functional reason — `/profile` and
# `/profile/reset` overlap nothing — but it keeps the account-scoped singletons
# next to `/auth` and away from the tenant-scoped collections below.
router.include_router(profile.router)

# docs/04_API/users.md §7. `/users/me` takes no path parameter — §154: it
# "resolves from the `sub` claim of the access token rather than from a path
# parameter. There is no way to request another account through this route, which
# removes an entire category of authorization bug."
router.include_router(users.router)

# docs/04_API/users.md §10 and knowledge_base.md §10. EVERY route under /admin
# requires the administrator role, and NONE of them reads tenant data — §494:
# administrator capability "does not include reading a customer's projects,
# websites, findings, or reports". Keeping them in one module is what makes that
# checkable by reading one file.
router.include_router(admin.router)

# docs/04_API/knowledge_base.md §6. PUBLIC — no authentication dependency, per §58
# and `AUTHENTICATION.md` §14. §60: the catalog is "published capability
# documentation: a prospective customer evaluating InspectWP should be able to see
# exactly which checks it performs." Safe because §62 guarantees no finding,
# website or score is reachable through it — the resource has no ownership
# dimension at all.
router.include_router(catalog.router)

# docs/04_API/knowledge_base.md §8. Also PUBLIC (§58). §60: the Knowledge Base
# "is general security guidance, not customer data — what HSTS is and how to enable
# it on Nginx belongs to the industry, not to one tenant."
#
# Draft and review articles are invisible, enforced in the SERVICE rather than here
# so that a future `/findings/{id}/guidance` reusing it cannot omit the filter —
# which is precisely how unreviewed remediation advice would reach a customer (§68).
router.include_router(knowledge_base.router)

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
