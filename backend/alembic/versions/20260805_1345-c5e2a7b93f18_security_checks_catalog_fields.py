"""security_checks: the four catalog fields that need storage

Revision ID: c5e2a7b93f18
Revises: b7d4e8a15c32
Created: 2026-08-05 13:45:11.204873+00:00

WHY THESE FOUR AND NOT THE OTHER FIVE.

  `docs/04_API/knowledge_base.md` §5.1 publishes 22 fields for a Security Check.
  The table had 15 columns. Of the nine missing fields, five are DERIVED rather
  than stored, and deliberately so:

    enabled                 SecurityCheckRepository.list_executable() already
                            defines what executable means; a second definition in
                            a column is a second thing to keep in sync
    knowledge_base_id       the related article's `kb_id`
    owasp_category, cwe_id  first element of the existing list columns
    supports_verification   a `BaseRule` class attribute
    evidence_type           a `BaseRule` class attribute
    confidence_strategy     a `BaseRule` class attribute

  §5.4's argument is why the last three belong on the rule class: they describe
  what the rule DOES. A column describing behaviour can disagree with the
  behaviour, and for `supports_verification` the symptom is a Verify button that
  404s — the exact error `findings.md` §10.5 wants clients to avoid hitting.

  The four columns added here are genuinely reference data. Nothing in the code
  can derive the CVSS vector string that a human assigned, the CWE's official
  title, or which rule-set release introduced a check.

WHY ALL FOUR ARE NULLABLE.
  §5.1 marks `cvss_vector`, `cwe_name` and `deprecated_in_version` nullable, and
  they stay that way. `introduced_in_version` is marked NOT NULL there, and is
  nullable HERE — because the 65 rules already in the catalog were introduced by
  releases nobody recorded, and inventing a version for them would be worse than
  admitting it is unknown. A backfill is possible later from
  `SCANNER_CATALOG.md`; a fabricated value is not correctable, because nothing
  would distinguish it from a real one.

CHECKLIST — docs/10_DEPLOYMENT/DATABASE.md §5.5:

  [x] Tested forward on a PRODUCTION-SIZED dataset. Four nullable `ADD COLUMN`s
      with no DEFAULT are catalog-only on PostgreSQL — no table rewrite, cost
      independent of row count. `security_checks` is one row per rule (65 today),
      so this is trivial regardless.
  [x] `downgrade()` works and is lossless in the only direction that matters: it
      drops columns the previous application version never read.
  [x] Tested forward AGAIN after downgrade.
  [x] No index created. None of these four is a query key — the catalog is
      filtered by category, severity and status, which are already indexed.
  [x] No lock held longer than 1 second at production volume.
  [x] No backfill. See the nullability note above: the absence is the honest
      value, not a gap to fill with a guess.
  [x] ADDITIVE ONLY, so rollback-eligible.
  [x] Not an audit table, so no REVOKE is required.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "c5e2a7b93f18"
down_revision: str | None = "b7d4e8a15c32"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


#: (name, type) — each cites the row of `knowledge_base.md` §5.1 it satisfies.
COLUMNS: Sequence[tuple[str, sa.types.TypeEngine[object]]] = (
    # §129. Long enough for a CVSS 4.0 vector, which is roughly twice a 3.1 one.
    ("cvss_vector", sa.String(length=255)),
    # §132 — the CWE's official title, e.g. "Protection Mechanism Failure".
    ("cwe_name", sa.String(length=300)),
    # §137–138. Rule-set versions, e.g. `2026.07.1`.
    ("introduced_in_version", sa.String(length=32)),
    ("deprecated_in_version", sa.String(length=32)),
)


def upgrade() -> None:
    for name, type_ in COLUMNS:
        op.add_column("security_checks", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name, _type in reversed(COLUMNS):
        op.drop_column("security_checks", name)
