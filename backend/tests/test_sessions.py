"""Tests for `/auth/sessions` and `/users/me/password`.

AUTHENTICATION.md §11.3–§11.4, users.md §7.

WHAT THESE TESTS ARE FOR. Four properties here are security-load-bearing and each
fails silently if it regresses:

  * A session list must show ONE ENTRY PER DEVICE. The table holds one row per
    rotation, so the naive implementation tells a user with one laptop that they
    have forty sessions — alarming, false, and it makes the revoke buttons useless.
  * Another user's `session_id` must 404, not 403 (§11.4). A 403 confirms the id is
    real.
  * `current_password` must be required (§7.3), or a stolen fifteen-minute access
    token becomes permanent account takeover.
  * The caller must stay signed in after a password change, with a token minted
    AFTER the change — not the one they arrived with.
"""

from __future__ import annotations

import uuid

import pytest

GOOD_PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "a different long passphrase 42"

pytestmark = pytest.mark.requires_db


def _register(client) -> str:
    address = f"sess-{uuid.uuid4().hex[:12]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Session Tester",
            "accepted_terms": True,
        },
    )
    assert response.status_code == 201, response.text
    return address


def _login(client, address: str, password: str = GOOD_PASSWORD) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": address, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _account(client) -> tuple[str, dict[str, str]]:
    address = _register(client)
    return address, _login(client, address)


# ── Listing sessions — §11.3 ──────────────────────────────────────────


class TestListSessions:
    def test_a_fresh_login_has_exactly_one_session(self, client) -> None:
        _address, headers = _account(client)
        body = client.get("/api/v1/auth/sessions", headers=headers).json()

        assert len(body["data"]) == 1
        assert body["data"][0]["is_current"] is True

    def test_each_login_adds_one_session_not_one_per_token(self, client) -> None:
        """THE TEST THAT CATCHES THE ROW-PER-ROTATION BUG.

        Three logins are three devices. A naive implementation returning one entry
        per `refresh_tokens` row would agree here and then disagree the moment any
        session refreshes — so `test_refreshing_does_not_add_a_session` below is the
        other half.
        """
        address = _register(client)
        first = _login(client, address)
        _login(client, address)
        _login(client, address)

        body = client.get("/api/v1/auth/sessions", headers=first).json()
        assert len(body["data"]) == 3

        current = [row for row in body["data"] if row["is_current"]]
        assert len(current) == 1, "exactly one session is the caller's own"

    def test_refreshing_does_not_add_a_session(self, client) -> None:
        """A rotation is a new ROW and the same DEVICE.

        `refresh_tokens` gains a row on every rotation. Reporting rows would tell a
        user who has been signed in for a week that they have hundreds of sessions.
        """
        address = _register(client)
        headers = _login(client, address)
        before = len(client.get("/api/v1/auth/sessions", headers=headers).json()["data"])

        refreshed = client.post("/api/v1/auth/refresh")
        assert refreshed.status_code == 200, refreshed.text

        after = client.get("/api/v1/auth/sessions", headers=headers).json()["data"]
        assert len(after) == before, "a rotation must not look like a new device"

    def test_every_field_a_user_can_recognise_themselves_by(self, client) -> None:
        """§795 — session visibility exists so "users detect unfamiliar devices"."""
        _address, headers = _account(client)
        row = client.get("/api/v1/auth/sessions", headers=headers).json()["data"][0]

        for field in (
            "session_id",
            "client_type",
            "created_at",
            "expires_at",
            "is_current",
        ):
            assert field in row, field
        assert row["client_type"] == "browser"

    def test_the_token_hash_is_never_exposed(self, client) -> None:
        """A session is described by where it is, never by the secret that
        authenticates it."""
        _address, headers = _account(client)
        body = client.get("/api/v1/auth/sessions", headers=headers).text
        for leaked in ("token_hash", "replaced_by", "consumed_at"):
            assert leaked not in body, leaked

    def test_sessions_are_not_shared_between_users(self, client) -> None:
        _first_address, first = _account(client)
        _second_address, second = _account(client)

        first_ids = {
            r["session_id"]
            for r in client.get("/api/v1/auth/sessions", headers=first).json()["data"]
        }
        second_ids = {
            r["session_id"]
            for r in client.get("/api/v1/auth/sessions", headers=second).json()["data"]
        }
        assert first_ids.isdisjoint(second_ids)

    def test_requires_authentication(self, client) -> None:
        assert client.get("/api/v1/auth/sessions").status_code == 401

    def test_is_not_cacheable(self, client) -> None:
        """The response enumerates a user's devices and IP addresses."""
        _address, headers = _account(client)
        response = client.get("/api/v1/auth/sessions", headers=headers)
        assert response.headers["cache-control"] == "no-store"


