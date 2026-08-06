"""The rule catalog and the rule code must agree.

WHY THIS FILE EXISTS. They drifted, silently, and nothing noticed for six steps.

`security_checks` had 48 rows marked `draft` while 22 of them had working detectors
that ran on every scan and produced real findings. The catalog reported "34 enabled";
56 executed. Two different wrong answers were on offer and neither was checked
against the other, because nothing in the system compared them.

The drift was invisible because each half was internally consistent. The registry
knew what it loaded. The catalog knew what it stored. Only a query joining the two
could tell they disagreed, and until this file nothing ran one.

THREE INVARIANTS, each failing differently:

  * A `production` row with NO detector advertises a check that cannot run. A
    customer reads it in the catalog and infers coverage they do not have.
  * A detector that is NOT `production` runs without being advertised — and, since
    the catalog now vetoes execution, would be silently switched off by the fix
    for the first problem.
  * A detector missing from the catalog entirely produces findings whose rule the
    Knowledge Base cannot explain.
"""

from __future__ import annotations

import pytest

from app.models.enums import RuleStatus
from app.repositories.security_check import SecurityCheckRepository
from app.scanners.rule_engine.registry import registry
from app.scanners.rules import load_all

pytestmark = pytest.mark.requires_db


@pytest.fixture(scope="module", autouse=True)
def _rules_loaded() -> None:
    load_all()


async def _catalog(session) -> dict[str, tuple[RuleStatus, bool]]:
    rows = await SecurityCheckRepository(session).get_all()
    return {row.rule_id: (row.status, row.is_enabled) for row in rows}


class TestCatalogMatchesCode:
    @pytest.mark.anyio
    async def test_every_detector_is_catalogued(self, session) -> None:
        """A rule with no catalogue row produces findings whose rule the Knowledge
        Base cannot explain — the finding renders with a rule id and no guidance."""
        catalog = await _catalog(session)
        missing = sorted(r.rule_id for r in registry.all_rules() if r.rule_id not in catalog)

        assert missing == [], (
            f"{len(missing)} detectors have no catalogue row: {missing}. "
            "Add them to the security_checks seed."
        )

    @pytest.mark.anyio
    async def test_every_production_row_has_a_detector(self, session) -> None:
        """THE ONE THAT MISLEADS A CUSTOMER.

        A `production` row with nothing to execute is a check the catalog advertises
        and the scanner cannot perform. Nobody finds out: the scan succeeds, the
        rule simply never fires, and its absence from the findings reads as a pass.
        """
        catalog = await _catalog(session)
        have = {r.rule_id for r in registry.all_rules()}

        advertised = sorted(
            rule_id
            for rule_id, (status, enabled) in catalog.items()
            if status == RuleStatus.PRODUCTION and enabled and rule_id not in have
        )

        assert advertised == [], (
            f"{len(advertised)} rules are advertised as production with no detector on "
            f"disk: {advertised}. Either build them or set their status back to draft."
        )

    @pytest.mark.anyio
    async def test_every_detector_is_production_in_the_catalog(self, session) -> None:
        """THE ONE THAT SILENTLY DISABLES A CHECK.

        Since the catalog now vetoes execution, a detector left at `draft` does not
        run — so a rule pack shipped without its catalogue rows is a scanner that
        loads 56 rules and executes 34, reporting success either way.

        This is the invariant that was broken: 22 detectors sat at `draft` while
        running, and the fix that made the catalog authoritative would have turned
        them off had this test not been written alongside it.
        """
        catalog = await _catalog(session)
        not_production = sorted(
            rule.rule_id
            for rule in registry.all_rules()
            if catalog.get(rule.rule_id, (None, False))[0] != RuleStatus.PRODUCTION
            or not catalog.get(rule.rule_id, (None, False))[1]
        )

        assert not_production == [], (
            f"{len(not_production)} detectors exist but are not enabled production rules "
            f"in the catalog, so they will not run: {not_production}"
        )

    @pytest.mark.anyio
    async def test_the_executable_set_is_exactly_the_loaded_set(self, session) -> None:
        """The end-to-end statement of the three above: what the scan will run is
        what the code provides."""
        executable = {
            check.rule_id for check in await SecurityCheckRepository(session).list_executable()
        }
        loaded = {rule.rule_id for rule in registry.all_rules()}

        assert executable == loaded, {
            "catalog_only": sorted(executable - loaded),
            "code_only": sorted(loaded - executable),
        }


class TestCatalogVeto:
    """That the veto is a veto, not a source of truth."""

    def test_the_catalog_can_disable_a_rule(self) -> None:
        """§10.1 — "Disabling a rule takes effect on subsequent scans." Before this,
        `PATCH /admin/security-checks/{id}` wrote to a column nothing read."""
        allowed = frozenset({"HDR-001"})
        selected = registry.rules_for_scan(enabled_rule_ids=allowed)

        assert [r.rule_id for r in selected] == ["HDR-001"]

    def test_the_catalog_cannot_enable_a_rule_that_does_not_exist(self) -> None:
        """A `production` row with no detector must not conjure one.

        THE ID IS FABRICATED ON PURPOSE. This test first used `WP-001` as its
        example of a catalogued rule with no detector, and the WordPress pack made
        that false — the test failed for a reason that had nothing to do with what
        it was checking. An id that will never be implemented cannot rot the same
        way.
        """
        selected = registry.rules_for_scan(
            enabled_rule_ids=frozenset({"NOPE-999", "HDR-001"})
        )
        assert [r.rule_id for r in selected] == ["HDR-001"]

    def test_no_filter_and_an_empty_filter_are_different(self) -> None:
        """`None` is "no catalogue was consulted"; an empty set is "the catalogue
        allowed nothing". Collapsing them means a failed lookup runs everything —
        which is the failure direction that ignores an administrator's decision.
        """
        assert len(registry.rules_for_scan(enabled_rule_ids=None)) > 0
        assert registry.rules_for_scan(enabled_rule_ids=frozenset()) == []

    def test_a_verification_scan_ignores_the_veto(self) -> None:
        """A rule disabled since detection must still be re-runnable.

        Otherwise a user who fixed the issue can never confirm it: the verification
        scan skips the rule, the finding is never resolved, and it stays open
        forever with no action available that would close it.
        """
        selected = registry.rules_for_scan(rule_ids=["HDR-001"], enabled_rule_ids=frozenset())
        assert [r.rule_id for r in selected] == ["HDR-001"]
