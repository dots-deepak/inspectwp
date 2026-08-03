"""Repository integration tests — Step 4 Part 10.

WHY THESE RUN AGAINST REAL POSTGRESQL
    Every behaviour asserted here is a PostgreSQL behaviour: native ENUM
    persistence, unique-violation SQLSTATE, row-value keyset comparison,
    partial indexes. A SQLite substitute would verify code paths that do not
    exist in production and would silently pass the cases most likely to break.

WHAT THEY PROTECT
    The invariants that are cheap to violate accidentally:
      * soft-deleted rows never appear in a default query
      * an immutable table cannot be soft-deleted
      * pagination never skips or duplicates a row
      * driver errors become typed application errors
"""

from __future__ import annotations

import uuid

import pytest

from app.exceptions.database import RepositoryError, ResourceConflictError
from app.models.enums import ProjectStatus, RuleCategory, RuleStatus, Severity, UserStatus
from app.repositories.project import ProjectRepository
from app.repositories.security_check import SecurityCheckRepository
from app.repositories.user import UserRepository

pytestmark = [pytest.mark.asyncio, pytest.mark.requires_db]


async def _make_user(session, email: str | None = None):
    repo = UserRepository(session)
    return await repo.create(
        email=email or f"{uuid.uuid4().hex[:12]}@example.com",
        display_name="Test User",
        password_hash="argon2id$placeholder-not-a-real-hash",
        status=UserStatus.ACTIVE,
    )


class TestBaseRepositoryCrud:
    async def test_create_and_get_by_id(self, session) -> None:
        repo = UserRepository(session)
        user = await _make_user(session)
        assert user.id is not None, "UUID default must be applied at flush"

        fetched = await repo.get_by_id(user.id)
        assert fetched is not None
        assert fetched.email == user.email

    async def test_get_by_id_returns_none_when_absent(self, session) -> None:
        """Absence is an OUTCOME, not an error — the caller decides what it means."""
        repo = UserRepository(session)
        assert await repo.get_by_id(uuid.uuid4()) is None

    async def test_exists_and_count(self, session) -> None:
        repo = UserRepository(session)
        user = await _make_user(session)
        assert await repo.exists(email=user.email) is True
        assert await repo.exists(email="nobody@example.com") is False
        assert await repo.count(filters={"email": user.email}) == 1

    async def test_update_rejects_unknown_field(self, session) -> None:
        """A typo must fail loudly.

        Silently ignoring an unknown attribute would report success while
        changing nothing — the caller has no way to detect that.
        """
        repo = UserRepository(session)
        user = await _make_user(session)
        with pytest.raises(RepositoryError):
            await repo.update(user, not_a_real_column="x")

    async def test_unknown_filter_field_raises(self, session) -> None:
        """Dropping an unknown filter would return every tenant's rows.

        That is the most dangerous possible response to a typo, so an unknown
        key raises rather than being ignored.
        """
        repo = UserRepository(session)
        with pytest.raises(RepositoryError):
            await repo.get_all(filters={"nonexistent": 1})


class TestSoftDelete:
    async def test_delete_is_soft_and_hides_row(self, session) -> None:
        """DATABASE_SCHEMA.md §12 — users are soft-deletable."""
        repo = UserRepository(session)
        user = await _make_user(session)

        await repo.delete(user)
        assert user.deleted_at is not None

        assert await repo.get_by_id(user.id) is None, "default query must exclude deleted"
        assert await repo.get_by_id(user.id, include_deleted=True) is not None

    async def test_restore_clears_deletion(self, session) -> None:
        repo = UserRepository(session)
        user = await _make_user(session)
        await repo.delete(user)
        await repo.restore(user)
        assert await repo.get_by_id(user.id) is not None

    async def test_immutable_model_has_no_soft_delete(self, session) -> None:
        """§12 forbids soft delete on `security_checks`.

        The ENFORCEMENT is the absent column, not a runtime check: there is
        nothing to set, so the capability cannot be reached.
        """
        repo = SecurityCheckRepository(session)
        assert repo._supports_soft_delete is False
        with pytest.raises(RepositoryError):
            await repo.restore(object())  # type: ignore[arg-type]


class TestConstraintTranslation:
    async def test_unique_violation_becomes_resource_conflict(self, session) -> None:
        """A driver exception must never escape the repository layer.

        `psycopg.errors.UniqueViolation` carries the constraint name, table,
        column, and often the offending value — all of which are internal.
        """
        email = f"dup-{uuid.uuid4().hex[:8]}@example.com"
        await _make_user(session, email)

        with pytest.raises(ResourceConflictError) as exc:
            await _make_user(session, email)

        assert exc.value.status_code == 409
        # The constraint name is available INTERNALLY for diagnosis...
        assert "constraint" in (exc.value.details or {})
        # ...and the client-facing message does not contain it.
        assert "uq_" not in exc.value.message


