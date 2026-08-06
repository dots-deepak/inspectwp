"""Tests for `/admin` — users.md §10, knowledge_base.md §10.

WHAT THESE TESTS ARE FOR. Administrator endpoints fail in two directions, and both
are quiet:

  * TOO MUCH ACCESS. `users.md` §494 limits administrator capability to account
    lifecycle — it "does not include reading a customer's projects, websites,
    findings, or reports". A route that leaked one would look like a feature.
  * TOO LITTLE PROTECTION. Self-demotion leaves a platform with no administrator;
    a published article that can still be edited makes the `immutable` cache
    directive a lie; a `reviewed_by` nobody validates turns a two-person rule into
    a form field.

Each of those has a test below, because none of them shows up in a happy path.
"""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio

from app.models.enums import UserRole

pytestmark = pytest.mark.requires_db

PASSWORD = "correct horse battery staple"


def _register(client, prefix: str = "admin") -> str:
    address = f"{prefix}-{uuid.uuid4().hex[:12]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": PASSWORD,
            "display_name": "Admin Tester",
            "accepted_terms": True,
        },
    )
    assert response.status_code == 201, response.text
    return address


def _headers(client, address: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": address, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _make_admin(session, prefix: str) -> str:
    """Create an ACTIVE administrator directly, and return the address.

    BUILT THROUGH THE SESSION, NOT THROUGH THE API, for two reasons. There is no
    administrator to authorise the call in the first place — the platform has to
    start with one — and `PATCH /admin/users/{id}` is itself under test here, so
    using it to set up every case would make the whole file depend on one endpoint
    being right.

    NO CLIENT CALLS HAPPEN IN HERE. The sync `TestClient` cannot be driven from
    inside an async fixture on the same event loop, so registration is done with the
    repositories and the sync test logs in afterwards.
    """
    from app.core.security import hash_password
    from app.models.enums import UserStatus
    from app.repositories.profile import ProfileRepository
    from app.repositories.user import UserRepository

    address = f"{prefix}-{uuid.uuid4().hex[:12]}@example.com"
    user = await UserRepository(session).create(
        email=address,
        display_name="Root",
        password_hash=hash_password(PASSWORD),
        status=UserStatus.ACTIVE,
    )
    user.role = UserRole.ADMINISTRATOR
    await ProfileRepository(session).create(user_id=user.id, display_name="Root")
    await session.flush()
    return address


@pytest_asyncio.fixture
async def admin_address(session) -> str:
    return await _make_admin(session, "root")


@pytest_asyncio.fixture
async def reviewer_address(session) -> str:
    """A SECOND administrator, because §717 requires the reviewer to differ from
    the publisher and one account cannot satisfy that."""
    return await _make_admin(session, "reviewer")


@pytest.fixture
def admin(client, admin_address):
    """The administrator, signed in. Sync, so it can drive the TestClient."""
    return {"address": admin_address, "headers": _headers(client, admin_address)}


# ── Authorization ─────────────────────────────────────────────────────


class TestAuthorization:
    def test_an_ordinary_user_is_refused_everywhere(self, client) -> None:
        """One test over every route, because a single unguarded one is the whole
        vulnerability — and a new route is easy to add without its dependency."""
        address = _register(client)
        headers = _headers(client, address)
        target = str(uuid.uuid4())

        refused = [
            client.get("/api/v1/admin/users", headers=headers),
            client.get(f"/api/v1/admin/users/{target}", headers=headers),
            client.patch(
                f"/api/v1/admin/users/{target}",
                headers=headers,
                json={"role": "premium_user", "note": "x"},
            ),
            client.post(
                f"/api/v1/admin/users/{target}/suspend",
                headers=headers,
                json={"reason": "x", "note": "x"},
            ),
            client.post(
                f"/api/v1/admin/users/{target}/reinstate", headers=headers, json={"note": "x"}
            ),
            client.patch(
                "/api/v1/admin/security-checks/HDR-001",
                headers=headers,
                json={"enabled": False, "note": "x"},
            ),
            client.post("/api/v1/admin/knowledge-base", headers=headers, json={}),
            client.patch("/api/v1/admin/knowledge-base/KB-HDR-001", headers=headers, json={}),
            client.post(
                "/api/v1/admin/knowledge-base/KB-HDR-001/publish", headers=headers, json={}
            ),
            client.post(
                "/api/v1/admin/knowledge-base/KB-HDR-001/deprecate", headers=headers, json={}
            ),
        ]

        assert len(refused) == 10, "every admin route must be covered here"
        for response in refused:
            assert response.status_code == 403, response.request.url

    def test_an_anonymous_caller_is_refused(self, client) -> None:
        assert client.get("/api/v1/admin/users").status_code == 401

    def test_an_administrator_is_admitted(self, client, admin) -> None:
        assert client.get("/api/v1/admin/users", headers=admin["headers"]).status_code == 200


# ── Listing accounts — §10.1 ──────────────────────────────────────────


class TestListUsers:
    def test_returns_the_administrator_representation(self, client, admin) -> None:
        _register(client)
        body = client.get("/api/v1/admin/users", headers=admin["headers"]).json()

        assert body["data"]
        row = body["data"][0]
        for field in (
            "user_id",
            "email",
            "role",
            "status",
            "email_verified",
            "login_count",
            "project_count",
            "website_count",
            "created_at",
        ):
            assert field in row, field

    def test_no_tenant_data_is_reachable(self, client, admin) -> None:
        """§494 — administrator capability is account lifecycle ONLY.

        COUNTS ARE PERMITTED; CONTENTS ARE NOT. §10.1 adds `project_count` and
        `website_count` and stops there.
        """
        body = client.get("/api/v1/admin/users", headers=admin["headers"]).text
        for leaked in (
            "project_name",
            "website_name",
            "primary_url",
            "normalized_domain",
            "finding_id",
            "scan_id",
            "security_score",
        ):
            assert leaked not in body, leaked

    def test_no_credential_material_is_exposed(self, client, admin) -> None:
        body = client.get("/api/v1/admin/users", headers=admin["headers"]).text
        for leaked in ("password", "token_hash", "hash"):
            assert leaked not in body, leaked

    def test_the_response_is_never_cached(self, client, admin) -> None:
        """It carries other people's email addresses."""
        response = client.get("/api/v1/admin/users", headers=admin["headers"])
        assert response.headers["cache-control"] == "no-store"

    def test_it_is_cursor_paginated(self, client, admin) -> None:
        body = client.get("/api/v1/admin/users?limit=1", headers=admin["headers"]).json()
        assert body["pagination"]["limit"] == 1
        assert "has_more" in body["pagination"]
        assert "next_cursor" in body["pagination"]

    def test_status_filters_server_side(self, client, admin) -> None:
        """A client-side filter over one page would report "3 suspended" when it
        means "3 on this page"."""
        body = client.get(
            "/api/v1/admin/users?status=active&limit=50", headers=admin["headers"]
        ).json()
        assert all(row["status"] == "active" for row in body["data"])


# ── Reading one account — §10.2 ───────────────────────────────────────


class TestGetUser:
    def test_returns_one_account(self, client, admin) -> None:
        address = _register(client)
        listing = client.get("/api/v1/admin/users?limit=100", headers=admin["headers"]).json()
        target = next(row for row in listing["data"] if row["email"] == address)

        response = client.get(f"/api/v1/admin/users/{target['user_id']}", headers=admin["headers"])
        assert response.status_code == 200
        assert response.json()["email"] == address

    def test_an_unknown_id_is_a_404(self, client, admin) -> None:
        response = client.get(f"/api/v1/admin/users/{uuid.uuid4()}", headers=admin["headers"])
        assert response.status_code == 404


# ── Changing role and status — §10.3 ──────────────────────────────────


def _find(client, admin, address: str) -> str:
    listing = client.get("/api/v1/admin/users?limit=100", headers=admin["headers"]).json()
    return next(row["user_id"] for row in listing["data"] if row["email"] == address)


class TestUpdateUser:
    def test_changes_a_role(self, client, admin) -> None:
        address = _register(client)
        user_id = _find(client, admin, address)

        response = client.patch(
            f"/api/v1/admin/users/{user_id}",
            headers=admin["headers"],
            json={"role": "premium_user", "note": "Manual upgrade pending billing"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["role"] == "premium_user"

    def test_a_note_is_required(self, client, admin) -> None:
        """§10.3 requires it when granting `administrator`; it is required on every
        patch, which is stricter and covers that. An audit row saying "role changed
        at 02:14" answers nothing six months later."""
        address = _register(client)
        user_id = _find(client, admin, address)

        response = client.patch(
            f"/api/v1/admin/users/{user_id}",
            headers=admin["headers"],
            json={"role": "premium_user"},
        )
        assert response.status_code == 422

    def test_a_patch_that_changes_nothing_is_refused(self, client, admin) -> None:
        """Answering 200 would write an audit entry for an event that did not
        happen."""
        address = _register(client)
        user_id = _find(client, admin, address)

        response = client.patch(
            f"/api/v1/admin/users/{user_id}",
            headers=admin["headers"],
            json={"note": "just a note"},
        )
        assert response.status_code == 422

    def test_an_administrator_cannot_change_their_own_role(self, client, admin) -> None:
        """§10.3 — "This prevents the platform from being left with no administrator
        through a single mistaken request." """
        own_id = _find(client, admin, admin["address"])

        response = client.patch(
            f"/api/v1/admin/users/{own_id}",
            headers=admin["headers"],
            json={"role": "free_user", "note": "oops"},
        )
        assert response.status_code == 409, response.text

    def test_an_administrator_cannot_suspend_themselves(self, client, admin) -> None:
        own_id = _find(client, admin, admin["address"])

        response = client.patch(
            f"/api/v1/admin/users/{own_id}",
            headers=admin["headers"],
            json={"status": "suspended", "note": "oops"},
        )
        assert response.status_code == 409, response.text

    def test_an_invalid_status_is_rejected(self, client, admin) -> None:
        """§10.3's table admits `active` and `suspended` only. `deleted` belongs to
        account closure, and `pending_verification` is reached by registering."""
        address = _register(client)
        user_id = _find(client, admin, address)

        response = client.patch(
            f"/api/v1/admin/users/{user_id}",
            headers=admin["headers"],
            json={"status": "deleted", "note": "x"},
        )
        assert response.status_code == 422


# ── Suspend and reinstate — §10.4 ─────────────────────────────────────


class TestSuspendAndReinstate:
    def test_suspension_ends_the_users_sessions_immediately(self, client, admin) -> None:
        """§10.4's second effect, and the one that is easy to half-implement.

        Revoking refresh families alone stops the user RENEWING; the access token
        already in their hands keeps working for up to fifteen minutes. A suspension
        that leaves the suspended user working for another quarter of an hour is not
        a suspension.
        """
        address = _register(client)
        victim = _headers(client, address)
        user_id = _find(client, admin, address)

        assert client.get("/api/v1/auth/sessions", headers=victim).status_code == 200

        response = client.post(
            f"/api/v1/admin/users/{user_id}/suspend",
            headers=admin["headers"],
            json={"reason": "terms_violation", "note": "Scanning domains without ownership"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "suspended"

        assert client.get("/api/v1/auth/sessions", headers=victim).status_code == 401

    def test_a_suspended_user_cannot_sign_in(self, client, admin) -> None:
        address = _register(client)
        _headers(client, address)
        user_id = _find(client, admin, address)

        client.post(
            f"/api/v1/admin/users/{user_id}/suspend",
            headers=admin["headers"],
            json={"reason": "terms_violation", "note": "x"},
        )
        login = client.post("/api/v1/auth/login", json={"email": address, "password": PASSWORD})
        assert login.status_code in (401, 403), login.text

    def test_an_administrator_cannot_suspend_themselves(self, client, admin) -> None:
        own_id = _find(client, admin, admin["address"])
        response = client.post(
            f"/api/v1/admin/users/{own_id}/suspend",
            headers=admin["headers"],
            json={"reason": "x", "note": "x"},
        )
        assert response.status_code == 409

    def test_reinstatement_restores_active(self, client, admin) -> None:
        address = _register(client)
        user_id = _find(client, admin, address)
        client.post(
            f"/api/v1/admin/users/{user_id}/suspend",
            headers=admin["headers"],
            json={"reason": "x", "note": "x"},
        )

        response = client.post(
            f"/api/v1/admin/users/{user_id}/reinstate",
            headers=admin["headers"],
            json={"note": "Resolved with the customer"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "active"
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": address, "password": PASSWORD}
            ).status_code
            == 200
        )

    def test_reinstating_an_active_account_is_a_409(self, client, admin) -> None:
        address = _register(client)
        user_id = _find(client, admin, address)
        response = client.post(
            f"/api/v1/admin/users/{user_id}/reinstate",
            headers=admin["headers"],
            json={"note": "x"},
        )
        assert response.status_code == 409

    def test_a_reason_and_note_are_both_required(self, client, admin) -> None:
        address = _register(client)
        user_id = _find(client, admin, address)
        response = client.post(
            f"/api/v1/admin/users/{user_id}/suspend",
            headers=admin["headers"],
            json={"reason": "terms_violation"},
        )
        assert response.status_code == 422


# ── Rule administration — knowledge_base.md §10.1 ─────────────────────


class TestRuleAdministration:
    def test_disables_a_rule(self, client, admin) -> None:
        response = client.patch(
            "/api/v1/admin/security-checks/HDR-001",
            headers=admin["headers"],
            json={"enabled": False, "note": "Elevated false positives on CDN-fronted sites"},
        )
        assert response.status_code == 200, response.text

        # The public catalog must agree — it derives `enabled` from the same columns.
        check = client.get("/api/v1/security-checks/HDR-001").json()
        assert check["enabled"] is False

        # Restore, so the rest of the suite sees the rule as shipped.
        client.patch(
            "/api/v1/admin/security-checks/HDR-001",
            headers=admin["headers"],
            json={"enabled": True, "note": "Restored"},
        )

    def test_a_note_is_required(self, client, admin) -> None:
        """§10.1 makes it required, and the audit event is the reason."""
        response = client.patch(
            "/api/v1/admin/security-checks/HDR-001",
            headers=admin["headers"],
            json={"enabled": False},
        )
        assert response.status_code == 422

    def test_a_patch_that_changes_nothing_is_refused(self, client, admin) -> None:
        response = client.patch(
            "/api/v1/admin/security-checks/HDR-001",
            headers=admin["headers"],
            json={"note": "x"},
        )
        assert response.status_code == 422

    def test_an_unknown_rule_is_a_404(self, client, admin) -> None:
        response = client.patch(
            "/api/v1/admin/security-checks/NOPE-999",
            headers=admin["headers"],
            json={"enabled": False, "note": "x"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "security_check_not_found"

    def test_there_is_no_create_or_delete(self, client, admin) -> None:
        """§640: `manifest.yaml` is the source of truth and rules are registered by
        the Rule Registry, so "a rule created through the API would have no
        detector". §643: rules are never physically deleted — "The API offers no
        delete method, so that constraint cannot be violated."
        """
        assert client.post(
            "/api/v1/admin/security-checks", headers=admin["headers"], json={}
        ).status_code in (404, 405)
        assert client.delete(
            "/api/v1/admin/security-checks/HDR-001", headers=admin["headers"]
        ).status_code in (404, 405)


# ── Article authoring — knowledge_base.md §10.2–§10.4 ─────────────────


def _draft(client, admin, rule_id: str = "HDR-002", version: str = "9.0.0") -> dict:
    response = client.post(
        "/api/v1/admin/knowledge-base",
        headers=admin["headers"],
        json={
            "rule_id": rule_id,
            "version": version,
            "title": "A draft article for testing",
            "summary": "What it is, in one line.",
            "technical_explanation": "The longer explanation.",
            "remediation": "1. Do the thing.\n\n2. Then the other thing.",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


class TestArticleAuthoring:
    def test_creates_a_draft(self, client, admin) -> None:
        body = _draft(client, admin)
        assert body["status"] == "draft"
        assert body["resource_id"] == "KB-HDR-002"

    def test_a_draft_is_invisible_to_the_public(self, client, admin) -> None:
        """§68: "Draft security guidance is unreviewed. Publishing it early would
        put unverified remediation advice in front of users." """
        _draft(client, admin, version="9.0.1")
        public = client.get("/api/v1/knowledge-base").json()
        assert not any(row["version"] == "9.0.1" for row in public)

    def test_status_cannot_be_supplied_at_creation(self, client, admin) -> None:
        """A caller who could post `status: published` would bypass review."""
        response = client.post(
            "/api/v1/admin/knowledge-base",
            headers=admin["headers"],
            json={
                "rule_id": "HDR-002",
                "version": "9.1.0",
                "title": "t",
                "summary": "s",
                "technical_explanation": "e",
                "remediation": "r",
                "status": "published",
            },
        )
        assert response.status_code == 422

    def test_a_duplicate_version_is_a_409(self, client, admin) -> None:
        _draft(client, admin, version="9.2.0")
        response = client.post(
            "/api/v1/admin/knowledge-base",
            headers=admin["headers"],
            json={
                "rule_id": "HDR-002",
                "version": "9.2.0",
                "title": "t",
                "summary": "s",
                "technical_explanation": "e",
                "remediation": "r",
            },
        )
        assert response.status_code == 409

    def test_an_unknown_rule_is_a_404(self, client, admin) -> None:
        response = client.post(
            "/api/v1/admin/knowledge-base",
            headers=admin["headers"],
            json={
                "rule_id": "NOPE-999",
                "version": "1.0.0",
                "title": "t",
                "summary": "s",
                "technical_explanation": "e",
                "remediation": "r",
            },
        )
        assert response.status_code == 404

    def test_updates_a_draft(self, client, admin) -> None:
        _draft(client, admin, version="9.3.0")
        response = client.patch(
            "/api/v1/admin/knowledge-base/KB-HDR-002?version=9.3.0",
            headers=admin["headers"],
            json={"title": "A revised title"},
        )
        assert response.status_code == 200, response.text

    def test_a_published_version_cannot_be_edited(self, client, admin) -> None:
        """§10.3 — THE TEST THAT KEEPS THE `immutable` CACHE HEADER HONEST.

        `GET /knowledge-base/{kb_id}/versions/{version}` really does serve
        `Cache-Control: public, max-age=86400, immutable`. If a published version
        could be edited, that header would be a lie for every cache that honoured
        it, and a reader could hold a stale remediation for a day with no way to
        learn it had changed.
        """
        response = client.patch(
            "/api/v1/admin/knowledge-base/KB-HDR-001",
            headers=admin["headers"],
            json={"title": "Trying to edit a published article"},
        )
        assert response.status_code == 409, response.text
        # The message must name the way forward, not just refuse.
        assert "new version" in response.json()["error"]["message"].lower()


# ── Publishing — §10.3 ────────────────────────────────────────────────


class TestPublishing:
    def test_the_reviewer_must_differ_from_the_publisher(self, client, admin) -> None:
        """§717 — "Security guidance is exactly the kind of content where a second
        reader catches an error that would otherwise reach every customer, and
        requiring a distinct reviewer enforces that rather than trusting it." """
        _draft(client, admin, version="9.4.0")
        own_id = _find(client, admin, admin["address"])

        response = client.post(
            "/api/v1/admin/knowledge-base/KB-HDR-002/publish?version=9.4.0",
            headers=admin["headers"],
            json={
                "change_type": "minor",
                "change_summary": "Tightened the wording.",
                "reviewed_by": own_id,
            },
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["details"]["fields"][0]["field"] == "reviewed_by"

    def test_the_reviewer_must_be_a_real_administrator(self, client, admin) -> None:
        """A `reviewed_by` pointing at a random UUID satisfies "differs from the
        publisher" while providing no review at all — the control failing quietly,
        which is the worst way for a control to fail."""
        _draft(client, admin, version="9.5.0")

        response = client.post(
            "/api/v1/admin/knowledge-base/KB-HDR-002/publish?version=9.5.0",
            headers=admin["headers"],
            json={
                "change_type": "minor",
                "change_summary": "x",
                "reviewed_by": str(uuid.uuid4()),
            },
        )
        assert response.status_code == 422, response.text

    def test_an_ordinary_user_cannot_be_the_reviewer(self, client, admin) -> None:
        _draft(client, admin, version="9.6.0")
        address = _register(client)
        ordinary_id = _find(client, admin, address)

        response = client.post(
            "/api/v1/admin/knowledge-base/KB-HDR-002/publish?version=9.6.0",
            headers=admin["headers"],
            json={"change_type": "minor", "change_summary": "x", "reviewed_by": ordinary_id},
        )
        assert response.status_code == 422, response.text

    def test_change_summary_is_required(self, client, admin) -> None:
        """§559 makes it the thing a reader on an old version actually needs."""
        _draft(client, admin, version="9.7.0")
        response = client.post(
            "/api/v1/admin/knowledge-base/KB-HDR-002/publish?version=9.7.0",
            headers=admin["headers"],
            json={"change_type": "minor", "reviewed_by": str(uuid.uuid4())},
        )
        assert response.status_code == 422

    def test_publishing_makes_it_visible_and_records_the_metadata(
        self, client, admin, reviewer_address
    ) -> None:
        """The whole §10.3 effect list, end to end."""
        reviewer_id = _find(client, admin, reviewer_address)

        _draft(client, admin, version="9.8.0")
        response = client.post(
            "/api/v1/admin/knowledge-base/KB-HDR-002/publish?version=9.8.0",
            headers=admin["headers"],
            json={
                "change_type": "minor",
                "change_summary": "Added WP Engine hosting guidance.",
                "reviewed_by": reviewer_id,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "published"

        # `change_summary` was `null` on every version row until this endpoint
        # existed — §559's whole point was that a reader could not tell a rewording
        # from a substantive change.
        versions = client.get("/api/v1/knowledge-base/KB-HDR-002/versions").json()
        published = next(row for row in versions["data"] if row["version"] == "9.8.0")
        assert published["change_type"] == "minor"
        assert published["change_summary"] == "Added WP Engine hosting guidance."
        assert published["is_current_version"] is True

    def test_publishing_deprecates_the_previous_version(
        self, client, admin, reviewer_address
    ) -> None:
        """§10.3 lists both as effects of ONE call. Split across two commits, a
        failure between them leaves two published versions of one article."""
        reviewer_id = _find(client, admin, reviewer_address)

        before = client.get("/api/v1/knowledge-base/KB-HDR-003").json()["version"]

        _draft(client, admin, rule_id="HDR-003", version="9.9.0")
        client.post(
            "/api/v1/admin/knowledge-base/KB-HDR-003/publish?version=9.9.0",
            headers=admin["headers"],
            json={"change_type": "major", "change_summary": "Revised.", "reviewed_by": reviewer_id},
        )

        versions = client.get("/api/v1/knowledge-base/KB-HDR-003/versions").json()
        current = [row for row in versions["data"] if row["is_current_version"]]
        assert len(current) == 1, "two published versions of one article"
        assert current[0]["version"] == "9.9.0"

        superseded = next(row for row in versions["data"] if row["version"] == before)
        assert superseded["status"] == "deprecated"

        # And it is STILL RETRIEVABLE — every historical finding cites a version.
        assert client.get(f"/api/v1/knowledge-base/KB-HDR-003/versions/{before}").status_code == 200


# ── Deprecation — §10.4 ───────────────────────────────────────────────


class TestDeprecation:
    def test_a_deprecated_version_remains_retrievable(self, client, admin) -> None:
        """§10.4, citing `relationships.md` §15: older versions must "remain
        available for historical findings". A report citing one must not break."""
        response = client.post(
            "/api/v1/admin/knowledge-base/KB-DNS-001/deprecate",
            headers=admin["headers"],
            json={"version": "1.0.0", "reason": "Superseded by clearer guidance."},
        )
        assert response.status_code == 200, response.text

        assert client.get("/api/v1/knowledge-base/KB-DNS-001/versions/1.0.0").status_code == 200

    def test_deprecating_twice_is_a_409(self, client, admin) -> None:
        client.post(
            "/api/v1/admin/knowledge-base/KB-SRV-002/deprecate",
            headers=admin["headers"],
            json={"version": "1.0.0", "reason": "x"},
        )
        response = client.post(
            "/api/v1/admin/knowledge-base/KB-SRV-002/deprecate",
            headers=admin["headers"],
            json={"version": "1.0.0", "reason": "x"},
        )
        assert response.status_code == 409

    def test_an_unknown_article_is_a_404(self, client, admin) -> None:
        response = client.post(
            "/api/v1/admin/knowledge-base/KB-NOPE-999/deprecate",
            headers=admin["headers"],
            json={"version": "1.0.0", "reason": "x"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "knowledge_base_not_found"

    def test_an_unknown_version_is_distinguished(self, client, admin) -> None:
        response = client.post(
            "/api/v1/admin/knowledge-base/KB-DNS-001/deprecate",
            headers=admin["headers"],
            json={"version": "42.0.0", "reason": "x"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "knowledge_base_version_not_found"