# ── Revoking a session — §11.4 ────────────────────────────────────────


class TestRevokeSession:
    def test_revokes_another_of_the_users_own_sessions(self, client) -> None:
        address = _register(client)
        keeper = _login(client, address)
        _login(client, address)

        rows = client.get("/api/v1/auth/sessions", headers=keeper).json()["data"]
        other = next(row for row in rows if not row["is_current"])

        response = client.delete(f"/api/v1/auth/sessions/{other['session_id']}", headers=keeper)
        assert response.status_code == 204, response.text

        remaining = client.get("/api/v1/auth/sessions", headers=keeper).json()["data"]
        assert other["session_id"] not in {row["session_id"] for row in remaining}

    def test_the_revoked_device_is_signed_out_immediately(self, client) -> None:
        """NOT within one access-token lifetime — the gap a live run caught.

        Revoking the refresh family alone stops the device RENEWING; the token
        already in its hands keeps working for up to fifteen minutes. Deny-listing is
        keyed by `sid` and this route is given one, so the device is cut off now.

        A user revoking a session is signing out a laptop they no longer trust, and
        "signed out eventually" is not what the button appears to promise.
        """
        address = _register(client)
        keeper = _login(client, address)
        doomed = _login(client, address)

        rows = client.get("/api/v1/auth/sessions", headers=keeper).json()["data"]
        target = next(row for row in rows if not row["is_current"])

        assert client.get("/api/v1/auth/sessions", headers=doomed).status_code == 200
        client.delete(f"/api/v1/auth/sessions/{target['session_id']}", headers=keeper)

        assert client.get("/api/v1/auth/sessions", headers=doomed).status_code == 401, (
            "the revoked device's access token still works"
        )

    def test_another_users_session_is_a_404_not_a_403(self, client) -> None:
        """§11.4, citing `API_GUIDELINES.md` §13.4. A 403 confirms the identifier
        belongs to somebody, which is how a revoke endpoint becomes an oracle."""
        _first_address, first = _account(client)
        _second_address, second = _account(client)

        victim = client.get("/api/v1/auth/sessions", headers=second).json()["data"][0]
        response = client.delete(f"/api/v1/auth/sessions/{victim['session_id']}", headers=first)

        assert response.status_code == 404, "403 would confirm the session exists"

    def test_the_other_users_session_still_works_afterwards(self, client) -> None:
        """The 404 must be a refusal, not a refusal that also worked."""
        _first_address, first = _account(client)
        _second_address, second = _account(client)

        victim = client.get("/api/v1/auth/sessions", headers=second).json()["data"][0]
        client.delete(f"/api/v1/auth/sessions/{victim['session_id']}", headers=first)

        assert client.get("/api/v1/auth/sessions", headers=second).status_code == 200

    def test_an_unknown_session_id_is_a_404(self, client) -> None:
        _address, headers = _account(client)
        response = client.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}", headers=headers)
        assert response.status_code == 404

    def test_revoking_the_current_session_is_permitted(self, client) -> None:
        """§11.4 does not exclude it, and a user who wants this device signed out
        should not have to find a different button."""
        _address, headers = _account(client)
        row = client.get("/api/v1/auth/sessions", headers=headers).json()["data"][0]

        response = client.delete(f"/api/v1/auth/sessions/{row['session_id']}", headers=headers)
        assert response.status_code == 204, response.text

    def test_requires_authentication(self, client) -> None:
        assert client.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}").status_code == 401


# ── Changing the password — users.md §7 ──────────────────────────────