class TestPaginationAgainstDatabase:
    async def test_traversal_covers_every_row_exactly_once(self, session) -> None:
        """The core guarantee: no row skipped, no row duplicated.

        This is what offset pagination cannot promise on an append-only table,
        and it is the reason ADR-016 rejects it.
        """
        users = UserRepository(session)
        projects = ProjectRepository(session)
        owner = await _make_user(session)

        created = []
        for i in range(12):
            created.append(
                await projects.create(
                    owner_id=owner.id,
                    name=f"Project {i:02d}",
                    slug=f"project-{uuid.uuid4().hex[:10]}",
                    status=ProjectStatus.ACTIVE,
                )
            )
        await session.flush()

        seen: list[uuid.UUID] = []
        cursor = None
        for _ in range(10):  # bounded, so a broken cursor cannot loop forever
            page = await projects.list_for_owner(owner.id, cursor=cursor, limit=5)
            seen.extend(p.id for p in page.items)
            assert len(page.items) <= 5, "data must never exceed limit (§6.3)"
            if not page.has_more:
                assert page.next_cursor is None, "next_cursor and has_more must agree (§6.3)"
                break
            assert page.next_cursor is not None
            cursor = page.next_cursor

        assert len(seen) == len(created), "every row exactly once"
        assert len(set(seen)) == len(seen), "no duplicates across pages"
        assert set(seen) == {p.id for p in created}
        assert users is not None

    async def test_include_total_is_opt_in(self, session) -> None:
        """§9.1 — `total_count` is null unless requested, because the count is
        a second aggregate over the whole filtered set."""
        projects = ProjectRepository(session)
        owner = await _make_user(session)
        await projects.create(
            owner_id=owner.id,
            name="P",
            slug=f"p-{uuid.uuid4().hex[:8]}",
            status=ProjectStatus.ACTIVE,
        )
        await session.flush()

        assert (await projects.list_for_owner(owner.id)).total_count is None
        assert (await projects.list_for_owner(owner.id, include_total=True)).total_count == 1

    async def test_empty_collection_is_valid(self, session) -> None:
        """§6.4 — an empty result is a successful query, not a 404."""
        projects = ProjectRepository(session)
        page = await projects.list_for_owner(uuid.uuid4())
        assert page.items == []
        assert page.has_more is False
        assert page.next_cursor is None


class TestOwnershipScoping:
    async def test_get_owned_denies_other_owner(self, session) -> None:
        """AUTHORIZATION.md §5.4 — ownership is a predicate, not a post-filter.

        §8.2 requires "not yours" and "does not exist" to be indistinguishable,
        which `None` for both is what makes possible.
        """
        projects = ProjectRepository(session)
        owner = await _make_user(session)
        intruder = await _make_user(session)

        project = await projects.create(
            owner_id=owner.id,
            name="Secret",
            slug=f"s-{uuid.uuid4().hex[:8]}",
            status=ProjectStatus.ACTIVE,
        )
        await session.flush()

        assert await projects.get_owned(project.id, owner.id) is not None
        assert await projects.get_owned(project.id, intruder.id) is None


class TestSecurityCheckRepository:
    async def test_upsert_is_idempotent(self, session) -> None:
        """Part 6's requirement, at the repository level."""
        repo = SecurityCheckRepository(session)
        rule_id = f"TST-{uuid.uuid4().hex[:6].upper()}"
        payload = dict(
            name="Test Rule",
            slug=f"test-rule-{uuid.uuid4().hex[:8]}",
            category=RuleCategory.HTTP_SECURITY_HEADERS,
            severity=Severity.MEDIUM,
            scanner_module="test_scanner",
            status=RuleStatus.DRAFT,
        )

        first, created = await repo.upsert_by_rule_id(rule_id, **payload)
        assert created is True

        second, created_again = await repo.upsert_by_rule_id(rule_id, **payload)
        assert created_again is False
        assert second.id == first.id, "the primary key must survive an upsert"

    async def test_list_executable_excludes_draft(self, session) -> None:
        """security_checks.md §7 — only Production rules execute.

        A draft rule running in production ships findings from detection logic
        that was never validated.
        """
        repo = SecurityCheckRepository(session)
        draft_id = f"DRF-{uuid.uuid4().hex[:6].upper()}"
        await repo.create(
            rule_id=draft_id,
            name="Draft Rule",
            slug=f"draft-{uuid.uuid4().hex[:8]}",
            category=RuleCategory.DNS,
            severity=Severity.LOW,
            scanner_module="test_scanner",
            status=RuleStatus.DRAFT,
            is_enabled=True,
        )
        await session.flush()

        executable = await repo.list_executable()
        assert draft_id not in {rule.rule_id for rule in executable}
