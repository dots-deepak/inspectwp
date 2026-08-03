"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Created: ${create_date}

CHECKLIST — docs/10_DEPLOYMENT/DATABASE.md §5.5:

  [ ] Tested forward on a PRODUCTION-SIZED dataset. A migration that is
      instant on a hundred rows can lock a table for minutes on a million,
      and a table lock during deploy is an outage.
  [ ] `downgrade()` works. A forward migration with a broken downgrade is a
      deployment with no escape route.
  [ ] Tested forward AGAIN after downgrade — a migration that fails on a
      second application breaks a retried deployment.
  [ ] Index creation uses postgresql_concurrently=True. A plain CREATE INDEX
      blocks writes for its duration; on finding_instances that is a write
      outage. Requires op.get_context().autocommit_block().
  [ ] No lock held longer than 1 second at production volume.
  [ ] Backfills run in BATCHES with BOUND PARAMETERS — a single UPDATE over
      millions of rows generates a WAL burst that can stall archiving, and
      backfill data may originate from scanned websites
      (docs/08_SECURITY/SQL_INJECTION.md §9.3).
  [ ] ADDITIVE ONLY if this release must be rollback-eligible. Dropping or
      renaming a column requires the two-phase sequence in §7.1, because a
      rolling restart runs both application versions simultaneously.
  [ ] A new audit table has explicit REVOKE UPDATE, DELETE from the
      application role — default privileges GRANT them, so a new audit table
      inherits write access unless revoked (§4.4).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: str | None = ${repr(down_revision)}
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
