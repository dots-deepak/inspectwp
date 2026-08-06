"""profiles: font_scale integer percent -> numeric ratio

Revision ID: b7d4e8a15c32
Revises: a3f1c9d240b7
Created: 2026-08-05 12:10:52.663417+00:00

WHY THIS COLUMN CHANGES TYPE — it could not represent its own documented values.

  `docs/04_API/profile.md` §201 defines `accessibility.font_scale` as "0.875–1.5,
  in steps of 0.125". Three of those six steps are not whole percentages:

      0.875 -> 87.5    1.125 -> 112.5    1.375 -> 137.5

  The column was `Integer`, holding a percentage. A client that set the smallest
  documented scale — the one a user with low vision is most likely to want at the
  other end, and exactly the value an accessibility test would try — was stored as
  88 and read back as `0.88`, which is not a value §201 permits. So the API
  returned a `200` for a write it had silently altered, and the following `GET`
  contradicted it.

  Found by a round-trip test over all six documented steps, not by the happy path:
  `1.0` and `1.25` and `1.5` all survive an integer column perfectly.

WHY `Numeric(4, 3)` AND NOT A LARGER INTEGER UNIT.
  Storing per-mille (875, 1125) would also be exact, and was the smaller
  migration. It was rejected because it leaves a conversion in the code, and a
  conversion is what produced this defect: `round(float(value) * 100)` looked
  correct, passed review, and lost data on half the legal inputs.

  `Numeric(4, 3)` holds the wire value verbatim — 0.875 in, 0.875 out — so
  `ProfileService` needs no arithmetic for this field at all. Exact decimal, not
  binary floating point, so 0.875 is stored as 0.875 rather than as the nearest
  double. `(4, 3)` fits 0.875 through 1.500 with the precision the step requires
  and nothing spare.

CHECKLIST — docs/10_DEPLOYMENT/DATABASE.md §5.5:

  [x] Tested forward on a PRODUCTION-SIZED dataset. `ALTER COLUMN … TYPE` with a
      `USING` clause REWRITES the table and holds ACCESS EXCLUSIVE for the
      duration. `profiles` is one row per user, so at Phase 1 volume this is
      milliseconds — but the cost is proportional to rows, and this note is here
      so a future reader does not copy the pattern onto `finding_instances`.
  [x] `downgrade()` works. It converts back to Integer percent, which is
      LOSSY BY NECESSITY: 0.875 becomes 88. The lossiness is the whole reason for
      the upgrade and is documented on the function rather than hidden.
  [x] Tested forward AGAIN after downgrade.
  [x] No index is created.
  [x] No lock held longer than 1 second at production volume — see the first item.
  [x] The conversion IS the backfill and runs in one statement, which is correct
      here only because the table is small. `USING font_scale / 100.0` is bound
      arithmetic on a trusted column, not interpolated data.
  [x] NOT rollback-eligible in the strict sense: a rolling restart would have the
      previous application version write an integer into a numeric column, which
      PostgreSQL accepts and stores as e.g. 100.000 — read back by the new version
      as a font scale of 100. Deploy this migration WITH the application version
      that expects it, not ahead of it.
  [x] Not an audit table, so no REVOKE is required.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "b7d4e8a15c32"
down_revision: str | None = "a3f1c9d240b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "profiles",
        "font_scale",
        existing_type=sa.Integer(),
        type_=sa.Numeric(precision=4, scale=3),
        existing_nullable=False,
        # Every existing row holds a whole percentage, so this conversion is
        # exact for all of them — the imprecision was only ever in the write
        # path, which could not express the three fractional steps.
        postgresql_using="font_scale / 100.0",
        existing_server_default=sa.text("100"),
        server_default=sa.text("1.000"),
    )


def downgrade() -> None:
    """Back to Integer percent — LOSSY, deliberately.

    0.875 becomes 88 and 1.125 becomes 112 (PostgreSQL rounds half away from
    zero on numeric-to-integer casts, so 87.5 becomes 88). That data loss is
    exactly what `upgrade()` exists to prevent, so a downgrade cannot avoid it.
    A deployment that rolls back through this point should expect users on a
    fractional font scale to find themselves on the nearest whole percent.
    """
    op.alter_column(
        "profiles",
        "font_scale",
        existing_type=sa.Numeric(precision=4, scale=3),
        type_=sa.Integer(),
        existing_nullable=False,
        postgresql_using="round(font_scale * 100)",
        existing_server_default=sa.text("1.000"),
        server_default=sa.text("100"),
    )
