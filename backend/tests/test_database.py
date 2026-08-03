"""Database connection, migration, and seed tests — Step 4 Part 10.

WHY THESE EXIST
    Part 10 asks for tests covering the database connection, migrations, and
    seed scripts. Each protects a failure mode that is silent rather than loud:

      * a schema one migration behind the code
      * a seed that creates duplicates on its second run
      * a pool configured for production while running in CI

WHAT THEY DO NOT DO
    They do not create the schema. `alembic upgrade head` is a prerequisite —
    see `conftest.py:schema_ready` for why papering over that would let a
    broken migration ship green.
"""

from __future__ import annotations

import pytest

from app.config.settings import Settings, get_settings
from app.db.config import build_engine_options, describe_pool
from app.db.init_db import (
    MINIMUM_POSTGRES_VERSION,
    check_connection,
    check_migrations,
    verify_schema,
)
from app.exceptions.database import translate_database_error

# NO module-level `pytest.mark.asyncio` here. This module mixes sync tests
# (engine configuration, error translation — both pure functions) with async
# ones, and `asyncio_mode = "auto"` in pyproject.toml already treats async test
# functions as asyncio tests. Applying the marker module-wide would attach it to
# the sync tests too, which pytest-asyncio rejects outright.


# ── Pure unit tests: no database required ─────────────────────────────


class TestEngineConfiguration:
    """Part 8 — environment-based configuration."""

    def _settings(self, environment: str) -> Settings:
        return get_settings().model_copy(update={"ENVIRONMENT": environment})

    def test_ci_disables_pooling(self) -> None:
        """Each parallel pytest worker is a separate PROCESS with its own pool.

        `DB_POOL_SIZE=10` across 8 workers claims 80 connections before a
        single test runs, which exhausts the server and looks like flaky tests
        rather than a configuration error.
        """
        from sqlalchemy.pool import NullPool

        options = build_engine_options(self._settings("ci"))
        assert options["poolclass"] is NullPool
        assert "pool_size" not in options

    def test_production_uses_documented_values(self) -> None:
        settings = self._settings("production")
        options = build_engine_options(settings)
        assert options["pool_size"] == settings.DB_POOL_SIZE
        assert options["max_overflow"] == settings.DB_MAX_OVERFLOW

    def test_local_clamps_pool_size(self) -> None:
        """One developer, one process — a large pool holds idle connections
        against a frequently shared local database."""
        options = build_engine_options(self._settings("local"))
        assert options["pool_size"] <= 5

    def test_pre_ping_always_enabled(self) -> None:
        """The reconnect strategy's first line, in every environment.

        It is the only one of the three mechanisms that acts BEFORE the caller
        sees an error.
        """
        for environment in ("local", "ci", "staging", "production"):
            assert build_engine_options(self._settings(environment))["pool_pre_ping"] is True

    def test_statement_timeout_is_server_side(self) -> None:
        """A Python-side timeout cancels the coroutine but leaves PostgreSQL
        executing the statement and holding its locks."""
        connect_args = build_engine_options(self._settings("production"))["connect_args"]
        assert "statement_timeout" in connect_args["options"]
        assert "TimeZone=UTC" in connect_args["options"]

    def test_connect_args_use_psycopg_spelling(self) -> None:
        """`server_settings` is an ASYNCPG parameter; psycopg rejects it.

        Regression test. The original implementation used the asyncpg spelling,
        which psycopg refuses at connect time:

            psycopg.ProgrammingError: invalid connection option "server_settings"

        Nothing could reach the database at all, and no unit test caught it
        because the test fixture builds its own engine — see
        `test_engine_options_actually_connect` for the integration half.
        """
        connect_args = build_engine_options(self._settings("production"))["connect_args"]
        assert "server_settings" not in connect_args
        assert set(connect_args) == {"application_name", "options"}

    def test_describe_pool_reports_effective_values(self) -> None:
        """A developer who set DB_POOL_SIZE=20 and sees it clamped learns
        something; one who sees their own input echoed back does not."""
        description = describe_pool(self._settings("ci"))
        assert description["pooling"].startswith("disabled")


