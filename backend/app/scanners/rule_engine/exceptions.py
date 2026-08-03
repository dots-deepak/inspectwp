"""Rule engine exceptions.

PURPOSE
    Name the ways a rule can be wrong, distinctly from the ways a target can
    be wrong.

RESPONSIBILITIES
    Classification. Nothing here reaches an API client — a rule failure is an
    internal event recorded on the scan, not a response to a user.

ARCHITECTURE DECISIONS
    THESE ARE NOT `AppError` SUBCLASSES, deliberately. Every other exception
    hierarchy in this codebase maps onto an HTTP response; these do not. A
    rule that raises has not failed a request — it has failed to contribute to
    a scan that continues without it (RULE_ENGINE.md §17), and giving it a
    status code would invite someone to return it.

FUTURE INTEGRATION
    The executor catches these, records them on the `RuleResult`, and moves
    on. Step 18's Findings Engine ignores failed rules entirely: a rule that
    errored produced no finding, and inventing one would be worse than the gap.
"""

from __future__ import annotations


class RuleEngineError(Exception):
    """Base for every rule engine failure."""


class RuleRegistrationError(RuleEngineError):
    """A rule could not be registered.

    RAISED AT STARTUP, NOT DURING A SCAN. §8 requires the registry to "Detect
    duplicate IDs" and "Detect duplicate slugs", and a duplicate must fail
    loudly at import rather than silently shadowing one rule with another —
    a shadowed rule is a security check that stops running with no signal.
    """


class RuleValidationError(RuleEngineError):
    """A rule's own metadata or preconditions are invalid.

    Distinct from an execution failure: this means the rule is malformed —
    a missing severity, a rule id that does not match the catalog — rather
    than that the target produced something unexpected.
    """


class RuleExecutionError(RuleEngineError):
    """A rule raised while executing.

    §9: "A rule should never throw an unhandled exception." When one does,
    §17 requires the engine to "Log the error, Continue scanning, Mark the rule
    as failed, Do not terminate the scan."

    Wrapping preserves which rule failed and why, which is what makes a
    recurring rule defect visible rather than appearing as an occasional gap in
    findings.
    """

    def __init__(self, rule_id: str, original: BaseException) -> None:
        self.rule_id = rule_id
        self.original = original
        super().__init__(f"Rule {rule_id} raised {type(original).__name__}")


class RuleTimeoutError(RuleEngineError):
    """A rule exceeded its execution budget.

    SEPARATE FROM A FAILURE because the causes differ: a timeout usually means
    a slow target, while an exception usually means a defect in the rule. A
    scan showing many timeouts and no errors is a different problem from the
    reverse.
    """

    def __init__(self, rule_id: str, timeout_seconds: float) -> None:
        self.rule_id = rule_id
        self.timeout_seconds = timeout_seconds
        super().__init__(f"Rule {rule_id} exceeded {timeout_seconds}s")


__all__ = [
    "RuleEngineError",
    "RuleExecutionError",
    "RuleRegistrationError",
    "RuleTimeoutError",
    "RuleValidationError",
]
