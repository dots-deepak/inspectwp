"""Rule Engine framework.

PURPOSE
    Execute security rules. It contains NO rules — Steps 13 onward supply
    those, and this package never grows a detection.

WHY THE SEPARATION IS ABSOLUTE
    RULE_ENGINE.md §24 makes extensibility a design goal, and §2's goals put
    it plainly: a new rule must be addable without touching the engine. The
    moment a detection lives here, that stops being true — the engine acquires
    a reason to change whenever a rule does.

    The test for it is simple and worth applying to every future edit: NO CODE
    in this package should name HSTS, a header, or a WordPress path. Prose may
    cite them as examples — these docstrings do — but a string literal in a
    function body is a detection that has leaked in.

    `tests/test_rule_engine.py::test_the_engine_names_no_security_check`
    enforces exactly that, against the source with docstrings and comments
    stripped.

HOW A RULE PLUGS IN
    Subclass `BaseRule`, declare the required metadata, implement `detect`, and
    apply `@register_rule`. The engine discovers it, runs it in isolation,
    times it out if it hangs, and hands its result to the Findings Engine.

    Nothing about that changes when the hundredth rule arrives.

    ```python
    @register_rule
    class ExampleRule(BaseRule):
        rule_id = "XXX-001"
        slug = "example_rule"
        rule_name = "Example"
        category = RuleCategory.SECURITY_BEST_PRACTICES
        severity = Severity.LOW
        version = "1.0.0"

        async def detect(self, context: RuleContext) -> RuleResult | None:
            if everything_is_fine:
                return None            # §9: None means no finding
            return self.fail(
                Evidence(subject="...", observed="...", expected="..."),
                detail_code="...",
            )
    ```

WHAT LIVES WHERE
    `base_rule`  the contract a rule implements, and its preconditions
    `context`    the read-only view a rule reads (§10)
    `result`     the verdict a rule returns, and its evidence (§14, §15)
    `registry`   which rules exist, and in what order they run (§8, §12)
    `executor`   running them without letting one failure stop the scan (§17)
    `engine`     the facade, and the two scan types of §18
    `exceptions` the ways a rule can be wrong
"""

from app.scanners.rule_engine.base_rule import (
    DEFAULT_RULE_PRIORITY,
    DEFAULT_RULE_TIMEOUT_SECONDS,
    BaseRule,
)
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.engine import RuleEngine, engine
from app.scanners.rule_engine.exceptions import (
    RuleEngineError,
    RuleExecutionError,
    RuleRegistrationError,
    RuleTimeoutError,
    RuleValidationError,
)
from app.scanners.rule_engine.executor import ExecutionReport, RuleExecutor
from app.scanners.rule_engine.registry import RuleRegistry, register_rule, registry
from app.scanners.rule_engine.result import Evidence, RuleOutcome, RuleResult

__all__ = [
    "DEFAULT_RULE_PRIORITY",
    "DEFAULT_RULE_TIMEOUT_SECONDS",
    "BaseRule",
    "Evidence",
    "ExecutionReport",
    "RuleContext",
    "RuleEngine",
    "RuleEngineError",
    "RuleExecutionError",
    "RuleExecutor",
    "RuleOutcome",
    "RuleRegistrationError",
    "RuleRegistry",
    "RuleResult",
    "RuleTimeoutError",
    "RuleValidationError",
    "engine",
    "register_rule",
    "registry",
]
