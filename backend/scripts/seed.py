"""Seed orchestrator — Step 4 Part 6.

WHY IT EXISTS
    The individual seeders are ordered and transactional as a group. Running
    them by hand in the wrong order fails on a foreign key; running them in
    separate transactions can leave the catalog seeded and its documentation
    missing. This module owns both concerns.

RESPONSIBILITY
    Order the seeders, wrap them in ONE transaction, and report what happened.

CLEAN ARCHITECTURE
    An entry point. It performs no data access itself — it composes seeders,
    which use repositories, which use the session.

BEST PRACTICES
    * ONE transaction for the whole run: seeded completely, or not at all.
    * Idempotent — Part 6's explicit requirement.
    * `--dry-run` reports what WOULD change, so a production seed can be
      reviewed before it is applied.
    * Verifies the schema before writing, so a seed against an unmigrated
      database fails with a clear message rather than "relation does not exist".

USAGE
    cd backend
    python -m scripts.seed              # apply
    python -m scripts.seed --dry-run    # report only
    python -m scripts.seed --verify     # schema + coverage, no writes
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any

from app.core.platform import configure_event_loop_policy

# MUST run before any event loop is created. On Windows the default
# ProactorEventLoop is rejected outright by psycopg's async driver, so every
# statement below would fail with an InterfaceError rather than a database
# error. Importing at module scope is not enough — the call has to happen.
configure_event_loop_policy()

from app.config.settings import get_settings  # noqa: E402
from app.core.logging import configure_logging, get_logger  # noqa: E402
from app.db.init_db import check_connection, verify_schema  # noqa: E402
from app.db.session import dispose_engine, get_session_factory  # noqa: E402
from scripts.seed_knowledge_base import report_coverage, seed_knowledge_base  # noqa: E402
from scripts.seed_security_checks import seed_security_checks  # noqa: E402

logger = get_logger(__name__)


async def run_seed(*, dry_run: bool = False, verify_only: bool = False) -> dict[str, Any]:
    """Run every seeder in dependency order, inside one transaction.

    ORDER IS NOT ARBITRARY:

        1. security_checks   (no dependencies)
        2. knowledge_base    (FK -> security_checks, NOT NULL, RESTRICT)

    Reversing it fails immediately on the foreign key, which is the correct
    outcome — but ordering it properly means the failure never arises.

    ONE TRANSACTION FOR EVERYTHING. If the knowledge base seed fails, the
    security checks roll back with it. A partially seeded database is the worst
    outcome available here: the scanner would find a catalog, run successfully,
    and produce findings with no remediation guidance — succeeding visibly
    while being wrong.
    """
    settings = get_settings()
    report: dict[str, Any] = {"environment": settings.ENVIRONMENT, "dry_run": dry_run}

    connection = await check_connection()
    report["database"] = connection["database"]
    report["server_version"] = connection["server_version"]

    # A seed against an unmigrated database otherwise fails with
    # `UndefinedTable: relation "security_checks" does not exist`, which sends
    # the reader looking for a missing model rather than a missing migration.
    schema = await verify_schema(strict=True)
    report["tables"] = schema["present_tables"]

    factory = get_session_factory()
    async with factory() as session:
        if verify_only:
            report["coverage"] = await report_coverage(session)
            return report

        try:
            checks = await seed_security_checks(session, dry_run=dry_run)
            articles = await seed_knowledge_base(session, dry_run=dry_run)

            if dry_run:
                # Nothing was written, but repository calls may have flushed
                # reads; roll back explicitly so the session cannot be reused
                # with pending state.
                await session.rollback()
            else:
                await session.commit()

        except Exception:
            await session.rollback()
            logger.error("seed.failed_rolled_back")
            raise

        report["security_checks"] = {
            "created": checks.created,
            "updated": checks.updated,
            "unchanged": checks.unchanged,
        }
        report["knowledge_base"] = {
            "created": articles.created,
            "updated": articles.updated,
            "unchanged": articles.unchanged,
            "skipped": articles.skipped,
        }

        # Coverage is read AFTER the commit so it reflects what was actually
        # persisted rather than what was staged.
        if not dry_run:
            report["coverage"] = await report_coverage(session)

    return report


def _print_report(report: dict[str, Any]) -> None:
    """Human-readable summary.

    Printed rather than only logged. A seed is run interactively by an
    operator, and structured JSON on stdout is the wrong output for a human
    deciding whether the run did what they intended.
    """
    print()
    print(f"  environment : {report['environment']}")
    print(f"  database    : {report['database']}")
    print(f"  tables      : {report['tables']}")
    if report.get("dry_run"):
        print("  MODE        : DRY RUN - nothing was written")
    print()

    for section in ("security_checks", "knowledge_base"):
        data = report.get(section)
        if not data:
            continue
        print(f"  {section}:")
        print(f"      created   : {data['created']}")
        print(f"      updated   : {data['updated']}")
        print(f"      unchanged : {data['unchanged']}")
        if data.get("skipped"):
            print(f"      SKIPPED   : {', '.join(data['skipped'])}")
            if report.get("dry_run"):
                # EXPECTED IN A DRY RUN, and worth saying so. Nothing was
                # written, so the parent security checks do not exist yet and
                # the articles have nothing to link to. Without this line the
                # output reads as a failure when it is the correct behaviour.
                print("                  (expected in --dry-run: parent rules were not created)")
        print()

    coverage = report.get("coverage")
    if coverage:
        print("  knowledge base coverage:")
        print(
            f"      {coverage['documented']}/{coverage['rules']} rules documented "
            f"({coverage['coverage_percent']}%)"
        )
        if coverage["missing"]:
            # Named explicitly rather than counted. These are rules that would
            # produce a finding with no remediation guidance, and Step 13 needs
            # the list.
            missing = coverage["missing"]
            shown = ", ".join(missing[:12])
            suffix = f" ... and {len(missing) - 12} more" if len(missing) > 12 else ""
            print(f"      awaiting articles (Step 13): {shown}{suffix}")
        print()


async def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed",
        description="Seed the InspectWP reference data. Idempotent.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would change without writing anything.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Check schema and knowledge base coverage without seeding.",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(level=settings.LOG_LEVEL, json_output=settings.ENVIRONMENT != "local")

    try:
        report = await run_seed(dry_run=args.dry_run, verify_only=args.verify)
        _print_report(report)
        return 0
    except Exception as exc:
        # The exception CLASS and message, but never a driver traceback: a
        # psycopg error routinely embeds the DSN with credentials
        # (docs/08_SECURITY/SECRETS_MANAGEMENT.md §7.4), and seed output is
        # frequently pasted into tickets and chat.
        print(f"\n  SEED FAILED: {type(exc).__name__}: {exc}\n", file=sys.stderr)
        return 1
    finally:
        await dispose_engine()


def main() -> int:
    return asyncio.run(_main())


if __name__ == "__main__":
    raise SystemExit(main())
