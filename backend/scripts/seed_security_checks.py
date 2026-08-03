"""Seed the security check catalog — Step 4 Part 6.

WHY IT EXISTS
    The scanner cannot run without a rule catalog, and the catalog must be
    identical in every environment — a rule present in staging but absent in
    production means a scan that reports fewer findings there, with nothing to
    indicate why. Seeding from a version-controlled file makes the catalog a
    deployment artifact rather than something an operator maintains by hand.

RESPONSIBILITY
    Reconcile `scripts/seed_data/security_checks.py` into the
    `security_checks` table. It writes nothing else.

CLEAN ARCHITECTURE
    An operational script. It goes through `SecurityCheckRepository` rather
    than issuing SQL, so it obeys the same constraints and error translation as
    the application — a seed that bypassed the repository could write rows the
    application considers invalid.

BEST PRACTICES
    IDEMPOTENT, which Part 6 requires explicitly: "Running it twice must not
    create duplicates." Matching is by `rule_id`, the stable identifier, so
    re-running updates rather than inserts.

    IT NEVER DELETES. A rule removed from the seed file is left in the
    database, because `finding_instances.security_check_id` references it with
    ON DELETE RESTRICT and historical findings must keep resolving their rule
    (security_checks.md §8). Removing a rule is a status change to DEPRECATED,
    which is a deliberate act, not a side effect of editing a list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.security_check import SecurityCheckRepository
from scripts.seed_data.security_checks import SECURITY_CHECKS

logger = get_logger(__name__)


@dataclass(slots=True)
class SeedResult:
    """Outcome of a seed run.

    Counted and returned rather than only logged, so `seed.py` can print a
    summary and tests can assert on it. A seed that reports "done" tells an
    operator nothing about whether anything actually changed.
    """

    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.created + self.updated + self.unchanged

    def summary(self) -> str:
        return f"{self.created} created, {self.updated} updated, {self.unchanged} unchanged"


#: Fields compared to decide whether a row actually changed.
#:
#: EXCLUDES `status` and `is_enabled` DELIBERATELY. Those are OPERATIONAL
#: state: an administrator may disable a noisy rule in production, and a seed
#: run on the next deploy must not silently re-enable it. The seed owns rule
#: METADATA; the operator owns whether a rule runs.
_COMPARED_FIELDS = (
    "name",
    "slug",
    "version",
    "description",
    "category",
    "severity",
    "default_confidence",
    "owasp_categories",
    "cwe_ids",
    "cvss_base_score",
    "scanner_module",
)


def _equivalent(current: Any, desired: Any) -> bool:
    """Whether a stored value already matches the seed's value.

    EXISTS BECAUSE `Decimal('3.1') != 3.1`, AND THAT IS NOT A ROUNDING QUIBBLE.
    `cvss_base_score` is `Numeric(3, 1)`, so PostgreSQL returns a `Decimal`. The
    seed data holds Python floats, and `Decimal` compares against `float` by exact
    value — `3.1` as a float is 3.100000000000000088817841970012523233890533447,
    which is genuinely not `Decimal('3.1')`.

    Plain `!=` therefore reports eleven of the sixteen HDR rows as changed on every
    single run: eleven pointless UPDATEs per deploy, eleven misleading log lines,
    and a seeder that can never converge. Only values that happen to be
    binary-exact — 6.5, 7.5, 2.0 — compare equal, which is why the bug looks
    intermittent rather than systematic.

    Comparing through `str()` is exact for the one-decimal-place scores the column
    stores: `Decimal(str(3.1)) == Decimal('3.1')`.

    A tolerance would be the wrong fix. These are catalog values with one decimal
    place, not measurements, and a tolerance would also mask a genuine 0.05 edit.
    """
    if isinstance(current, Decimal) and isinstance(desired, (int, float)):
        return current == Decimal(str(desired))
    return current == desired


async def seed_security_checks(session: AsyncSession, *, dry_run: bool = False) -> SeedResult:
    """Reconcile the catalog. Safe to run repeatedly.

    DOES NOT COMMIT. The caller owns the transaction — `seed.py` commits once
    for the whole run, so a failure partway through leaves the database
    untouched rather than half-seeded. A half-seeded catalog is worse than an
    empty one: the scanner would run, succeed, and report on a subset of rules
    with nothing signalling that the rest are missing.
    """
    repo = SecurityCheckRepository(session)
    result = SeedResult()

    for row in SECURITY_CHECKS:
        rule_id = row["rule_id"]
        existing = await repo.get_by_rule_id(rule_id)

        if existing is None:
            if not dry_run:
                await repo.create(**row)
            result.created += 1
            logger.info("seed.security_check_created", rule_id=rule_id)
            continue

        changes = {
            key: row[key]
            for key in _COMPARED_FIELDS
            if key in row and not _equivalent(getattr(existing, key), row[key])
        }

        if not changes:
            result.unchanged += 1
            continue

        if not dry_run:
            for key, value in changes.items():
                setattr(existing, key, value)
            await session.flush()
        result.updated += 1
        logger.info("seed.security_check_updated", rule_id=rule_id, fields=sorted(changes))

    logger.info(
        "seed.security_checks_complete",
        created=result.created,
        updated=result.updated,
        unchanged=result.unchanged,
        dry_run=dry_run,
    )
    return result


__all__ = ["SeedResult", "seed_security_checks"]
