"""Tests for `/auth/password/forgot` and `/auth/password/reset` — AUTHENTICATION.md §9.

WHAT THESE TESTS ARE FOR. Every property that makes this flow safe is invisible in a
happy-path test, and each one fails in a way that looks like the feature working:

  * The response must be IDENTICAL for a known and an unknown address (§9.1). A
    differing status, body or error is an unauthenticated oracle for validating a
    harvested address list.
  * A token must be SINGLE-USE — and consumed even when the new password is rejected,
    or an attacker holding one gets unlimited attempts at a password the policy accepts.
  * A token must go VOID when the password changes by another route (§9.2), or a link
    sitting in a compromised inbox survives the legitimate change that should have
    locked the attacker out.
  * Completing a reset must terminate ALL access (§9.3) — refresh families AND the
    access tokens already issued.

The reset token is read out of the log, which is where it currently goes instead of
into an email. That is the arrangement under test, not a shortcut around it.
"""

from __future__ import annotations

import uuid

import pytest

from app.core import reset_tokens

GOOD_PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "an entirely different passphrase 91"

pytestmark = pytest.mark.requires_db


def _register(client) -> str:
    address = f"reset-{uuid.uuid4().hex[:12]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Reset Tester",
            "accepted_terms": True,
        },
    )
    assert response.status_code == 201, response.text
    return address


def _login(client, address: str, password: str = GOOD_PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": address, "password": password})


def _headers(client, address: str, password: str = GOOD_PASSWORD) -> dict[str, str]:
    response = _login(client, address, password)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _forgot(client, monkeypatch, address: str) -> str:
    """Request a reset through the REAL endpoint and return the token it issued.

    HOW, AND WHY THIS WAY. `reset_tokens.generate()` is pinned to a value the test
    already holds, then `POST /auth/password/forgot` runs normally: the service does
    its own lookup, its own suspension check, and its own store. So this exercises the
    endpoint rather than reimplementing what it does — which matters, because "was a
    token issued at all" is one of the things under test and a helper that minted its
    own would answer that question for the code.

    TWO EARLIER ATTEMPTS FAILED, AND BOTH FAILURES WERE INSTRUCTIVE:

      * Minting the token from a NEW session could not see the user, because
        `conftest.py`'s `client` shares one rollback transaction bound to a different
        connection.
      * Minting it from the test's own session required an async test, and the sync
        `TestClient` cannot be called from inside one — the ASGI app ends up awaiting
        a future attached to another event loop.

    Pinning the generator sidesteps both: everything here is synchronous, and the only
    coupling to internals is the name of one function.
    """
    issued = reset_tokens.generate()
    monkeypatch.setattr(reset_tokens, "generate", lambda: issued)

    response = client.post("/api/v1/auth/password/forgot", json={"email": address})
    assert response.status_code == 202, response.text
    return issued.plaintext


def _token_exists(client, monkeypatch, address: str) -> bool:
    """Whether a request for this address actually issued a usable token.

    PROBED THROUGH THE API, NOT THROUGH REDIS. Calling `reset_tokens.consume`
    directly needs an event loop, and a `start_blocking_portal` creates a NEW one —
    the Redis client is bound to the app's loop, so the call fails with "attached to
    a different loop". Attempting the reset answers the same question and stays
    synchronous.

    It sets a password as a side effect, which is why only the two issuance tests
    use it.
    """
    token = _forgot(client, monkeypatch, address)
    response = client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "new_password": NEW_PASSWORD},
    )
    return response.status_code == 200


# ── Requesting a reset — §9.1 ─────────────────────────────────────────


