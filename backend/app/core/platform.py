"""Platform compatibility shims.

One shim today: Windows event loop selection for the async psycopg driver.
"""

from __future__ import annotations

import asyncio
import sys
import warnings


def configure_event_loop_policy() -> None:
    """Select an event loop psycopg's async driver can actually use.

    Python on Windows defaults to `ProactorEventLoop`, which psycopg refuses:

        psycopg.InterfaceError: Psycopg cannot use the 'ProactorEventLoop'
        to run in async mode.

    Every async database call fails with that error — migrations, the API,
    and the readiness probe alike. It is a DEVELOPMENT-ONLY problem: the
    containers run Linux, where the default selector loop is already
    compatible, so this function is a no-op there
    (docs/10_DEPLOYMENT/DOCKER.md §4.1 builds on `python:3.13-slim`).

    Call it BEFORE the first event loop is created — at module import in an
    entrypoint, not inside a coroutine.

    TRADE-OFF: `WindowsSelectorEventLoopPolicy` caps a single loop at 512
    sockets and cannot spawn subprocesses. Neither limit matters for local
    development, and neither applies in production because this branch never
    executes there.

    FORWARD COMPATIBILITY: `set_event_loop_policy` is deprecated from Python
    3.16 in favour of `asyncio.run(..., loop_factory=...)`. The target runtime
    is 3.13 (docs/10_DEPLOYMENT/DOCKER.md §4.1), where the policy API is
    current. Migrating means threading a `loop_factory` through every
    `asyncio.run` call site, so it is deferred until the runtime moves.
    """
    if sys.platform != "win32":
        return

    # The DeprecationWarning is EXPECTED and is suppressed at the point where
    # the deprecated call is made, rather than globally.
    #
    # Python 3.14 deprecates the policy API. The target runtime is 3.13, where
    # it is current, so this branch is correct on the supported version and
    # merely noisy on a newer interpreter a developer happens to have.
    #
    # Suppressing it HERE rather than in pyproject.toml's `filterwarnings`
    # matters: a global ignore would also hide the same deprecation raised from
    # anywhere else, including a dependency that has not migrated. This scopes
    # the exemption to the one call that has already been assessed.
    #
    # Without it, `filterwarnings = ["error"]` turns this into an ImportError
    # during pytest collection, which reads as a broken test suite rather than
    # a version-skew notice.
    # TWO deprecations fire here, not one: accessing the policy CLASS, and
    # calling `set_event_loop_policy`. The pattern covers both — filtering only
    # the first still fails under `-W error`.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=r".*(WindowsSelectorEventLoopPolicy|set_event_loop_policy).*",
            category=DeprecationWarning,
        )
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


__all__ = ["configure_event_loop_policy"]
