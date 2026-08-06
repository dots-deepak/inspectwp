"""Rule packs — the detections themselves.

PURPOSE
    Hold every security rule, grouped by category, and load them into the
    registry at startup.

RESPONSIBILITIES
    Packaging and loading. No detection logic lives at this level; each pack
    owns its own.

WHY THIS PACKAGE IS SEPARATE FROM `rule_engine`
    RULE_ENGINE.md §2 requires that a new rule be addable without touching the
    engine, and `rule_engine`'s own test suite asserts that no code there names
    a header or a WordPress path. Those two statements are only meaningful if
    the rules live somewhere else — which is here.

    The dependency runs one way and must stay that way: a pack imports
    `rule_engine`; `rule_engine` imports nothing from here. If that ever
    inverts, the engine has acquired a reason to change when a rule does.

ARCHITECTURE DECISIONS
    LOADING IS EXPLICIT AND HAPPENS ONCE, AT STARTUP.
    `load_all()` imports every pack and then freezes the registry. After that
    the rule set is a property of the deployed version, which is what makes
    `rule_set_version` on a scan session mean anything — a scan can be
    explained by the release that produced it.

    A PACK THAT FAILS TO IMPORT STOPS THE PROCESS.
    Deliberately. The alternative is a worker that starts, accepts scans, and
    silently runs fewer checks than the catalog advertises. A customer would see
    successful scans with fewer findings, which reads as good news. Refusing to
    start is loud, and loud is correct here.

FUTURE INTEGRATION
    Each later pack adds one line to `_PACKS`. Nothing else in the codebase
    changes — not the engine, not the orchestrator, not the API.
"""

from __future__ import annotations

import importlib
from types import ModuleType

import structlog

from app.scanners.rule_engine.registry import registry

logger = structlog.get_logger(__name__)

#: Every rule pack, in the order they are imported.
#:
#: IMPORT ORDER DOES NOT AFFECT EXECUTION ORDER. `RuleRegistry` sorts by §12's
#: category table, so this list is about which modules load, not about when
#: their rules run. Stated explicitly because the opposite assumption is the
#: natural one to make.
_PACKS: tuple[str, ...] = (
    "app.scanners.rules.headers",
    "app.scanners.rules.disclosure",
    "app.scanners.rules.server",
    "app.scanners.rules.dns",
    "app.scanners.rules.cookies",
    "app.scanners.rules.wordpress",
    "app.scanners.rules.ssl",
)


def load_all(*, freeze: bool = True) -> int:
    """Import every rule pack and return how many rules will run.

    ALWAYS THE PROCESS REGISTRY, with no injection point. `@register_rule` binds
    to it at class definition, so a `rule_registry` argument here could only
    ever freeze a different registry than the one the imports populated — an
    argument that looks like it redirects registration and does not.

    Tests that need isolation construct a `RuleRegistry` and register fixtures
    into it directly; `tests/test_rule_engine.py` does exactly that.

    IDEMPOTENT. Python caches modules, so a second call re-imports nothing and
    registers nothing — which matters because a duplicate registration is fatal
    (§8), and the FastAPI lifespan and a Celery worker's startup both want to
    call this without knowing whether the other already did.

    `freeze=False` is for tests that need to add a fixture rule afterwards.
    """
    for pack in _PACKS:
        module: ModuleType = importlib.import_module(pack)
        logger.debug("rule_pack_imported", pack=module.__name__)

    if freeze and not registry.is_frozen:
        registry.freeze()

    summary = registry.summary()
    logger.info("rule_packs_loaded", packs=len(_PACKS), **summary)
    return summary["runnable"]


__all__ = ["load_all"]