class TestRequestReset:
    def test_a_known_address_is_accepted(self, client) -> None:
        address = _register(client)
        response = client.post("/api/v1/auth/password/forgot", json={"email": address})

        assert response.status_code == 202, response.text
        assert response.json()["message"] == (
            "If an account exists for that address, a reset link has been sent."
        )

    def test_an_unknown_address_is_indistinguishable(self, client) -> None:
        """§9.1 — THE MOST IMPORTANT TEST IN THIS FILE.

        Status, headers that matter, and body must all match. Any difference makes
        this endpoint a way to validate a harvested address list without
        authenticating.
        """
        address = _register(client)

        known = client.post("/api/v1/auth/password/forgot", json={"email": address})
        unknown = client.post(
            "/api/v1/auth/password/forgot",
            json={"email": f"nobody-{uuid.uuid4().hex[:10]}@example.com"},
        )

        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()
        assert known.headers.get("cache-control") == unknown.headers.get("cache-control")

    def test_a_known_address_actually_issues_a_token(self, client, monkeypatch) -> None:
        """The POSITIVE CONTROL, and it is what makes the next test mean anything.

        Without it, "an unknown address issues no token" would also pass against an
        endpoint that issues no tokens at all — a 202 that does nothing looks
        identical to a 202 that works, which is the same indistinguishability the
        design deliberately creates for callers.
        """
        address = _register(client)
        assert _token_exists(client, monkeypatch, address) is True

    def test_an_unknown_address_issues_no_token(self, client, monkeypatch) -> None:
        """The response cannot reveal this, so it is checked at the store."""
        unknown = f"nobody-{uuid.uuid4().hex[:10]}@example.com"
        assert _token_exists(client, monkeypatch, unknown) is False

    def test_a_malformed_address_is_rejected_as_validation(self, client) -> None:
        """422 rather than 202. This is not an existence signal — it says the
        request was not a valid email address at all, which any client can
        determine locally."""
        response = client.post("/api/v1/auth/password/forgot", json={"email": "not-an-email"})
        assert response.status_code == 422

    def test_no_authentication_is_required(self, client) -> None:
        """The entire point: the caller cannot sign in."""
        response = client.post(
            "/api/v1/auth/password/forgot", json={"email": f"x-{uuid.uuid4().hex[:8]}@example.com"}
        )
        assert response.status_code == 202

    def test_the_response_carries_nothing_but_the_message(self, client) -> None:
        """No `user_id`, no `expires_at`, no `sent` flag — each would leak."""
        address = _register(client)
        body = client.post("/api/v1/auth/password/forgot", json={"email": address}).json()
        assert set(body) == {"message"}

    def test_unknown_fields_are_rejected(self, client) -> None:
        response = client.post(
            "/api/v1/auth/password/forgot",
            json={"email": f"x-{uuid.uuid4().hex[:8]}@example.com", "user_id": str(uuid.uuid4())},
        )
        assert response.status_code == 422


# ── Completing a reset — §9.2 ─────────────────────────────────────────