class TestChangePassword:
    def test_changes_the_password(self, client) -> None:
        address, headers = _account(client)

        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert response.status_code == 200, response.text

        assert (
            client.post(
                "/api/v1/auth/login", json={"email": address, "password": NEW_PASSWORD}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
            ).status_code
            == 401
        )

    def test_the_current_password_is_required(self, client) -> None:
        """§7.3 — THE MOST IMPORTANT TEST IN THIS FILE.

        "An access token proves possession of a session; it does not prove knowledge
        of the password. Without this requirement, a fifteen-minute token stolen from
        a browser could be escalated into permanent account takeover."
        """
        address, headers = _account(client)

        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": "not the password", "new_password": NEW_PASSWORD},
        )

        assert response.status_code == 401, response.text
        assert response.json()["error"]["code"] == "invalid_credentials"
        # And the password must be unchanged.
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
            ).status_code
            == 200
        )

    def test_the_current_password_field_is_mandatory(self, client) -> None:
        _address, headers = _account(client)
        response = client.post(
            "/api/v1/users/me/password", headers=headers, json={"new_password": NEW_PASSWORD}
        )
        assert response.status_code == 422

    def test_reusing_the_current_password_is_rejected(self, client) -> None:
        """§7.3 — field code `weak_password`, `constraint.rule` = `reuse`.

        A 200 here would tell a user whose credential was compromised that they had
        just secured the account.
        """
        _address, headers = _account(client)

        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": GOOD_PASSWORD},
        )

        assert response.status_code == 422, response.text
        field = response.json()["error"]["details"]["fields"][0]
        assert field["field"] == "new_password"
        assert field["code"] == "weak_password"
        assert field["constraint"]["rule"] == "reuse"

    def test_a_weak_new_password_is_rejected(self, client) -> None:
        _address, headers = _account(client)
        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": "short"},
        )
        assert response.status_code == 422

    def test_the_caller_stays_signed_in_with_a_new_token(self, client) -> None:
        """§7.3 — "the user is not logged out of the tab they just used".

        THE RETURNED TOKEN MUST BE USABLE, and it must be a NEW one: the original
        session is revoked, so a response echoing the caller's existing token would
        hand back a credential that no longer works.
        """
        _address, headers = _account(client)

        body = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        ).json()

        assert body["access_token"]
        assert body["access_token"] != headers["Authorization"].removeprefix("Bearer ")
        assert body["token_type"] == "Bearer"
        assert body["expires_in"] > 0

        fresh = {"Authorization": f"Bearer {body['access_token']}"}
        assert client.get("/api/v1/auth/me", headers=fresh).status_code == 200

    def test_a_replacement_refresh_cookie_is_set(self, client) -> None:
        """The old refresh token was revoked with the rest, so one must replace it —
        otherwise the user is signed out at the next rotation instead of immediately,
        which is a harder bug to recognise."""
        _address, headers = _account(client)
        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        )
        cookie = response.headers.get("set-cookie", "")
        assert "inspectwp_refresh=" in cookie
        assert "HttpOnly" in cookie
        assert "Path=/api/v1/auth" in cookie

    def test_other_sessions_are_revoked_by_default(self, client) -> None:
        """§7.3 — the default is `true` "because the usual reason to change a
        password is suspected compromise"."""
        address = _register(client)
        changer = _login(client, address)
        other = _login(client, address)
        third = _login(client, address)

        body = client.post(
            "/api/v1/users/me/password",
            headers=changer,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        ).json()

        # Two other DEVICES, not the number of token rows.
        assert body["sessions_revoked"] == 2, body

        for stale in (other, third):
            assert client.get("/api/v1/auth/sessions", headers=stale).status_code == 401

    def test_other_sessions_survive_when_opted_out(self, client) -> None:
        address = _register(client)
        changer = _login(client, address)
        other = _login(client, address)

        body = client.post(
            "/api/v1/users/me/password",
            headers=changer,
            json={
                "current_password": GOOD_PASSWORD,
                "new_password": NEW_PASSWORD,
                "revoke_other_sessions": False,
            },
        ).json()

        assert body["sessions_revoked"] == 0
        assert client.get("/api/v1/auth/sessions", headers=other).status_code == 200

    def test_the_response_is_not_cacheable(self, client) -> None:
        """It carries an access token."""
        _address, headers = _account(client)
        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert response.headers["cache-control"] == "no-store"

    def test_no_password_appears_in_the_response(self, client) -> None:
        _address, headers = _account(client)
        raw = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        ).text
        assert GOOD_PASSWORD not in raw
        assert NEW_PASSWORD not in raw

    def test_unknown_fields_are_rejected(self, client) -> None:
        _address, headers = _account(client)
        response = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={
                "current_password": GOOD_PASSWORD,
                "new_password": NEW_PASSWORD,
                "user_id": str(uuid.uuid4()),
            },
        )
        assert response.status_code == 422, "no route here accepts a user identifier"

    def test_requires_authentication(self, client) -> None:
        response = client.post(
            "/api/v1/users/me/password",
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert response.status_code == 401
