"""knowledge_base: publishing metadata

Revision ID: e1c7a4d52b83
Revises: d8b3f6c04e91
Created: 2026-08-06 09:10:24.418822+00:00

WHY THESE FOUR COLUMNS.

  `../04_API/knowledge_base.md` §10.3 requires `POST /admin/knowledge-base/{kb_id}/publish`
  to record `change_type`, `change_summary` and `reviewed_by`, and §10.4 requires
  `/deprecate` to record when a version was retired. None of the four existed, which
  is why `GET /knowledge-base/{kb_id}/versions` has been publishing `change_type` and
  `change_summary` as `null` since the read endpoints were built.

  §559 is the argument for `change_summary` specifically: a reader on an old version
  needs to know "whether the newer version is a wording improvement or a substantive
  change to the remediation — the difference between ignoring it and acting on it".
  Publishing `null` said "we do not know"; these columns are how it stops being null.

  `reviewed_by` IS THE ONE THAT MATTERS MOST. §717: "`reviewed_by` is required and
  must differ from the publishing administrator. Security guidance is exactly the kind
  of content where a second reader catches an error that would otherwise reach every
  customer, and requiring a distinct reviewer enforces that rather than trusting it."
  Without a column the constraint could be checked and then forgotten, which is not a
  control — it is a code comment.

  A FOREIGN KEY TO `users`, WITH `ON DELETE SET NULL`. The reviewer is a real account
  and the reference should be enforced. `SET NULL` rather than `RESTRICT` because an
  article must outlive the employment of whoever reviewed it: blocking account closure
  on a two-year-old review would make the audit trail an obstacle to routine
  administration, and losing the name is a smaller harm than that.

CHECKLIST — docs/10_DEPLOYMENT/DATABASE.md §5.5:

  [x] Tested forward on a PRODUCTION-SIZED dataset. `knowledge_base` holds 58 rows and
      grows by release, not by user action; all four columns are nullable, so no table
      rewrite and no default backfill.
  [x] `downgrade()` works and was run — it drops the constraint before the columns, so
      the order is valid.
  [x] Tested forward AGAIN after downgrade.
  [x] One index created, on `reviewed_by`. It is there for the foreign key: without it
      PostgreSQL scans `knowledge_base` on every `users` delete to enforce the action.
      At 58 rows that is free; the index costs nothing and stops being a question later.
  [x] No lock held longer than 1 second at production volume. `ADD COLUMN` with no
      default is a catalog change in PostgreSQL 11+.
  [x] No backfill. Existing rows keep `NULL`, which is honest: nobody recorded a change
      summary for them, and inventing one would put fabricated provenance on published
      security guidance.
  [x] ADDITIVE ONLY, and rollback-safe. The previous application version never reads
      these columns, so it runs unchanged against the new schema.
  [x] `knowledge_base` is not an audit table, so no REVOKE is required.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "e1c7a4d52b83"
down_revision: str | None = "d8b3f6c04e91"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # §10.3 — "initial", "minor", "major". Stored as text rather than an enum: §8.4
    # defines the vocabulary in prose, and a new kind of change should not need a
    # migration to record. The API validates the value.
    op.add_column(
        "knowledge_base",
        sa.Column("change_type", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "knowledge_base",
        sa.Column("change_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "knowledge_base",
        sa.Column("reviewed_by", sa.UUID(as_uuid=True), nullable=True),
    )
    # §10.4. Nullable because a published or draft version has not been deprecated —
    # the column IS the answer to "has it been", so a default would erase that.
    op.add_column(
        "knowledge_base",
        sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        "idx_knowledge_base_reviewed_by",
        "knowledge_base",
        ["reviewed_by"],
    )
    op.create_foreign_key(
        "fk_knowledge_base_reviewed_by_users",
        "knowledge_base",
        "users",
        ["reviewed_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_knowledge_base_reviewed_by_users", "knowledge_base", type_="foreignkey")
    op.drop_index("idx_knowledge_base_reviewed_by", table_name="knowledge_base")
    op.drop_column("knowledge_base", "deprecated_at")
    op.drop_column("knowledge_base", "reviewed_by")
    op.drop_column("knowledge_base", "change_summary")
    op.drop_column("knowledge_base", "change_type")