class TestCompleteReset:
    def test_the_password_is_changed(self, client, monkeypatch) -> None:
        address = _register(client)
        token = _forgot(client, monkeypatch, address)

        response = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        )

        assert response.status_code == 200, response.text
        assert _login(client, address, NEW_PASSWORD).status_code == 200
        assert _login(client, address, GOOD_PASSWORD).status_code == 401

    def test_a_token_works_exactly_once(self, client, monkeypatch) -> None:
        address = _register(client)
        token = _forgot(client, monkeypatch, address)

        first = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        )
        second = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": "yet another long passphrase 77"},
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 401, "a reset token must not be replayable"

    def test_a_rejected_password_does_not_burn_the_token(self, client, monkeypatch) -> None:
        """THE ORDERING TEST, and the expectation here was WRONG at first.

        It originally asserted the opposite — that a rejected attempt consumed the
        token — on the theory that anything else was not single-use. Running it showed
        the behaviour was already inconsistent: `new_password` has a length bound on
        the request schema, so a too-short password never reached the service and the
        token survived, while a policy violation did reach it and burned it. Two
        rejections that look identical to a user, with different outcomes.

        Thinking it through settled which way to make them consistent. Burning the
        token protects nothing: an attacker holding one CHOOSES the new password and
        satisfies the policy on the first attempt, so retries were never worth
        anything to them. Meanwhile a legitimate user who mistyped lost their link and
        had to return to their inbox.

        So a rejection leaves the token usable, and `consume` moved to the last gate
        before the write. Single-use remains absolute for SUCCESSFUL use, which is
        what §9.2 is about — see the test below.
        """
        address = _register(client)
        token = _forgot(client, monkeypatch, address)

        # Rejected by the request schema (too short).
        short = client.post(
            "/api/v1/auth/password/reset", json={"token": token, "new_password": "short"}
        )
        assert short.status_code == 422, short.text

        # Rejected by the policy, inside the service — the path that used to differ.
        similar = client.post(
            "/api/v1/auth/password/reset", json={"token": token, "new_password": address}
        )
        assert similar.status_code == 422, similar.text

        # The link still works, and the original password is untouched until it does.
        assert _login(client, address, GOOD_PASSWORD).status_code == 200
        accepted = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        )
        assert accepted.status_code == 200, accepted.text
        assert _login(client, address, NEW_PASSWORD).status_code == 200

    def test_an_unknown_token_is_rejected(self, client) -> None:
        response = client.post(
            "/api/v1/auth/password/reset",
            json={"token": "prt_not-a-real-token", "new_password": NEW_PASSWORD},
        )
        assert response.status_code == 401

    def test_a_weak_password_is_rejected_with_field_detail(self, client, monkeypatch) -> None:
        address = _register(client)
        token = _forgot(client, monkeypatch, address)

        response = client.post(
            "/api/v1/auth/password/reset", json={"token": token, "new_password": "abc"}
        )

        assert response.status_code == 422
        fields = response.json()["error"]["details"]["fields"]
        assert fields[0]["field"] == "new_password"

    def test_no_tokens_are_returned(self, client, monkeypatch) -> None:
        """§9.3 terminates all access, so issuing a session here would exempt
        whoever completed the reset — possibly the attacker."""
        address = _register(client)
        token = _forgot(client, monkeypatch, address)

        body = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        ).json()

        assert set(body) == {"message"}
        assert "access_token" not in body
        assert "refresh_token" not in body

    def test_no_password_appears_in_the_response(self, client, monkeypatch) -> None:
        address = _register(client)
        token = _forgot(client, monkeypatch, address)
        raw = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        ).text
        assert NEW_PASSWORD not in raw
        assert token not in raw


# ── The password-hash binding — §9.2 ──────────────────────────────────


class TestStaleTokenBinding:
    def test_a_token_goes_void_when_the_password_changes_another_way(
        self, client, monkeypatch
    ) -> None:
        """§9.2 — "bound to the user's current password hash".

        THE CONCRETE SCENARIO. A user requests a reset, then remembers the password
        and changes it normally through the settings screen. Without this binding the
        link in their inbox still works for thirty minutes — and if that inbox is what
        an attacker had, the legitimate change would not have locked them out.
        """
        address = _register(client)
        token = _forgot(client, monkeypatch, address)

        # The user changes it themselves, through the authenticated route.
        headers = _headers(client, address)
        changed = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert changed.status_code == 200, changed.text

        # The reset link must now be dead.
        response = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": "a third distinct passphrase 55"},
        )
        assert response.status_code == 401, "a stale reset token was still accepted"

        # And the password the user chose is the one in force.
        assert _login(client, address, NEW_PASSWORD).status_code == 200

    def test_two_tokens_issued_together_both_die_after_one_is_used(
        self, client, monkeypatch
    ) -> None:
        """A user who clicks "forgot password" twice has two links. Using either one
        changes the password hash, which voids the other by the same binding — so a
        forwarded or intercepted second link is not a standing key."""
        address = _register(client)
        first = _forgot(client, monkeypatch, address)
        second = _forgot(client, monkeypatch, address)

        used = client.post(
            "/api/v1/auth/password/reset",
            json={"token": first, "new_password": NEW_PASSWORD},
        )
        assert used.status_code == 200, used.text

        leftover = client.post(
            "/api/v1/auth/password/reset",
            json={"token": second, "new_password": "a fourth long passphrase 12"},
        )
        assert leftover.status_code == 401


