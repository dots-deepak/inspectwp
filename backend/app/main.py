"""FastAPI application factory.

An explicit `create_app()` rather than a module-level `app = FastAPI()`
constructed by import side effect. Importing this module no longer builds an
application, which means a test can construct one with overridden settings,
and `docs/09_TESTING/API_TESTING.md` §4.1 can dispatch requests into the ASGI
app in-process — no port binding, no startup wait, no readiness race.

A module-level `app` is still exported at the bottom, because
`uvicorn app.main:app` and the Docker CMD expect it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router, probe_router
from app.config.settings import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.core.platform import configure_event_loop_policy
from app.db.redis import close_redis
from app.db.session import dispose_engine
from app.exceptions import register_exception_handlers
from app.middleware import (
    RateLimitMiddleware,
    RequestIDMiddleware,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
)
from app.scanners.modules import load_modules
from app.scanners.rules import load_all

logger = get_logger(__name__)

# Must run at import, before uvicorn creates its event loop. No-op on Linux,
# so the containers are unaffected; on Windows it is what lets a local
# `uvicorn app.main:app` reach PostgreSQL at all.
configure_event_loop_policy()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup and shutdown.

    Connections are NOT opened eagerly at startup. The engine and Redis pool
    are created lazily on first use, so the application starts even when a
    dependency is briefly unavailable and reports that fact through
    `/health/ready` — which is what lets the load balancer route around a
    replica instead of the container entering a restart loop
    (docs/10_DEPLOYMENT/MONITORING.md §4.3).

    Shutdown disposes both, so a rolling restart drains cleanly rather than
    dropping pooled connections mid-request
    (docs/10_DEPLOYMENT/ARCHITECTURE.md §10.2).

    RULE PACKS ARE THE EXCEPTION TO THE LAZY RULE. They ARE loaded eagerly,
    because a malformed or duplicate rule must stop the process rather than
    surface on the first scan (RULE_ENGINE.md §8). Loading is a set of imports
    with no I/O, so it cannot fail for an environmental reason — if it fails, the
    build is wrong, and starting anyway would serve scans that silently check
    less than the catalog advertises.
    """
    settings = get_settings()

    logger.info(
        "application.starting",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        api_prefix=settings.API_PREFIX,
        # Truncated hashes, never values. Identical fingerprints across
        # environments mean separation has failed and a staging token would
        # authenticate against production
        # (docs/08_SECURITY/SECRETS_MANAGEMENT.md §13.4).
        **settings.secret_fingerprints(),
    )

    # Reported at startup so a deployment that registers fewer rules than the
    # previous one is visible. Nothing else would surface it: the scans keep
    # succeeding, they just check less.
    #
    # The API process does not run scans — the Celery worker does — but it loads
    # both anyway, so a malformed rule or an unregisterable module fails the
    # deployment's first health check rather than its first scan.
    logger.info("rule_registry.loaded", rules=load_all(), modules=load_modules())

    yield

    logger.info("application.stopping")
    await dispose_engine()
    await close_redis()
    logger.info("application.stopped")


def _setup_middleware(app: FastAPI, settings: Settings) -> None:
    """Register middleware in the correct order.

    Starlette runs middleware OUTERMOST-FIRST inbound, and registration is
    LIFO — the last `add_middleware` call runs first. So this list is written
    bottom-up relative to execution:

        RequestID        outermost — every log line and error needs the id
          └─ Logging     times the handler, needs the id already bound
              └─ CORS    must see the final response
                  └─ SecurityHeaders  innermost — stamps every response

    Request ID is outermost deliberately: if it ran later, a failure in an
    outer layer would produce an error response with no correlation id, and
    docs/04_API/ERROR_HANDLING.md §4.2 requires `request_id` to be ALWAYS
    present.
    """
    app.add_middleware(SecurityHeadersMiddleware)
    # Inside CORS and outside the handler. INSIDE CORS so a 429 carries the CORS
    # headers a browser needs to read it — a refusal the browser cannot parse is
    # indistinguishable from a network failure. OUTSIDE the handler so a refused
    # request costs no database work, which is the point of refusing it.
    app.add_middleware(RateLimitMiddleware)

    # Exact-match origins from configuration. No wildcard — settings rejects
    # one at startup, and it cannot be combined with credentials anyway
    # (docs/08_SECURITY/API_SECURITY.md §5.2).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ALLOWED_ORIGINS,
        # Required for the refresh cookie, which is why the wildcard is
        # structurally unavailable rather than merely forbidden.
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        # RATE_LIMITING.md §10.1: all four rate-limit headers are exposed, "so
        # browser clients can read them". A limit a client cannot see is a limit it
        # cannot pace itself against.
        expose_headers=[
            "X-Request-ID",
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "X-RateLimit-Bucket",
        ],
        max_age=600,
    )

    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(RequestIDMiddleware)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the application."""
    settings = settings or get_settings()

    # Console rendering locally where a person reads it; JSON everywhere a
    # shipper does (docs/10_DEPLOYMENT/LOGGING.md §4.1).
    configure_logging(
        level=settings.LOG_LEVEL,
        json_output=settings.ENVIRONMENT != "local",
    )

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Passive WordPress security auditing platform.",
        lifespan=lifespan,
        # Interactive docs are disabled in production. The OpenAPI document
        # is a committed artifact under ADR-018 and is published from the
        # repository rather than scraped from a live server.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    _setup_middleware(app, settings)

    # Registered before routers so a failure during route setup is still
    # reported in the documented envelope.
    register_exception_handlers(app)

    app.include_router(probe_router)
    app.include_router(api_router, prefix=settings.API_PREFIX)

    logger.info(
        "application.configured",
        route_count=len(app.routes),
        docs_enabled=not settings.is_production,
    )

    return app


#: Module-level instance for `uvicorn app.main:app`.
app = create_app()
