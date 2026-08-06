"""`RuleRegistry` — what rules exist, and in what order they run.

PURPOSE
    Hold every known rule, reject the invalid ones at startup, and answer
    "which rules should this scan run, in what order?"

RESPONSIBILITIES
    RULE_ENGINE.md §8: read manifests, validate manifests, register rules, skip
    disabled rules, detect duplicate IDs, detect duplicate slugs. Nothing here
    executes anything — `RuleExecutor` does that.

ARCHITECTURE DECISIONS
    A DUPLICATE IS A FATAL ERROR, NOT A WARNING.
    §8 requires detecting duplicate IDs and slugs; it does not say what to do
    about one. This registry refuses the registration outright.

    The alternative — last registration wins, or first wins — silently replaces
    one security check with another. Nothing observable changes: the scan still
    runs, still produces findings, still reports a count. The only difference is
    that a check the customer's plan says they get has quietly stopped running.
    That is precisely the failure a security product cannot have, so a duplicate
    stops the process at import instead.

    ORDER IS DERIVED FROM CATEGORY, NOT FROM REGISTRATION.
    §12 fixes the recommended order — DNS, SSL, HTTP, Redirects, Headers,
    Cookies, WordPress detection, WordPress checks, configuration, information
    disclosure — because it "minimizes unnecessary requests". If order came
    from import order, then adding a file could reorder a scan; here, the
    category decides, and `priority` breaks ties within a category.

    Rules are independent (§2: "Rules must never depend on other rules"), so
    order is an efficiency concern rather than a correctness one — which is
    exactly why it belongs in one table rather than in the rules.

    REGISTRATION IS EXPLICIT, NOT FILESYSTEM SCANNING.
    §6 lays rules out one directory each. This registry registers via the
    `@register_rule` decorator applied at class definition, with the rule pack's
    `__init__.py` importing its rules.

    Import-based discovery is deterministic and it fails loudly: a rule pack
    that does not import a rule simply does not have it, visibly, at startup.
    Filesystem walking fails quietly instead — a typo in a directory name
    produces a scanner that runs one fewer check and says nothing. `discover()`
    keeps the packaging shape §6 describes while leaving the failure mode loud.

SECURITY CONSIDERATIONS
    The registry is READ-ONLY AFTER STARTUP. `freeze()` closes it once the
    application has imported its rule packs, so nothing can register a rule
    into a running process — a scan's rule set is then a property of the
    deployed version, which is what makes `rule_set_version` on a scan session
    mean anything.

FUTURE INTEGRATION
    Step 13's HDR pack registers its rules through `@register_rule`. Plan-tier
    gating, when it arrives, filters the result of `rules_for_scan()`; it does
    not change what is registered, because a rule a plan excludes must still be
    a rule the system knows about — the catalog endpoint has to list it, and a
    finding from before a downgrade still references it.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Iterable, Sequence
from types import ModuleType

import structlog

from app.models.enums import RuleCategory, RuleStatus
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.exceptions import (
    RuleRegistrationError,
)

logger = structlog.get_logger(__name__)


#: §12's recommended execution order, expressed as category weights.
#:
#: Lower runs earlier. The §12 list names phases rather than categories — "HTTP"
#: and "Redirects" are both observations the HTTP client makes before any rule
#: runs, and neither is a `RuleCategory` — so the mapping covers the ten phases
#: with the nine categories that exist:
#:
#:      §12 phase                 RuleCategory
#:      1. DNS                    DNS
#:      2. SSL                    SSL_TLS
#:      3. HTTP  ─┐
#:      4. Redirects ─┴─ performed by the HTTP client, not by rules
#:      5. Headers                HTTP_SECURITY_HEADERS
#:      6. Cookies                COOKIES
#:      7. WordPress Detection ─┐
#:      8. WordPress Checks     ─┴─ WORDPRESS
#:      9. Configuration Checks   SERVER_CONFIGURATION, FILES_AND_DIRECTORIES
#:     10. Information Disclosure INFORMATION_DISCLOSURE
#:
#: SECURITY_BEST_PRACTICES has no §12 position and runs last, because it is a
#: cross-cutting category whose rules read what the others have established.
_CATEGORY_ORDER: dict[RuleCategory, int] = {
    RuleCategory.DNS: 10,
    RuleCategory.SSL_TLS: 20,
    RuleCategory.HTTP_SECURITY_HEADERS: 30,
    RuleCategory.COOKIES: 40,
    RuleCategory.WORDPRESS: 50,
    RuleCategory.SERVER_CONFIGURATION: 60,
    RuleCategory.FILES_AND_DIRECTORIES: 70,
    RuleCategory.INFORMATION_DISCLOSURE: 80,
    RuleCategory.SECURITY_BEST_PRACTICES: 90,
}

#: Statuses that run in an ordinary scan.
#:
#: `RuleStatus`'s own docstring: "Only PRODUCTION rules execute during normal
#: scans." A DRAFT rule is one whose false-positive rate is unknown, and a
#: DEPRECATED rule is kept only because historical findings reference it
#: (relationships.md §15) — neither belongs in a customer's results.
_RUNNABLE_STATUSES = frozenset({RuleStatus.PRODUCTION})


class RuleRegistry:
    """Every rule the process knows about.

    One instance per process (`registry`, below). Instances exist so tests can
    build an isolated registry rather than mutating the global one — a test
    that registered a fixture rule globally would leak it into every later test
    and, in the worst case, into a scan.
    """

    __slots__ = ("_by_id", "_by_slug", "_frozen")

    def __init__(self) -> None:
        self._by_id: dict[str, BaseRule] = {}
        self._by_slug: dict[str, BaseRule] = {}
        self._frozen = False

    # ── Registration ──────────────────────────────────────────────────

    def register(self, rule_class: type[BaseRule]) -> type[BaseRule]:
        """Validate and register one rule class.

        Registers an INSTANCE, created once. Rules are stateless (§1), so one
        instance serves every scan; creating one per scan would allocate
        thousands of identical objects for no benefit.

        Raises `RuleValidationError` for malformed metadata and
        `RuleRegistrationError` for a duplicate id or slug — both at import,
        both fatal. See the module docstring.
        """
        if self._frozen:
            raise RuleRegistrationError(
                f"Cannot register {rule_class.__name__}: the registry is frozen. "
                "Rules must be registered at import, before the application starts."
            )

        # §8 "Validate manifests" — here, validating the class that carries the
        # manifest. Done BEFORE the duplicate checks so a rule missing its id
        # reports that, rather than colliding with every other rule whose id is
        # also the empty string.
        rule_class.validate()

        existing_by_id = self._by_id.get(rule_class.rule_id)
        if existing_by_id is not None:
            raise RuleRegistrationError(
                f"Duplicate rule id {rule_class.rule_id!r}: "
                f"{type(existing_by_id).__name__} is already registered, "
                f"{rule_class.__name__} would shadow it."
            )

        existing_by_slug = self._by_slug.get(rule_class.slug)
        if existing_by_slug is not None:
            raise RuleRegistrationError(
                f"Duplicate rule slug {rule_class.slug!r}: "
                f"{type(existing_by_slug).__name__} is already registered, "
                f"{rule_class.__name__} would shadow it."
            )

        instance = rule_class()
        self._by_id[rule_class.rule_id] = instance
        self._by_slug[rule_class.slug] = instance

        logger.debug(
            "rule_registered",
            rule_id=rule_class.rule_id,
            slug=rule_class.slug,
            category=rule_class.category.value if rule_class.category else None,
            version=rule_class.version,
            enabled=rule_class.enabled,
        )
        return rule_class

    def discover(self, package: ModuleType) -> int:
        """Import every submodule of a rule pack, so its rules register.

        §6 gives each rule its own module; importing the module runs its
        `@register_rule` decorator. This walks a package so a pack's
        `__init__.py` does not have to list every rule by hand.

        An import error PROPAGATES. A rule pack that cannot be imported is a
        scanner missing checks, and continuing past it would produce scans that
        silently cover less than the catalog claims.

        Returns the number of rules registered by this call.
        """
        before = len(self._by_id)
        prefix = f"{package.__name__}."
        for module in pkgutil.iter_modules(package.__path__, prefix):
            if module.name.rsplit(".", 1)[-1].startswith("_"):
                continue
            importlib.import_module(module.name)
        registered = len(self._by_id) - before
        logger.info("rule_pack_discovered", package=package.__name__, rules=registered)
        return registered

    def freeze(self) -> None:
        """Close the registry. See SECURITY CONSIDERATIONS above."""
        self._frozen = True

    @property
    def is_frozen(self) -> bool:
        return self._frozen

    # ── Lookup ────────────────────────────────────────────────────────

    def get(self, rule_id: str) -> BaseRule | None:
        return self._by_id.get(rule_id)

    def get_by_slug(self, slug: str) -> BaseRule | None:
        return self._by_slug.get(slug)

    def all_rules(self) -> list[BaseRule]:
        """Every registered rule, INCLUDING DISABLED AND NON-PRODUCTION ONES.

        For administration and for the rule catalog endpoint: an operator
        asking what rules exist needs to see the disabled ones, which is the
        whole point of asking.
        """
        return sorted(self._by_id.values(), key=self._sort_key)

    def by_category(self, category: RuleCategory) -> list[BaseRule]:
        return [rule for rule in self.all_rules() if rule.category is category]

    def categories(self) -> list[RuleCategory]:
        """Categories that actually have rules, in execution order."""
        present = {rule.category for rule in self._by_id.values() if rule.category}
        return sorted(present, key=lambda c: _CATEGORY_ORDER.get(c, 999))

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, rule_id: object) -> bool:
        return rule_id in self._by_id

    # ── Selection ─────────────────────────────────────────────────────

    def rules_for_scan(
        self,
        *,
        categories: Iterable[RuleCategory] | None = None,
        rule_ids: Sequence[str] | None = None,
        enabled_rule_ids: frozenset[str] | None = None,
    ) -> list[BaseRule]:
        """The rules a scan should run, in §12 order.

        `rule_ids` implements §18's VERIFICATION SCAN: "Runs only the rules
        associated with selected findings." An unknown id is skipped with a
        warning rather than raising, because a verification scan is triggered
        by a finding that may reference a rule since deprecated — and failing
        the whole rescan because one rule retired would leave the user unable
        to confirm they had fixed the other four.

        With no arguments this is §18's FULL SCAN: every enabled production
        rule.
        """
        if rule_ids is not None:
            selected: list[BaseRule] = []
            for rule_id in rule_ids:
                rule = self._by_id.get(rule_id)
                if rule is None:
                    logger.warning("rule_not_found_for_verification", rule_id=rule_id)
                    continue
                selected.append(rule)
            candidates: Iterable[BaseRule] = selected
        elif categories is not None:
            wanted = set(categories)
            candidates = (r for r in self._by_id.values() if r.category in wanted)
        else:
            candidates = self._by_id.values()

        runnable = [rule for rule in candidates if self._is_runnable(rule)]

        # THE CATALOG GETS A VETO, AND ONLY A VETO. It can stop a rule the code
        # says is runnable; it can never make one runnable that the code says is
        # not. A rule marked `production` in the database with no detector on disk
        # would otherwise be "enabled" and impossible to execute.
        #
        # NOT APPLIED TO A VERIFICATION SCAN. `rule_ids` names the rules attached to
        # findings the user is re-checking, and a rule disabled since detection must
        # still be re-runnable — otherwise a user who fixed the issue can never
        # close it, and the finding stays open forever with no way to resolve it.
        if enabled_rule_ids is not None and rule_ids is None:
            excluded = [r.rule_id for r in runnable if r.rule_id not in enabled_rule_ids]
            if excluded:
                logger.info("rules_disabled_by_catalog", rule_ids=sorted(excluded))
            runnable = [r for r in runnable if r.rule_id in enabled_rule_ids]

        return sorted(runnable, key=self._sort_key)

    @staticmethod
    def _is_runnable(rule: BaseRule) -> bool:
        """§8: 'Skip disabled rules.'"""
        return rule.enabled and rule.status in _RUNNABLE_STATUSES

    @staticmethod
    def _sort_key(rule: BaseRule) -> tuple[int, int, str]:
        """§12 category order, then `priority`, then rule id.

        Rule id last so the order is TOTAL. Two rules with the same category
        and priority would otherwise sort by dictionary order, which is
        insertion order, which is import order — and a scan whose rule order
        depends on import order is a scan that can reorder when an unrelated
        file is added.
        """
        category_weight = _CATEGORY_ORDER.get(rule.category, 999) if rule.category else 999
        return (category_weight, rule.priority, rule.rule_id)

    # ── Reporting ─────────────────────────────────────────────────────

    def manifest(self) -> list[dict[str, object]]:
        """Every rule's §7 manifest. The catalog, generated from the code."""
        return [type(rule).to_manifest() for rule in self.all_rules()]

    def summary(self) -> dict[str, int]:
        """Counts for startup logging and health reporting."""
        runnable = [r for r in self._by_id.values() if self._is_runnable(r)]
        return {
            "total": len(self._by_id),
            "runnable": len(runnable),
            "disabled": len(self._by_id) - len(runnable),
            "categories": len(self.categories()),
        }

    def clear(self) -> None:
        """Empty the registry. FOR TESTS ONLY."""
        self._by_id.clear()
        self._by_slug.clear()
        self._frozen = False


#: The process-wide registry.
registry = RuleRegistry()


def register_rule(rule_class: type[BaseRule]) -> type[BaseRule]:
    """Class decorator registering a rule with the process registry.

    Applied at class definition, so importing a rule pack registers its rules
    and a malformed rule fails the import.
    """
    return registry.register(rule_class)


__all__ = ["RuleRegistry", "register_rule", "registry"]
