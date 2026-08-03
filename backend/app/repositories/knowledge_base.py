"""KnowledgeBaseRepository — data access for `knowledge_base`.

WHY IT EXISTS
    Knowledge base articles are VERSIONED, and versioning changes what "fetch
    the article" means. There are two distinct questions:

      * what does this rule's documentation say TODAY?      -> published version
      * what did it say when this finding was detected?     -> pinned version

    Both are needed constantly, and conflating them silently rewrites history
    in old reports. Naming them as separate methods is the point of this class.

RESPONSIBILITY
    Row access for `knowledge_base`. It does NOT author content, render
    markdown, decide publication, or generate AI text.

CLEAN ARCHITECTURE
    Data layer. knowledge_base.md §18: "The Knowledge Base is documentation,
    not detection logic." It is also the AI layer's ONLY source of remediation
    truth — §9: "AI must not invent remediation that contradicts the Knowledge
    Base" — and the AI layer reads through here without any write path.

BEST PRACTICES
    A new version is a NEW ROW, never an UPDATE, so historical findings keep
    resolving to the text their report was written from.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.models.enums import KnowledgeBaseStatus
from app.models.knowledge_base import KnowledgeBase
from app.repositories.base import BaseRepository


class KnowledgeBaseRepository(BaseRepository[KnowledgeBase]):
    model = KnowledgeBase
    #: PAGINATION.md §8.1 — "Reference material reads as a stable index".
    default_sort = "kb_id"
    #: `idx_knowledge_base_kb_id`, `_rule_id`, `_slug`, `_status`.
    sortable_fields = frozenset({"kb_id", "rule_id", "version", "status", "id"})

    async def get_published_for_rule(self, rule_id: str) -> KnowledgeBase | None:
        """The CURRENT article for a rule.

        Published only. §8: "Only Published entries are available to reports
        and dashboards." A draft article reaching a customer report would
        publish unreviewed security advice under our name.

        Backed by the partial index `idx_knowledge_base_published`, whose
        predicate is `status = 'published'` — so this lookup never scans the
        deprecated and archived versions that accumulate over time.
        """
        rows = await self.get_all(
            filters={"rule_id": rule_id, "status": KnowledgeBaseStatus.PUBLISHED},
            sort="-version",
            limit=1,
        )
        return rows[0] if rows else None

    async def get_version(self, rule_id: str, version: str) -> KnowledgeBase | None:
        """A SPECIFIC version — the historical-accuracy path.

        THIS IS WHAT MAKES OLD REPORTS REPRODUCIBLE. A finding stores both
        `knowledge_base_id` and `knowledge_base_version`
        (DATABASE_SCHEMA.md §17), so regenerating a March report in September
        cites the guidance the customer was actually given in March.

        §5: "Knowledge Base updates must never modify historical reports."
        Resolving a finding through `get_published_for_rule` instead of this
        method is precisely the bug that rule exists to prevent — it would
        silently rewrite the remediation advice in every historical report.

        NOT FILTERED BY STATUS, deliberately. The pinned version is very often
        deprecated by now; that is the normal case, not an error.
        """
        rows = await self.get_all(filters={"rule_id": rule_id, "version": version}, limit=1)
        return rows[0] if rows else None

    async def list_versions(self, rule_id: str) -> list[KnowledgeBase]:
        """Every version of a rule's article, newest first."""
        return await self.get_all(filters={"rule_id": rule_id}, sort="-version")

    async def get_by_kb_id(self, kb_id: str, version: str | None = None) -> KnowledgeBase | None:
        """Look up by article identifier (`KB-HDR-001`), optionally pinned."""
        filters: dict[str, object] = {"kb_id": kb_id}
        if version is not None:
            filters["version"] = version
        else:
            filters["status"] = KnowledgeBaseStatus.PUBLISHED
        rows = await self.get_all(filters=filters, sort="-version", limit=1)
        return rows[0] if rows else None

    async def publish(self, article: KnowledgeBase) -> KnowledgeBase:
        """Move an article to PUBLISHED and stamp the date.

        DOES NOT DEPRECATE THE PREVIOUS VERSION, and that omission is
        deliberate rather than an oversight. §12's workflow deprecates the old
        version when a new one is published, but deciding WHICH prior version
        to deprecate is a content-lifecycle decision, not a data-access one —
        and doing it implicitly here would mean a single `publish()` call
        quietly mutating a row the caller never named.
        """
        article.status = KnowledgeBaseStatus.PUBLISHED
        article.published_at = datetime.now(UTC)
        await self.session.flush()
        return article

    async def upsert_version(
        self, rule_id: str, version: str, **values: object
    ) -> tuple[KnowledgeBase, bool]:
        """Create or update one `(rule_id, version)` article. Returns `(row, created)`.

        THE IDEMPOTENCY PRIMITIVE FOR SEEDING (Part 6). Keyed on
        `(rule_id, version)` because that is exactly the unique constraint
        `uq_knowledge_base_rule_id_version`, so the seed's notion of identity
        and the database's are the same one.

        UPDATING A VERSION IN PLACE IS SAFE ONLY FOR UNPUBLISHED CONTENT
        CORRECTIONS. Substantive changes to published guidance must be a NEW
        VERSION (§7), because findings pin the version string — editing a
        published article in place would retroactively change what every
        historical report says, which §5 forbids outright.
        """
        current = await self.get_version(rule_id, version)
        if current is None:
            return await self.create(rule_id=rule_id, version=version, **values), True

        for key, value in values.items():
            setattr(current, key, value)
        await self.session.flush()
        return current, False

    async def for_security_check(self, security_check_id: UUID) -> list[KnowledgeBase]:
        """Every article version belonging to a rule, by foreign key."""
        return await self.get_all(filters={"security_check_id": security_check_id}, sort="-version")


__all__ = ["KnowledgeBaseRepository"]