class TestErrorTranslation:
    """Part 9 — driver exceptions must not escape the data layer."""

    class _FakeDiag:
        def __init__(self, sqlstate: str, constraint: str | None) -> None:
            self.sqlstate = sqlstate
            self.constraint_name = constraint

    class _FakeOrig(Exception):
        def __init__(self, sqlstate: str, constraint: str | None = None) -> None:
            super().__init__("driver failure")
            self.sqlstate = sqlstate
            self.diag = TestErrorTranslation._FakeDiag(sqlstate, constraint)

    class _FakeWrapper(Exception):
        def __init__(self, orig: Exception) -> None:
            super().__init__("wrapped")
            self.orig = orig

    def _translate(self, sqlstate: str, constraint: str | None = None):
        return translate_database_error(self._FakeWrapper(self._FakeOrig(sqlstate, constraint)))

    def test_unique_violation_is_conflict(self) -> None:
        error = self._translate("23505", "uq_users_email")
        assert error.status_code == 409
        assert error.details["constraint"] == "uq_users_email"

    def test_foreign_key_violation_is_unprocessable(self) -> None:
        """422, not 404: the endpoint was right; a value inside the payload
        points at something absent."""
        assert self._translate("23503").status_code == 422

    def test_check_violation_is_unprocessable(self) -> None:
        assert self._translate("23514").status_code == 422

    def test_deadlock_is_retryable(self) -> None:
        """Nobody did anything wrong. The victim is arbitrary and its
        transaction was fully rolled back, which is what makes retry SAFE
        rather than merely hopeful."""
        error = self._translate("40P01")
        assert error.retryable is True
        assert error.status_code == 409

    def test_connection_error_drops_details(self) -> None:
        """A connection error's diagnostics can include the DSN, and this one
        reaches the client as a 503."""
        error = self._translate("08006", "irrelevant")
        assert error.status_code == 503
        assert not error.details

    def test_unknown_sqlstate_stays_generic(self) -> None:
        """Guessing a friendlier status for an error we do not understand is
        worse than admitting we do not understand it."""
        assert self._translate("XX000").status_code == 500


# ── Integration: database required ────────────────────────────────────


@pytest.mark.requires_db
class TestEngineOptionsAgainstDatabase:
    async def test_engine_options_actually_connect(self) -> None:
        """Build an engine from the REAL options and open a connection.

        THE UNIT TESTS ABOVE CANNOT CATCH A BAD DRIVER PARAMETER. They assert
        on a dict, and a dict with the wrong key looks perfectly valid until
        libpq sees it. The `server_settings` bug passed every unit test and
        broke every connection.

        This test also verifies the runtime parameters were actually APPLIED,
        rather than merely accepted — a typo'd GUC name is silently ignored by
        libpq's `options`, so asserting on the string is not enough.
        """
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        settings = get_settings()
        engine = create_async_engine(str(settings.DATABASE_URL), **build_engine_options(settings))
        try:
            async with engine.connect() as conn:
                timeout = (await conn.execute(text("SHOW statement_timeout"))).scalar_one()
                timezone = (await conn.execute(text("SHOW TimeZone"))).scalar_one()
                app_name = (await conn.execute(text("SHOW application_name"))).scalar_one()
        except Exception as exc:
            pytest.fail(f"engine built from build_engine_options() cannot connect: {exc}")
        finally:
            await engine.dispose()

        assert timeout == "30s", f"statement_timeout not applied, got {timeout!r}"
        assert timezone == "UTC", f"TimeZone not applied, got {timezone!r}"
        assert app_name.startswith("inspectwp"), f"application_name not applied: {app_name!r}"


@pytest.mark.requires_db
class TestConnection:
    async def test_reports_server_facts(self, engine) -> None:
        """A check that only says 'ok' cannot answer the question that follows
        a failure: WHICH database did it connect to?"""
        info = await check_connection(engine)
        assert info["database"]
        assert info["user"]
        assert len(info["version_tuple"]) == 2

    async def test_meets_documented_minimum(self, engine) -> None:
        info = await check_connection(engine)
        if info["version_tuple"] < MINIMUM_POSTGRES_VERSION:
            pytest.skip(
                f"server is {info['server_version']}, below the documented "
                f"minimum {MINIMUM_POSTGRES_VERSION}"
            )


@pytest.mark.requires_db
class TestMigrations:
    async def test_schema_is_at_head(self, engine, schema_ready) -> None:
        """An application starting against the wrong schema is more dangerous
        than one that fails to start."""
        state = await check_migrations(engine, strict=False)
        assert state["applied"] is not None, "run: alembic upgrade head"
        assert state["is_current"], f"applied={state['applied']} expected={state['expected']}"

    async def test_every_model_table_exists(self, engine, schema_ready) -> None:
        result = await verify_schema(engine, strict=False)
        assert result["is_valid"], f"missing tables: {result['missing']}"


