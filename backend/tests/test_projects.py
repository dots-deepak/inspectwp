"""Projects module tests — Step 6.

WHAT THESE PROTECT
    The Step 6 brief names nine cases: create, update, delete, archive,
    restore, duplicate name, unauthorized access, search, pagination. Each is
    covered, plus the assertions docs/04_API/projects.md §16 calls for that are
    reachable without the Websites module.

    The one that matters most is ownership isolation. §16: "Another user's
    project returns 404, not 403." A 403 would confirm the project exists and
    turn UUID identifiers into an enumeration oracle — so the test asserts the
    STATUS CODE, not merely that access was denied.
"""

from __future__ import annotations

import uuid

import pytest

from app.utils.slug import RESERVED_SLUGS, slugify, unique_slug

GOOD_PASSWORD = "correct-horse-battery-staple-7"


def _register_and_login(client, email: str | None = None) -> dict[str, str]:
    """Create a user and return an auth header.

    Each test gets its own user, so per-owner uniqueness rules are exercised
    in isolation and one test's project names cannot collide with another's.
    """
    address = email or f"proj-{uuid.uuid4().hex[:12]}@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Project Tester",
            "accepted_terms": True,
        },
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _create(client, headers, name: str, description: str | None = None):
    payload: dict[str, object] = {"project_name": name}
    if description is not None:
        payload["description"] = description
    return client.post("/api/v1/projects", json=payload, headers=headers)


# ── Pure unit tests: slug generation ──────────────────────────────────


class TestSlugGeneration:
    """§7.1 and §16's slug assertions. No database needed."""

    def test_normalizes_diacritics_punctuation_and_case(self) -> None:
        """§16 — "Diacritics, punctuation, and case are normalized correctly"."""
        assert slugify("Client A — Marketing & E-Commerce") == "client-a-marketing-e-commerce"
        assert slugify("Café Münchén") == "cafe-munchen"
        assert slugify("  Leading and Trailing  ") == "leading-and-trailing"

    def test_collision_yields_numeric_suffix(self) -> None:
        """§16 — "A second `Client A` yields `client-a-2`"."""
        assert unique_slug("Client A", set()) == "client-a"
        assert unique_slug("Client A", {"client-a"}) == "client-a-2"
        assert unique_slug("Client A", {"client-a", "client-a-2"}) == "client-a-3"

    def test_reserved_slug_gets_a_suffix(self) -> None:
        """§16 — "A project named 'Settings' does not receive slug `settings`".

        §7.2: reservation protects future path segments. If `/projects/settings`
        ever becomes a route, a project slugged `settings` makes it ambiguous.
        """
        assert unique_slug("Settings", set()) == "settings-2"
        for reserved in RESERVED_SLUGS:
            assert unique_slug(reserved, set()) != reserved

    def test_unsluggable_name_falls_back(self) -> None:
        """A name of only non-Latin characters or punctuation still needs a slug.

        An empty slug is not a slug, and the project must be creatable — a user
        naming a project `日本語` should not receive a validation error about a
        field they never supplied.
        """
        assert unique_slug("日本語", set()) == "project"
        assert unique_slug("!!!", set()) == "project"

    def test_truncates_at_a_hyphen_boundary(self) -> None:
        result = unique_slug("word " * 60, set())
        assert len(result) <= 100
        assert not result.endswith("-")


# ── API integration ───────────────────────────────────────────────────


