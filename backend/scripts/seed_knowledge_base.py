"""Seed knowledge base articles — Step 4 Part 6.

WHY IT EXISTS
    Articles supply the remediation guidance that turns a finding from "you
    have a problem" into "here is how to fix it". knowledge_base.md §1 makes
    the separation explicit: findings carry evidence, articles carry guidance.

RESPONSIBILITY
    Reconcile `scripts/seed_data/knowledge_base.py` into the `knowledge_base`
    table, linking each article to its parent security check.

CLEAN ARCHITECTURE
    Operational script, going through the repository layer.

BEST PRACTICES
    IDEMPOTENT, keyed on `(rule_id, version)` — exactly the unique constraint
    `uq_knowledge_base_rule_id_version`, so the seed's notion of identity and
    the database's are the same one.

    RUNS AFTER THE SECURITY CHECK SEED, always. Each article carries a
    NOT NULL `security_check_id` with ON DELETE RESTRICT, so the rule must
    exist first. `seed.py` enforces the order.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.security_check import SecurityCheckRepository
from scripts.seed_data.knowledge_base import KNOWLEDGE_BASE_ARTICLES
from scripts.seed_security_checks import SeedResult

logger = get_logger(__name__)

#: Fields compared to detect a change.
#:
#: EXCLUDES `status` and `published_at`. Publication is an editorial decision
#: (§12's Draft -> Review -> Published workflow), and a seed run must not
#: silently republish an article an editor deprecated.
_COMPARED_FIELDS = (
    "kb_id",
    "slug",
    "title",
    "short_description",
    "summary",
    "technical_explanation",
    "common_causes",
    "business_risk",
    "security_risk",
    "remediation",
    "best_practices",
    "verification_steps",
    "owasp_references",
    "cwe_references",
    "external_references",
    "estimated_fix_minutes",
    "fix_difficulty",
    "author",
)


async def seed_knowledge_base(session: AsyncSession, *, dry_run: bool = False) -> SeedResult:
    """Reconcile knowledge base articles. Safe to run repeatedly.

    An article whose parent rule is absent is SKIPPED AND REPORTED rather than
    failing the run. That combination is deliberate: failing would make the
    whole seed depend on perfect ordering of two independently edited files,
    while skipping silently would leave a rule with no remediation guidance and
    nothing to indicate it. Reporting the skip keeps the run useful and the
    gap visible.

    DOES NOT COMMIT — see `seed_security_checks` for why the caller owns the
    transaction.
    """
    articles = KnowledgeBaseRepository(session)
    checks = SecurityCheckRepository(session)
    result = SeedResult()

    for row in KNOWLEDGE_BASE_ARTICLES:
        data = dict(row)
        rule_id = data["rule_id"]
        version = data["version"]

        parent = await checks.get_by_rule_id(rule_id)
        if parent is None:
            result.skipped.append(rule_id)
            logger.warning("seed.knowledge_base_orphan", rule_id=rule_id, reason="rule not found")
            continue

        data["security_check_id"] = parent.id

        existing = await articles.get_version(rule_id, version)
        if existing is None:
            if not dry_run:
                await articles.create(**data)
            result.created += 1
            logger.info("seed.knowledge_base_created", kb_id=data["kb_id"], version=version)
            continue

        changes = {
            key: data[key]
            for key in _COMPARED_FIELDS
            if key in data and getattr(existing, key) != data[key]
        }
        # Re-link if the parent rule row was recreated.
        if existing.security_check_id != parent.id:
            changes["security_check_id"] = parent.id

        if not changes:
            result.unchanged += 1
            continue

        # EDITING A PUBLISHED ARTICLE IN PLACE IS ONLY SAFE FOR CORRECTIONS.
        # §5: "Knowledge Base updates must never modify historical reports."
        # Findings pin the VERSION string, so a substantive change to published
        # guidance must be published as a new version rather than applied here
        # — otherwise every historical report silently starts citing text its
        # reader never saw. Logged at WARNING so the edit is visible in the
        # seed output rather than buried.
        if not dry_run:
            for key, value in changes.items():
                setattr(existing, key, value)
            await session.flush()
        result.updated += 1
        logger.warning(
            "seed.knowledge_base_updated_in_place",
            kb_id=data["kb_id"],
            version=version,
            fields=sorted(changes),
            note="substantive changes should be a new version - knowledge_base.md S7",
        )

    logger.info(
        "seed.knowledge_base_complete",
        created=result.created,
        updated=result.updated,
        unchanged=result.unchanged,
        skipped=len(result.skipped),
        dry_run=dry_run,
    )
    return result


async def report_coverage(session: AsyncSession) -> dict[str, object]:
    """Report which rules still have no published article.

    knowledge_base.md §5: "Each Security Check should have one active Knowledge
    Base entry." Phase 1 does not meet that yet — writing 48 authoritative
    articles is Step 13's content work.

    Measuring the gap explicitly is the point. A silent shortfall becomes a
    finding shipped to a customer with no remediation guidance attached, and
    the first person to notice is the customer.
    """
    checks = SecurityCheckRepository(session)
    articles = KnowledgeBaseRepository(session)

    all_rules = await checks.get_all(sort="rule_id")
    missing: list[str] = []
    for rule in all_rules:
        if await articles.get_published_for_rule(rule.rule_id) is None:
            missing.append(rule.rule_id)

    return {
        "rules": len(all_rules),
        "documented": len(all_rules) - len(missing),
        "missing": missing,
        "coverage_percent": round(100 * (len(all_rules) - len(missing)) / len(all_rules), 1)
        if all_rules
        else 0.0,
    }


__all__ = ["report_coverage", "seed_knowledge_base"]