@pytest.mark.requires_db
class TestTransactionHelper:
    """Regression tests for `app/db/utils.py:transaction()`."""

    async def test_commits_after_a_preceding_read(self, engine, schema_ready) -> None:
        """A READ BEFORE THE WRITE MUST NOT SUPPRESS THE COMMIT.

        SQLAlchemy autobegins a transaction on the first statement, so a
        session that has merely run a SELECT reports `in_transaction() == True`.
        An earlier version of `transaction()` used that as its nesting test and
        therefore took the "join the caller" branch — committing nothing.

        The shape is completely ordinary:

            if await repo.exists(...):   # autobegins
                raise Conflict()
            async with transaction(session):
                await repo.create(...)   # silently never committed

        This test uses TWO SEPARATE CONNECTIONS deliberately. A single session
        reads its own uncommitted rows, which is exactly why the original bug
        survived a passing test suite.
        """
        import uuid

        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from app.db.utils import transaction
        from app.models.enums import UserStatus
        from app.repositories.user import UserRepository

        factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        email = f"txn-{uuid.uuid4().hex[:12]}@example.com"

        async with factory() as session:
            repo = UserRepository(session)
            # The read that autobegins the transaction.
            assert await repo.email_exists(email) is False
            assert session.in_transaction(), "precondition: SQLAlchemy has autobegun"

            async with transaction(session):
                await repo.create(
                    email=email,
                    display_name="Txn Test",
                    password_hash="argon2id$placeholder",
                    status=UserStatus.ACTIVE,
                )

        # A DIFFERENT connection. Only a real commit is visible here.
        try:
            async with factory() as verifier:
                found = await UserRepository(verifier).get_by_email(email)
                assert found is not None, "write was never committed"
        finally:
            async with engine.begin() as conn:
                await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})

    async def test_nested_blocks_commit_once_at_the_outermost(self, engine, schema_ready) -> None:
        """An inner block must not commit work the outer block has not finished."""
        import uuid

        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from app.db.utils import transaction
        from app.models.enums import UserStatus
        from app.repositories.user import UserRepository

        factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        email = f"nest-{uuid.uuid4().hex[:12]}@example.com"

        with pytest.raises(RuntimeError, match="deliberate"):
            async with factory() as session:
                repo = UserRepository(session)
                async with transaction(session):
                    async with transaction(session):
                        await repo.create(
                            email=email,
                            display_name="Nested",
                            password_hash="argon2id$placeholder",
                            status=UserStatus.ACTIVE,
                        )
                    # The inner block exited. If it had committed, the row
                    # would survive the failure below.
                    raise RuntimeError("deliberate failure after the inner block")

        async with factory() as verifier:
            assert await UserRepository(verifier).get_by_email(email) is None, (
                "the inner block committed work the outer block abandoned"
            )
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


@pytest.mark.requires_db
class TestSeedIdempotency:
    async def test_running_twice_creates_no_duplicates(self, session) -> None:
        """Part 6's explicit requirement: "Running it twice must not create
        duplicates."

        Both runs happen inside the test's rollback transaction, so nothing
        persists beyond the test.
        """
        from scripts.seed_security_checks import seed_security_checks

        first = await seed_security_checks(session)
        assert first.total > 0

        second = await seed_security_checks(session)
        assert second.created == 0, "second run must create nothing"
        assert second.unchanged == first.total, "everything must be recognised as unchanged"

    def test_decimal_columns_compare_equal_to_their_seed_floats(self) -> None:
        """REGRESSION — `Decimal('3.1') != 3.1`.

        `cvss_base_score` is `Numeric(3, 1)`, so PostgreSQL returns a `Decimal`
        while the seed holds a float. Plain `!=` reported eleven of the sixteen
        HDR rows as changed on every run — eleven pointless UPDATEs per deploy and
        a seeder that could never converge.

        The bug was invisible for one reason worth recording: 6.5, 7.5 and 2.0 are
        binary-exact and DID compare equal. A test using only those values passes
        while the seeder is broken for every other score, which is why this test
        asserts on the values that are NOT exact.
        """
        from decimal import Decimal

        from scripts.seed_security_checks import _equivalent

        for score in (3.1, 4.3, 4.8, 5.4, 6.1, 3.7):
            # The premise, asserted rather than described: plain `!=` is True for
            # these, which is what made the seeder report them changed forever.
            assert Decimal(str(score)) != score, f"{score} is unexpectedly binary-exact"
            assert _equivalent(Decimal(str(score)), score), f"{score} must compare equal"

        # Binary-exact values must keep working.
        for score in (6.5, 7.5, 2.0):
            assert _equivalent(Decimal(str(score)), score)

        # A genuine change must still be detected — the fix must not be a
        # tolerance that swallows real edits.
        assert not _equivalent(Decimal("3.1"), 3.2)
        assert not _equivalent(Decimal("3.1"), None)
        assert _equivalent(None, None)

    async def test_knowledge_base_links_to_rules(self, session) -> None:
        """Articles carry a NOT NULL FK to their rule, so ordering matters.

        ASSERTS ON `total`, NOT ON `created`. A seeded developer database
        already holds these rows, so a second run legitimately creates nothing
        — and a test that demanded `created > 0` would pass on an empty
        database and fail on a real one, which makes it a test of the
        environment rather than of the code.

        `skipped == []` is the invariant that actually matters: every article
        resolved its parent rule.
        """
        from scripts.seed_knowledge_base import seed_knowledge_base
        from scripts.seed_security_checks import seed_security_checks

        await seed_security_checks(session)
        result = await seed_knowledge_base(session)

        assert result.total > 0, "no articles were reconciled at all"
        assert result.skipped == [], f"orphaned articles: {result.skipped}"

    async def test_seed_reports_coverage_gap(self, session) -> None:
        """knowledge_base.md §5 wants one article per rule; Phase 1 does not
        meet that yet. Measuring the gap is what keeps it from being silent."""
        from scripts.seed_knowledge_base import report_coverage, seed_knowledge_base
        from scripts.seed_security_checks import seed_security_checks

        await seed_security_checks(session)
        await seed_knowledge_base(session)

        coverage = await report_coverage(session)
        assert coverage["rules"] > 0
        assert coverage["documented"] >= 1
        # The shortfall is expected at this stage and must be reported, not hidden.
        assert isinstance(coverage["missing"], list)
