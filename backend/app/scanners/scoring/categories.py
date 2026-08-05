"""Category assessment — which categories a scan actually looked at.

PURPOSE
    Decide, per category, whether the scan assessed it at all, and gather the
    findings that belong to it.

RESPONSIBILITIES
    Grouping and applicability. It computes no score.

ARCHITECTURE DECISIONS

    AN UNASSESSED CATEGORY IS EXCLUDED, NOT SCORED 100. This is the most
    consequential decision in the scoring package, and it is not optional.

    Four of the nine categories have no rules yet — SSL/TLS, Cookies, WordPress and
    Security Best Practices. SSL/TLS carries a documented weight of 0.25. If an
    unassessed category scored 100 for having no findings, a site InspectWP has
    never checked for a single TLS weakness would receive a quarter of its overall
    score for transport security, and the four unbuilt packs together would hand
    every site 65% of a perfect score for nothing.

    `00_PROJECT_VISION.md` §4 forbids exaggeration, and `HALLUCINATION_PREVENTION.md`
    §4.5 forbids asserting that a site is secure. Scoring an unchecked category full
    marks is that assertion, expressed as arithmetic.

    So a category counts only when at least one of its rules EXECUTED, and
    `calculator.py` renormalises the weights over those that did. A site scored
    today is scored on headers, disclosure, files, server and DNS — and when the SSL
    pack ships, the same site's score changes because more of it is being examined.
    That is the correct behaviour, and the reason `score_algorithm_version` and
    `rule_set_version` are both recorded on a scan.

    "EXECUTED" MEANS PASSED OR FAILED, following `RuleResult.counts_as_executed`.
    A skipped rule evaluated nothing: an HSTS rule on an `http://` site, a DNS rule
    whose lookup returned `SERVFAIL`. Counting a skip as an assessment would score a
    category on evidence nobody collected — the same mistake the Findings Engine
    refuses when it declines to resolve findings for skipped rules.

    A CATEGORY WITH RULES THAT ALL SKIPPED IS ABSENT FROM THE BREAKDOWN, and the
    payload says so with `assessed: false` rather than omitting it silently. A
    customer whose DNS could not be resolved should see that DNS was not assessed,
    not a DNS section that quietly vanished.

    CATEGORY MEMBERSHIP COMES FROM THE FINDING'S OWN CATEGORY, resolved through
    `security_checks`. Not from the rule id prefix: `FIL-` and `INF-` rules live in
    one package but two categories, and a prefix heuristic would put every
    disclosure finding in the wrong bucket.

PERFORMANCE
    One pass over the findings and one over the results. Both lists are already in
    memory — the engine is handed them by the scan pipeline — so this is
    arithmetic, not I/O.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.models.enums import RuleCategory, Severity


@dataclass(slots=True)
class CategoryAssessment:
    """One category's inputs to the score.

    `assessed` and `findings` are independent: a category can be assessed with no
    findings (every rule passed — a genuine 100) or unassessed with none (nothing
    ran). Collapsing the two is the error this whole module exists to prevent.
    """

    category: RuleCategory
    #: Whether any rule in this category PASSED or FAILED in this scan.
    assessed: bool = False
    #: Rules in this category that evaluated the target.
    rules_executed: int = 0
    #: Rules that were registered for this category but did not evaluate.
    rules_skipped: int = 0
    #: The scored findings, already filtered by the config's status rules.
    findings: list[object] = field(default_factory=list)

    @property
    def finding_count(self) -> int:
        return len(self.findings)

    def worst_severity(self) -> Severity | None:
        """The most severe finding in this category, or None.

        `websites.md` §11.3's `category_breakdown` reports `worst_severity`, and it
        is derived here so the overview and the score cannot disagree about it.
        Ordered by the enum's declaration order, which is risk order.
        """
        order = list(Severity)
        worst: Severity | None = None
        for finding in self.findings:
            severity = _severity_of(finding)
            if severity is None:
                continue
            if worst is None or order.index(severity) < order.index(worst):
                worst = severity
        return worst

    def severity_counts(self) -> dict[str, int]:
        counts = {member.value: 0 for member in Severity}
        for finding in self.findings:
            severity = _severity_of(finding)
            if severity is not None:
                counts[severity.value] += 1
        return counts


def _severity_of(finding: object) -> Severity | None:
    """A finding's severity, whether it is an ORM row or a plain object.

    DUCK-TYPED DELIBERATELY. The scoring package is handed `FindingInstance` rows in
    production and simple stubs in tests, and neither the arithmetic nor the
    grouping depends on which. Importing the model here would make every scoring
    test need a database.
    """
    raw = getattr(finding, "severity", None)
    if isinstance(raw, Severity):
        return raw
    if isinstance(raw, str):
        try:
            return Severity(raw)
        except ValueError:  # pragma: no cover - a severity outside the enum
            return None
    return None


def assess(
    findings: Iterable[object],
    *,
    category_of_finding: dict[object, RuleCategory] | None = None,
    executed_by_category: dict[RuleCategory, int] | None = None,
    skipped_by_category: dict[RuleCategory, int] | None = None,
) -> dict[RuleCategory, CategoryAssessment]:
    """Group findings by category and record which categories were assessed.

    `category_of_finding` maps a finding to its category — supplied by the caller
    because resolving it needs `security_checks`, which is a query the scoring
    package must not make. A finding with no mapping is DROPPED and the caller is
    responsible for noticing: `ScoreEngine` logs it, because a finding that cannot
    be attributed to a category cannot be scored and silently absorbing it would
    understate the customer's risk.

    Every category in `executed_by_category` appears in the result, findings or not.
    A category with findings but no execution record is still marked assessed — it
    produced a finding, so a rule in it plainly ran.
    """
    executed = executed_by_category or {}
    skipped = skipped_by_category or {}
    mapping = category_of_finding or {}

    grouped: dict[RuleCategory, list[object]] = defaultdict(list)
    for finding in findings:
        category = mapping.get(finding) or _category_of(finding)
        if category is None:
            continue
        grouped[category].append(finding)

    categories = set(grouped) | set(executed) | set(skipped)
    result: dict[RuleCategory, CategoryAssessment] = {}
    for category in sorted(categories, key=lambda item: item.value):
        ran = executed.get(category, 0)
        result[category] = CategoryAssessment(
            category=category,
            # A finding is proof a rule ran, even if no execution record reached
            # here — which is the case when a score is recomputed from stored rows.
            assessed=ran > 0 or bool(grouped.get(category)),
            rules_executed=ran,
            rules_skipped=skipped.get(category, 0),
            findings=grouped.get(category, []),
        )
    return result


def _category_of(finding: object) -> RuleCategory | None:
    """A category read off the finding itself, when it carries one.

    Supports the stubs used in tests and any future row that denormalises it. The
    caller's explicit mapping always wins, so this can never silently override a
    resolved category.
    """
    raw = getattr(finding, "category", None)
    if isinstance(raw, RuleCategory):
        return raw
    if isinstance(raw, str):
        try:
            return RuleCategory(raw)
        except ValueError:  # pragma: no cover
            return None
    return None


__all__ = ["CategoryAssessment", "assess"]