@pytest.mark.requires_db
class TestCreateProject:
    def test_creates_with_derived_slug(self, client) -> None:
        headers = _register_and_login(client)
        response = _create(client, headers, "Client A", "Marketing properties")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["project_name"] == "Client A"
        assert body["slug"] == "client-a", "slug is derived server-side — §6.1"
        assert body["status"] == "active"
        assert body["archived_at"] is None
        assert body["website_count"] == 0, "§6.2 — a project is created empty"

    def test_sets_location_and_etag(self, client) -> None:
        headers = _register_and_login(client)
        response = _create(client, headers, "Client A")
        assert response.headers["Location"].endswith(response.json()["project_id"])
        assert response.headers["ETag"].startswith('W/"')

    def test_duplicate_name_returns_409(self, client) -> None:
        """A Step 6 required case, and §16's first assertion."""
        headers = _register_and_login(client)
        assert _create(client, headers, "Client A").status_code == 201

        response = _create(client, headers, "Client A")
        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "project_name_taken"
        # §6.4 — "Naming the existing project lets the frontend offer to open
        # it instead of leaving the user to search."
        assert "existing_project_id" in error["details"]

    def test_duplicate_name_is_case_insensitive(self, client) -> None:
        headers = _register_and_login(client)
        _create(client, headers, "Client A")
        assert _create(client, headers, "CLIENT A").status_code == 409

    def test_different_users_may_share_a_name(self, client) -> None:
        """§16 — "Two users may hold the same project name".

        §6.3: uniqueness is scoped to the owner. A global constraint would let
        one user's choice of "Client A" block everyone else's.
        """
        alice = _register_and_login(client)
        bob = _register_and_login(client)

        assert _create(client, alice, "Client A").status_code == 201
        assert _create(client, bob, "Client A").status_code == 201

    def test_slug_collision_across_own_projects(self, client) -> None:
        """Two differently-named projects can still slugify identically."""
        headers = _register_and_login(client)
        first = _create(client, headers, "Client A")
        second = _create(client, headers, "Client  A!")

        assert first.json()["slug"] == "client-a"
        assert second.json()["slug"] == "client-a-2"

    def test_rejects_empty_and_whitespace_name(self, client) -> None:
        headers = _register_and_login(client)
        assert _create(client, headers, "").status_code == 422
        assert _create(client, headers, "   ").status_code == 422

    def test_rejects_html(self, client) -> None:
        """§6.3 — `html_not_allowed` in name or description."""
        headers = _register_and_login(client)
        assert _create(client, headers, "<script>alert(1)</script>").status_code == 422
        assert _create(client, headers, "Ok", "<b>bold</b>").status_code == 422

    def test_rejects_client_supplied_slug(self, client) -> None:
        """§6.1 — `slug` is not accepted on create.

        Allowing it "would create a second uniqueness dimension to reconcile
        and would let a client construct slugs that collide with future
        reserved paths".
        """
        headers = _register_and_login(client)
        response = client.post(
            "/api/v1/projects",
            json={"project_name": "Client A", "slug": "admin"},
            headers=headers,
        )
        assert response.status_code == 422

    def test_name_is_trimmed(self, client) -> None:
        headers = _register_and_login(client)
        assert _create(client, headers, "  Client A  ").json()["project_name"] == "Client A"


