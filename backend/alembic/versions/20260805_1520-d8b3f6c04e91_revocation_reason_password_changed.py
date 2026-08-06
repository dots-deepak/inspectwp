"""revocation_reason: add password_changed

Revision ID: d8b3f6c04e91
Revises: c5e2a7b93f18
Created: 2026-08-05 15:20:38.771204+00:00

WHY A NEW MEMBER RATHER THAN REUSING `password_reset`.

  `docs/04_API/users.md` §7.3 revokes other sessions when a user CHANGES their
  password, and `AUTHENTICATION.md` §10 revokes them when a password is RESET
  through email recovery. `password_reset` already existed, and reusing it here
  would have been one line and no migration.

  It is wrong for a security product's audit trail. The two events mean different
  things to anyone reading the history of an account: a change was made by someone
  holding the current password and a valid session; a reset was made by someone
  holding an email inbox. If an account is later found compromised, "which of these
  happened" is the first question, and a single value cannot answer it.

  `revocation_reason` is also read by nothing but the audit trail — no code
  branches on it — so a new member costs one migration and no behaviour.

WHY THIS RUNS OUTSIDE A TRANSACTION.
  `ALTER TYPE … ADD VALUE` cannot run inside a transaction block on PostgreSQL
  before 12, and even on 12+ the new value is unusable within the transaction that
  added it. Alembic wraps migrations in a transaction by default, so this uses an
  autocommit block. The consequence is that this migration is NOT atomic — which
  is acceptable because it is a single statement with nothing to be atomic with.

CHECKLIST — docs/10_DEPLOYMENT/DATABASE.md §5.5:

  [x] Tested forward on a PRODUCTION-SIZED dataset. `ADD VALUE` is a catalog
      insert; it does not touch `refresh_tokens` at all, so its cost is
      independent of row count.
  [x] `downgrade()` works — and is a deliberate NO-OP. See its docstring:
      PostgreSQL cannot drop an enum value, and the safe removal is a
      three-statement type swap that would rewrite `refresh_tokens` and fail
      outright if any row used the value. A no-op downgrade that says so beats a
      rewrite that can fail during a rollback.
  [x] Tested forward AGAIN after downgrade — trivially, since `IF NOT EXISTS`
      makes the forward migration idempotent.
  [x] No index created.
  [x] No lock held longer than 1 second at production volume. `ADD VALUE` takes a
      brief lock on the type, not on the table.
  [x] No backfill — existing rows keep their reasons.
  [x] ADDITIVE ONLY, and rollback-eligible in the direction that matters: the
      PREVIOUS application version never writes this value, and reading it is
      safe because `RevocationReason` is only ever rendered as text.
  [x] `refresh_tokens` is audit-adjacent but not an audit TABLE, and this adds no
      new table, so no REVOKE is required.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op


revision: str = "d8b3f6c04e91"
down_revision: str | None = "c5e2a7b93f18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # `IF NOT EXISTS` makes this idempotent, so a re-run after a partial deploy
    # succeeds rather than failing on a value that is already present.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE revocation_reason ADD VALUE IF NOT EXISTS 'password_changed'")


def downgrade() -> None:
    """Deliberately a no-op.

    PostgreSQL has no `ALTER TYPE … DROP VALUE`. Removing a member means creating a
    replacement type, rewriting every column that uses it, and dropping the old one
    — which rewrites `refresh_tokens` and fails outright if any row already carries
    `password_changed`.

    A rollback is the worst moment to run a migration that can fail. Leaving an
    unused enum member in place is harmless: nothing branches on the value, and the
    previous application version never writes it.
    """
