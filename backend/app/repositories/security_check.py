"""SecurityCheckRepository — data access for `security_checks`.

WHY IT EXISTS
    The scanner loads its rule catalog once at startup
    (security_checks.md §20), and the seed framework needs to reconcile the
    catalog on every deployment. Both need lookup by `rule_id` — the stable
    human-facing identifier — rather than by primary key.

RESPONSIBILITY
    Row access for `security_checks`. It does NOT execute rules, decide
    severity, or evaluate anything against a website.

CLEAN ARCHITECTURE
    Data layer. security_checks.md §16 draws the line precisely: "Security
    Checks define WHAT should be executed. The Scanner Engine decides WHEN the
    rule executes." This repository serves the what.

BEST PRACTICES
    No delete method. §8 and relationships.md §15 require rules to persist
    forever because historical findings reference them; disabling is a status
    change, and the absence of a delete path is the enforcement.
"""

from __future__ import annotations

from app.models.enums import RuleCategory, RuleStatus
from app.models.security_check import SecurityCheck
from app.repositories.base import BaseRepository


class SecurityCheckRepository(BaseRepository[SecurityCheck]):
    model = SecurityCheck
    #: PAGINATION.md §8.1 — "Catalog reads as a stable index".
    default_sort = "rule_id"
    #: `idx_security_checks_category`, `_severity`, `_status`, `_is_enabled`,
    #: plus the unique indexes on `rule_id` and `slug`.
    sortable_fields = frozenset({"rule_id", "category", "severity", "status", "id"})

    async def get_by_rule_id(self, rule_id: str) -> SecurityCheck | None:
        """Look up by the human-facing identifier (`HDR-001`).

        THE PRIMARY LOOKUP FOR THIS TABLE. Findings store `rule_id` as a
        string snapshot, manifests reference it, and the seed framework keys
        on it — the UUID primary key is essentially internal here.

        `rule_id` is permanent. REGRESSION_TESTING.md §5.4 forbids renaming one
        because historical findings carry it, so a rename would orphan every
        finding the rule ever produced.
        """
        rows = await self.get_all(filters={"rule_id": rule_id}, limit=1)
        return rows[0] if rows else None

    async def get_by_slug(self, slug: str) -> SecurityCheck | None:
        rows = await self.get_all(filters={"slug": slug}, limit=1)
        return rows[0] if rows else None

    async def list_executable(self) -> list[SecurityCheck]:
        """Every rule the scanner should actually run.

        PRODUCTION AND ENABLED, both required. §7: "Only Production rules are
        executed during normal scans." A draft rule that ran in production
        would produce findings from detection logic that was never validated —
        false positives shipped straight to a customer's report.

        Backed by the partial index `idx_security_checks_executable`, whose
        predicate is exactly this pair of conditions, so the index stays small
        no matter how many deprecated rules accumulate.
        """
        return await self.get_all(
            filters={"status": RuleStatus.PRODUCTION, "is_enabled": True},
            sort="rule_id",
            # No limit: §20 loads the catalog once at startup and caches it in
            # memory. The set is bounded by how many rules exist (~50), and a
            # silent limit here would mean a scanner that quietly stops running
            # some rules after the catalog grows.
        )

    async def list_by_category(self, category: RuleCategory) -> list[SecurityCheck]:
        return await self.get_all(filters={"category": category}, sort="rule_id")

    async def upsert_by_rule_id(self, rule_id: str, **values: object) -> tuple[SecurityCheck, bool]:
        """Create or update by `rule_id`. Returns `(row, created)`.

        THE IDEMPOTENCY PRIMITIVE FOR THE SEED FRAMEWORK (Step 4 Part 6).
        Running the seed twice must not create duplicates, and matching on
        `rule_id` rather than the primary key is what makes that possible: the
        seed data file has no UUIDs in it, and generating one per run would
        create a new row every time.

        `created` is returned rather than logged here so the caller can report
        an accurate summary ("3 created, 45 unchanged") — a seed run that
        silently reports success tells an operator nothing about whether the
        catalog actually changed.
        """
        current = await self.get_by_rule_id(rule_id)

        if current is None:
            return await self.create(rule_id=rule_id, **values), True

        # UPDATE IN PLACE rather than delete-and-recreate. The primary key must
        # survive, because `finding_instances.security_check_id` references it
        # and the FK is RESTRICT — recreating the row would either fail on the
        # constraint or, worse, orphan the history if the constraint were ever
        # relaxed.
        for key, value in values.items():
            setattr(current, key, value)
        await self.session.flush()
        return current, False


__all__ = ["SecurityCheckRepository"]