@pytest.mark.requires_db
class TestListAndSearch:
    def _seed(self, client, headers) -> None:
        _create(client, headers, "Client Alpha", "Marketing site")
        _create(client, headers, "Client Beta", "Store and blog")
        _create(client, headers, "Internal Tools", None)

    def test_lists_only_own_projects(self, client) -> None:
        """§3.5 — filters narrow, they never widen. Ownership is a predicate."""
        alice = _register_and_login(client)
        bob = _register_and_login(client)
        _create(client, alice, "Alice Project")
        _create(client, bob, "Bob Project")

        names = {
            p["project_name"] for p in client.get("/api/v1/projects", headers=alice).json()["data"]
        }
        assert names == {"Alice Project"}

    def test_search_matches_name(self, client) -> None:
        headers = _register_and_login(client)
        self._seed(client, headers)

        body = client.get("/api/v1/projects?q=client", headers=headers).json()
        assert {p["project_name"] for p in body["data"]} == {"Client Alpha", "Client Beta"}

    def test_search_matches_description(self, client) -> None:
        """§8.2 — `/projects` searches `project_name` AND `description`."""
        headers = _register_and_login(client)
        self._seed(client, headers)

        body = client.get("/api/v1/projects?q=blog", headers=headers).json()
        assert {p["project_name"] for p in body["data"]} == {"Client Beta"}

    def test_search_is_case_insensitive(self, client) -> None:
        headers = _register_and_login(client)
        self._seed(client, headers)
        assert len(client.get("/api/v1/projects?q=CLIENT", headers=headers).json()["data"]) == 2

    def test_search_wildcards_are_literal(self, client) -> None:
        """§8.3 — "`%` and `_` are escaped and treated literally".

        Without escaping, `q=%` matches every row. A user searching for a
        literal percent sign would get their whole portfolio back.
        """
        headers = _register_and_login(client)
        self._seed(client, headers)

        # `a%` — two characters, so it clears the §8.3 minimum length.
        #
        # ESCAPED (correct): matches names containing the literal text "a%",
        # of which there are none.
        #
        # UNESCAPED (the bug): becomes `%a%%`, which matches any name
        # containing "a" — all three seeded projects.
        body = client.get("/api/v1/projects?q=a%25", headers=headers).json()
        assert body["data"] == [], "an unescaped % turned the search into a match-all"

        # The same for `_`, which unescaped matches any single character.
        underscore = client.get("/api/v1/projects?q=a_", headers=headers).json()
        assert underscore["data"] == [], "an unescaped _ matched a wildcard character"

    def test_search_below_minimum_length_rejected(self, client) -> None:
        """§8.3 — minimum 2 characters."""
        headers = _register_and_login(client)
        assert client.get("/api/v1/projects?q=a", headers=headers).status_code == 422

    def test_filter_by_status(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "To Archive").json()
        _create(client, headers, "Stays Active")

        client.post(f"/api/v1/projects/{created['project_id']}/archive", headers=headers)

        active = client.get("/api/v1/projects?status=active", headers=headers).json()
        assert {p["project_name"] for p in active["data"]} == {"Stays Active"}

    def test_archived_projects_are_listed_by_default(self, client) -> None:
        """§5.3 — THE DELIBERATE DEFAULT.

        "Hiding archived projects by default would make them undiscoverable —
        a user who archived a project and wants it back would have no way to
        find it through the API."
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "To Archive").json()
        client.post(f"/api/v1/projects/{created['project_id']}/archive", headers=headers)

        names = {
            p["project_name"]
            for p in client.get("/api/v1/projects", headers=headers).json()["data"]
        }
        assert "To Archive" in names

    def test_sorting_by_name(self, client) -> None:
        headers = _register_and_login(client)
        self._seed(client, headers)

        body = client.get("/api/v1/projects?sort=project_name", headers=headers).json()
        names = [p["project_name"] for p in body["data"]]
        assert names == sorted(names)

    def test_unsupported_sort_field_rejected(self, client) -> None:
        """§3.4 — strict rejection, and §3.2's allow-list.

        Silently ignoring an unknown sort would return an arbitrary order the
        client believes is sorted.
        """
        headers = _register_and_login(client)
        response = client.get("/api/v1/projects?sort=password_hash", headers=headers)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "unsupported_filter"

    def test_pagination_covers_every_row_once(self, client) -> None:
        """A Step 6 required case, and the core keyset guarantee."""
        headers = _register_and_login(client)
        for i in range(12):
            _create(client, headers, f"Project {i:02d}")

        seen: list[str] = []
        cursor = None
        for _ in range(10):
            url = "/api/v1/projects?limit=5" + (f"&cursor={cursor}" if cursor else "")
            page = client.get(url, headers=headers).json()
            seen.extend(p["project_id"] for p in page["data"])
            assert len(page["data"]) <= 5
            if not page["pagination"]["has_more"]:
                assert page["pagination"]["next_cursor"] is None
                break
            cursor = page["pagination"]["next_cursor"]

        assert len(seen) == 12
        assert len(set(seen)) == 12, "no duplicates across pages"

    def test_include_total_is_opt_in(self, client) -> None:
        headers = _register_and_login(client)
        self._seed(client, headers)

        assert (
            client.get("/api/v1/projects", headers=headers).json()["pagination"]["total_count"]
            is None
        )
        assert (
            client.get("/api/v1/projects?include_total=true", headers=headers).json()["pagination"][
                "total_count"
            ]
            == 3
        )

    def test_total_count_respects_search(self, client) -> None:
        """The count must match the list it accompanies.

        A total computed from a different predicate than the page would make
        the UI report "2 of 3" for a filtered set of 2 — the kind of quiet
        inaccuracy §16 calls out as worse than no dashboard.
        """
        headers = _register_and_login(client)
        self._seed(client, headers)

        body = client.get("/api/v1/projects?q=client&include_total=true", headers=headers).json()
        assert body["pagination"]["total_count"] == 2
        assert len(body["data"]) == 2


@pytest.mark.requires_db
class TestRetrieveAndUpdate:
    def test_retrieve_own_project(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.get(f"/api/v1/projects/{created['project_id']}", headers=headers)
        assert response.status_code == 200
        assert response.json()["project_id"] == created["project_id"]
        assert response.headers["ETag"]

    def test_update_name_and_description(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A", "Old").json()

        response = client.patch(
            f"/api/v1/projects/{created['project_id']}",
            json={"project_name": "Client A Renamed", "description": "New"},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["project_name"] == "Client A Renamed"
        assert response.json()["description"] == "New"

    def test_rename_does_not_change_slug(self, client) -> None:
        """§7.3 — slug immutability.

        "A mutable slug would break any bookmark, shared link, or external
        reference built from it." Stability beats cosmetic agreement.
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        renamed = client.patch(
            f"/api/v1/projects/{created['project_id']}",
            json={"project_name": "Totally Different"},
            headers=headers,
        ).json()
        assert renamed["slug"] == "client-a"

    def test_setting_slug_is_rejected(self, client) -> None:
        """§7.3 — "Attempting to set `slug` returns 422"."""
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.patch(
            f"/api/v1/projects/{created['project_id']}",
            json={"slug": "admin"},
            headers=headers,
        )
        assert response.status_code == 422

    def test_omitted_field_is_unchanged_null_clears(self, client) -> None:
        """§8.2 — the PATCH distinction that a plain `None` default cannot make.

        "Sending `"description": null` clears it; omitting the field leaves it
        unchanged."
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A", "Keep me").json()
        url = f"/api/v1/projects/{created['project_id']}"

        # Omitted -> unchanged.
        after_rename = client.patch(url, json={"project_name": "Renamed"}, headers=headers)
        assert after_rename.json()["description"] == "Keep me"

        # Explicit null -> cleared.
        after_clear = client.patch(url, json={"description": None}, headers=headers)
        assert after_clear.json()["description"] is None

    def test_put_clears_omitted_description(self, client) -> None:
        """§8.3 — PUT replaces; an omitted `description` is set to null."""
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A", "Will vanish").json()

        response = client.put(
            f"/api/v1/projects/{created['project_id']}",
            json={"project_name": "Client A"},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["description"] is None

    def test_rename_to_existing_name_conflicts(self, client) -> None:
        headers = _register_and_login(client)
        _create(client, headers, "Client A")
        second = _create(client, headers, "Client B").json()

        response = client.patch(
            f"/api/v1/projects/{second['project_id']}",
            json={"project_name": "Client A"},
            headers=headers,
        )
        assert response.status_code == 409

    def test_rename_to_own_name_is_not_a_conflict(self, client) -> None:
        """Renaming a project to what it is already called must not 409 with
        itself — that is what `exclude_id` is for."""
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.patch(
            f"/api/v1/projects/{created['project_id']}",
            json={"project_name": "Client A"},
            headers=headers,
        )
        assert response.status_code == 200

    def test_stale_if_match_returns_412(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        url = f"/api/v1/projects/{created['project_id']}"

        response = client.patch(
            url,
            json={"description": "changed"},
            headers={**headers, "If-Match": 'W/"0000000000000000"'},
        )
        assert response.status_code == 412
        assert response.json()["error"]["code"] == "precondition_failed"

    def test_matching_if_match_succeeds(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A")
        url = f"/api/v1/projects/{created.json()['project_id']}"
        etag = created.headers["ETag"]

        response = client.patch(
            url, json={"description": "changed"}, headers={**headers, "If-Match": etag}
        )
        assert response.status_code == 200, response.text


@pytest.mark.requires_db
class TestLifecycle:
    def test_archive_sets_status_and_timestamp(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.post(f"/api/v1/projects/{created['project_id']}/archive", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "archived"
        assert response.json()["archived_at"] is not None

    def test_archiving_twice_is_a_conflict(self, client) -> None:
        """§12.5 — `invalid_state_transition`.

        Not a silent no-op: a UI firing archive twice is a state-machine bug,
        and hiding it means the same defect goes unnoticed elsewhere.
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        url = f"/api/v1/projects/{created['project_id']}/archive"

        assert client.post(url, headers=headers).status_code == 200
        response = client.post(url, headers=headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "invalid_state_transition"

    def test_archived_project_rejects_edits(self, client) -> None:
        """§16 and §8.4 — "PATCH returns resource_archived".

        "Extending that to edits keeps archival a meaningful state rather than
        a display flag."
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        client.post(f"/api/v1/projects/{created['project_id']}/archive", headers=headers)

        response = client.patch(
            f"/api/v1/projects/{created['project_id']}",
            json={"description": "nope"},
            headers=headers,
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "resource_archived"

    def test_restore_returns_to_active(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        client.post(f"/api/v1/projects/{created['project_id']}/archive", headers=headers)

        response = client.post(f"/api/v1/projects/{created['project_id']}/restore", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "active"
        assert response.json()["archived_at"] is None

    def test_restoring_an_active_project_is_a_conflict(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.post(f"/api/v1/projects/{created['project_id']}/restore", headers=headers)
        assert response.status_code == 409

    def test_archived_project_can_be_edited_after_restore(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        url = f"/api/v1/projects/{created['project_id']}"

        client.post(f"{url}/archive", headers=headers)
        client.post(f"{url}/restore", headers=headers)

        assert client.patch(url, json={"description": "ok now"}, headers=headers).status_code == 200


@pytest.mark.requires_db
class TestDelete:
    def test_requires_matching_confirmation(self, client) -> None:
        """§12.3 — the confirmation must equal the slug.

        "Requiring the user to type an identifier makes accidental deletion of
        the wrong project substantially harder."
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.request(
            "DELETE",
            f"/api/v1/projects/{created['project_id']}",
            json={"confirmation": "wrong-slug"},
            headers=headers,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_failed"

    def test_soft_deletes_with_correct_confirmation(self, client) -> None:
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.request(
            "DELETE",
            f"/api/v1/projects/{created['project_id']}",
            json={"confirmation": created["slug"]},
            headers=headers,
        )
        assert response.status_code == 204

    def test_deleted_project_returns_404_to_its_owner(self, client) -> None:
        """§12.3 — "returns 404 on every subsequent request, including by its
        former owner"."""
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        url = f"/api/v1/projects/{created['project_id']}"

        client.request("DELETE", url, json={"confirmation": created["slug"]}, headers=headers)

        assert client.get(url, headers=headers).status_code == 404
        assert client.patch(url, json={"description": "x"}, headers=headers).status_code == 404

    def test_deleted_project_absent_from_collections(self, client) -> None:
        """§12.3 — "Project no longer appears in any collection"."""
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()
        _create(client, headers, "Client B")

        client.request(
            "DELETE",
            f"/api/v1/projects/{created['project_id']}",
            json={"confirmation": created["slug"]},
            headers=headers,
        )

        names = {
            p["project_name"]
            for p in client.get("/api/v1/projects", headers=headers).json()["data"]
        }
        assert names == {"Client B"}

    def test_name_is_reusable_after_deletion(self, client) -> None:
        """THE REASON THE UNIQUE INDEXES ARE PARTIAL.

        With a table-wide constraint, a user who deletes "Client A" and
        recreates it gets `project_name_taken` naming a project they cannot
        see, cannot open, and cannot delete again — the name held hostage by an
        invisible row, contradicting §12.3.
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        client.request(
            "DELETE",
            f"/api/v1/projects/{created['project_id']}",
            json={"confirmation": created["slug"]},
            headers=headers,
        )

        recreated = _create(client, headers, "Client A")
        assert recreated.status_code == 201, recreated.text
        assert recreated.json()["slug"] == "client-a", "the freed slug is reusable too"


@pytest.mark.requires_db
class TestOwnershipIsolation:
    """§16's most important assertion: "Another user's project returns 404, not 403"."""

    def _other_users_project(self, client) -> tuple[dict[str, str], str]:
        owner = _register_and_login(client)
        project_id = _create(client, owner, "Private Project").json()["project_id"]
        intruder = _register_and_login(client)
        return intruder, project_id

    def test_retrieve_returns_404_not_403(self, client) -> None:
        """A 403 would CONFIRM the project exists, turning UUID identifiers
        into an enumeration oracle (§13.1, API_GUIDELINES.md §13.4)."""
        intruder, project_id = self._other_users_project(client)
        response = client.get(f"/api/v1/projects/{project_id}", headers=intruder)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "resource_not_found"

    def test_update_returns_404(self, client) -> None:
        intruder, project_id = self._other_users_project(client)
        response = client.patch(
            f"/api/v1/projects/{project_id}", json={"description": "mine now"}, headers=intruder
        )
        assert response.status_code == 404

    def test_archive_returns_404(self, client) -> None:
        intruder, project_id = self._other_users_project(client)
        assert (
            client.post(f"/api/v1/projects/{project_id}/archive", headers=intruder).status_code
            == 404
        )

    def test_delete_returns_404_and_does_not_leak_the_slug(self, client) -> None:
        """A wrong confirmation on someone else's project must still 404.

        Returning `validation_failed` first would confirm the project exists,
        and iterating confirmations would leak the slug.
        """
        intruder, project_id = self._other_users_project(client)
        response = client.request(
            "DELETE",
            f"/api/v1/projects/{project_id}",
            json={"confirmation": "private-project"},
            headers=intruder,
        )
        assert response.status_code == 404

    def test_summary_returns_404(self, client) -> None:
        intruder, project_id = self._other_users_project(client)
        assert (
            client.get(f"/api/v1/projects/{project_id}/summary", headers=intruder).status_code
            == 404
        )


@pytest.mark.requires_db
class TestUnauthenticated:
    """A Step 6 required case: unauthorized access."""

    def test_every_endpoint_requires_authentication(self, client) -> None:
        project_id = uuid.uuid4()
        calls = [
            ("GET", "/api/v1/projects", None),
            ("POST", "/api/v1/projects", {"project_name": "X"}),
            ("GET", f"/api/v1/projects/{project_id}", None),
            ("PATCH", f"/api/v1/projects/{project_id}", {"description": "x"}),
            ("PUT", f"/api/v1/projects/{project_id}", {"project_name": "X"}),
            ("DELETE", f"/api/v1/projects/{project_id}", {"confirmation": "x"}),
            ("POST", f"/api/v1/projects/{project_id}/archive", None),
            ("POST", f"/api/v1/projects/{project_id}/restore", None),
            ("GET", f"/api/v1/projects/{project_id}/summary", None),
        ]
        for method, url, body in calls:
            response = client.request(method, url, json=body)
            assert response.status_code == 401, f"{method} {url} returned {response.status_code}"


@pytest.mark.requires_db
class TestSummary:
    def test_empty_project_returns_null_scores(self, client) -> None:
        """§9.6 — "Scores are `null`, not `0`".

        "A project with no data has no score, and `0` would render as a
        catastrophic security posture."
        """
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.get(f"/api/v1/projects/{created['project_id']}/summary", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["security"]["average_security_score"] is None
        assert body["security"]["risk_level"] is None
        assert body["findings"]["open_total"] == 0, "a count of nothing IS zero"
        assert body["websites"]["total"] == 0
        assert body["trend"]["direction"] == "unknown"
        assert body["computed_at"], "§9.5 — returned so a client can show freshness"

    def test_is_privately_cacheable(self, client) -> None:
        """§9.3 — `private`, because the payload is tenant data. A shared
        cache holding it would be a cross-tenant leak."""
        headers = _register_and_login(client)
        created = _create(client, headers, "Client A").json()

        response = client.get(f"/api/v1/projects/{created['project_id']}/summary", headers=headers)
        assert "private" in response.headers.get("cache-control", "")