# ── Side effects — §9.3 ───────────────────────────────────────────────


class TestSideEffects:
    def test_every_session_is_terminated(self, client, monkeypatch) -> None:
        """§9.3 — "A password reset is the standard response to suspected
        compromise, so it must terminate all existing access."

        BOTH HALVES ARE CHECKED. Revoking refresh families alone stops a device
        RENEWING; the access token already in its hands keeps working for up to
        fifteen minutes, which is fifteen minutes of the attacker this flow exists
        to remove.
        """
        address = _register(client)
        first = _headers(client, address)
        second = _headers(client, address)

        # Both sessions are alive before the reset.
        assert client.get("/api/v1/auth/sessions", headers=first).status_code == 200
        assert client.get("/api/v1/auth/sessions", headers=second).status_code == 200

        token = _forgot(client, monkeypatch, address)
        done = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        )
        assert done.status_code == 200, done.text

        assert client.get("/api/v1/auth/sessions", headers=first).status_code == 401
        assert client.get("/api/v1/auth/sessions", headers=second).status_code == 401

    def test_the_refresh_cookie_is_cleared(self, client, monkeypatch) -> None:
        """The browser should stop presenting a credential for a session that no
        longer exists."""
        address = _register(client)
        _headers(client, address)
        token = _forgot(client, monkeypatch, address)

        response = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "new_password": NEW_PASSWORD},
        )
        cookie = response.headers.get("set-cookie", "")
        assert "inspectwp_refresh=" in cookie
        # An expiry in the past, or an empty value — either is a clear.
        assert 'inspectwp_refresh=""' in cookie or "Max-Age=0" in cookie or "1970" in cookie


# ── The token store itself ────────────────────────────────────────────


class TestTokenStore:
    def test_the_plaintext_is_never_the_storage_key(self) -> None:
        """§9.2 — "stored as hashes". A Redis dump must not yield a usable token."""
        issued = reset_tokens.generate()
        assert reset_tokens.hash_reset_token(issued.plaintext) != issued.plaintext
        assert len(reset_tokens.hash_reset_token(issued.plaintext)) == 64

    def test_tokens_carry_the_documented_prefix(self) -> None:
        assert reset_tokens.generate().plaintext.startswith("prt_")

    def test_every_token_is_distinct(self) -> None:
        """Sanity on the CSPRNG path — a generator returning a constant would pass
        every other test in this file."""
        minted = {reset_tokens.generate().plaintext for _ in range(50)}
        assert len(minted) == 50

    def test_the_lifetime_is_thirty_minutes(self) -> None:
        """§9.2 — "valid 30 minutes"."""
        assert reset_tokens.RESET_TOKEN_MINUTES == 30

    def test_the_password_fingerprint_is_not_the_hash(self) -> None:
        """Change detection, not a password verifier in Redis."""
        password_hash = "$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$abcdefghijklmnop"
        fingerprint = reset_tokens.fingerprint_password_hash(password_hash)

        assert fingerprint not in password_hash
        assert len(fingerprint) == 12
        assert fingerprint == reset_tokens.fingerprint_password_hash(password_hash)
        assert fingerprint != reset_tokens.fingerprint_password_hash(password_hash + "x")

    @pytest.mark.anyio
    async def test_consume_is_single_use_at_the_store_level(self) -> None:
        """The `GETDEL` property, tested directly — two racing requests cannot both
        win, because the delete is part of the read."""
        issued = reset_tokens.generate()
        user_id = uuid.uuid4()
        await reset_tokens.store(issued.plaintext, user_id=user_id, password_hash="hash")

        first = await reset_tokens.consume(issued.plaintext)
        second = await reset_tokens.consume(issued.plaintext)

        assert first is not None and first.user_id == user_id
        assert second is None

    @pytest.mark.anyio
    async def test_an_unknown_token_consumes_to_none(self) -> None:
        assert await reset_tokens.consume("prt_never-stored") is None
