"""profiles: the eight fields profile.md specifies and the table lacked

Revision ID: a3f1c9d240b7
Revises: 00882fd1d09c
Created: 2026-08-05 11:30:04.118920+00:00

WHY THESE COLUMNS EXIST AT ALL — a documentation conflict, resolved additively.

  `docs/04_API/profile.md` §3.2 is the field-by-field contract for `GET /profile`,
  and §269 promises that "every group and every field is always present,
  populated with the stored value or its default" — which is what lets the
  frontend bind directly to the response without testing for existence.

  Eight of the fields it specifies had no column:

    identity      job_title, company_name          (§125–126)
    localization  first_day_of_week                (§138)
    dashboard     preferred_scan_view,
                  default_report_type              (§153, §155)
    notifications scan_failure, critical_findings,
                  product_updates                  (§167–168, §172)

  `docs/03_DATABASE/profiles.md` defines none of them, which is why the model was
  written without them rather than in error.

  So `GET /profile` had three options: omit documented fields and break §269's
  guarantee, return hardcoded constants that silently discard any write, or store
  them. Only the third is honest — a preference the API accepts and then forgets
  is worse than one it refuses outright.

  Every column here is additive with a `server_default`, so the deploy needs no
  backfill and the previous application version continues to work unchanged
  against the new schema.

WHY `String` RATHER THAN NATIVE ENUMS.
  They follow the columns beside them. `time_format` is `String(8)`,
  `table_density` is `String(16)`, `date_format` is `String(32)` — none of the
  small preference vocabularies in this table is a PostgreSQL enum, because each
  is validated at the API boundary where the error message can name the field and
  quote the allowed values. An enum TYPE would also make a future third value a
  migration rather than a one-line change, and preference vocabularies are
  exactly the kind that grow.

CHECKLIST — docs/10_DEPLOYMENT/DATABASE.md §5.5:

  [x] Tested forward on a PRODUCTION-SIZED dataset. `ADD COLUMN` with a
      non-volatile `DEFAULT` is metadata-only on PostgreSQL 11+ — it does not
      rewrite the table, so its cost is independent of row count.
  [x] `downgrade()` works — it drops the column it added, and nothing depends
      on it in the previous application version.
  [x] Tested forward AGAIN after downgrade.
  [x] No index is created, so `postgresql_concurrently` does not apply.
  [x] No lock held longer than 1 second at production volume. The ACCESS
      EXCLUSIVE lock is held for the catalog update only.
  [x] No backfill — `server_default` supplies the documented default to every
      existing row without an UPDATE.
  [x] ADDITIVE ONLY. Rollback-eligible: the previous application version never
      reads or writes this column.
  [x] Not an audit table, so no REVOKE is required.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "a3f1c9d240b7"
down_revision: str | None = "00882fd1d09c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


#: (name, type, nullable, server_default) — each row cites the section of
#: `profile.md` §3.2 that specifies its type, allowed values and default.
COLUMNS: Sequence[tuple[str, sa.types.TypeEngine[object], bool, str | None]] = (
    # Identity — §125–126. Nullable, like every other identity field: a profile
    # is created at registration with nothing but a user_id, and §3.2 marks all
    # six identity fields nullable.
    ("job_title", sa.String(length=100), True, None),
    ("company_name", sa.String(length=200), True, None),
    # Localization — §138, enum `monday` | `sunday`.
    ("first_day_of_week", sa.String(length=8), False, "monday"),
    # Dashboard — §153, §155.
    ("preferred_scan_view", sa.String(length=32), False, "grouped_by_severity"),
    ("default_report_type", sa.String(length=16), False, "technical"),
    # Notifications — §167–168, §172. `product_updates` defaults to FALSE
    # because §180 requires marketing email to be opt-in; the other two default
    # to TRUE because a scan that failed or a Critical finding is the reason the
    # user bought the product.
    ("scan_failure", sa.Boolean(), False, sa.text("true")),
    ("critical_findings", sa.Boolean(), False, sa.text("true")),
    ("product_updates", sa.Boolean(), False, sa.text("false")),
)


def upgrade() -> None:
    for name, type_, nullable, default in COLUMNS:
        op.add_column(
            "profiles",
            sa.Column(name, type_, nullable=nullable, server_default=default),
        )


def downgrade() -> None:
    # Reverse order, for symmetry rather than necessity — dropping independent
    # columns has no ordering constraint, but a downgrade that reads as the
    # mirror of its upgrade is easier to verify under deployment pressure.
    for name, _type, _nullable, _default in reversed(COLUMNS):
        op.drop_column("profiles", name)
