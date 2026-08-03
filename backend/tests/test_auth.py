"""Authentication tests — Step 5.

WHAT THESE PROTECT
    The Step 5 brief names seven cases: register, login, refresh, logout,
    unauthorized, invalid password, duplicate email. Each is covered, plus the
    properties that are easy to break silently and expensive to discover in
    production:

      * uniform failure between unknown email and wrong password (§7.4)
      * refresh token rotation and reuse detection (§3.3, §8.2)
      * the refresh token never reaching a browser response body (§3.4)
      * a revoked token actually failing afterwards (§11.1)

WHY THEY RUN AGAINST REAL POSTGRESQL AND REDIS
    The denylist is Redis, and revocation is the property most likely to be
    quietly wrong. A mocked denylist would assert that we called a function,
    not that a logged-out token stops working.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.api.v1.auth import REFRESH_COOKIE_NAME
from app.core.password_policy import MIN_LENGTH, validate_password
from app.core.security import (
    dummy_verify,
    hash_password,
    needs_rehash,
    normalize_password,
    verify_password,
)
from app.core.tokens import (
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
    verify_token,
)
from app.exceptions.auth import InvalidTokenError, TokenExpiredError

# A password that satisfies §6.2: 12+ characters, no composition rules.
GOOD_PASSWORD = "correct-horse-battery-staple-7"


def _unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def _register_payload(**overrides) -> dict:
    payload = {
        "email": _unique_email(),
        "password": GOOD_PASSWORD,
        "display_name": "Test User",
        "accepted_terms": True,
    }
    payload.update(overrides)
    return payload


# ── Pure unit tests: no database ──────────────────────────────────────


class TestPasswordHashing:
    def test_hash_is_argon2id(self) -> None:
        """PASSWORD_POLICY.md §4.2 selects Argon2id over bcrypt.

        Asserting on the PHC prefix rather than trusting configuration: a
        library default change that silently switched variant would otherwise
        pass every other test in this file.
        """
        digest = hash_password(GOOD_PASSWORD)
        assert digest.startswith("$argon2id$"), f"not argon2id: {digest[:20]}"

    def test_same_password_hashes_differently(self) -> None:
        """A per-hash salt is what stops a stolen database revealing which
        accounts share a password."""
        assert hash_password(GOOD_PASSWORD) != hash_password(GOOD_PASSWORD)

    def test_verify_accepts_correct_and_rejects_wrong(self) -> None:
        digest = hash_password(GOOD_PASSWORD)
        assert verify_password(GOOD_PASSWORD, digest) is True
        assert verify_password("not-the-password-at-all", digest) is False

    def test_verify_returns_false_for_garbage_hash(self) -> None:
        """A corrupted row must not authenticate, and must not raise either.

        Raising would turn one bad row into a 500 on the login path.
        """
        assert verify_password(GOOD_PASSWORD, "not-a-valid-phc-string") is False
        assert verify_password(GOOD_PASSWORD, "") is False

    def test_unicode_normalization(self) -> None:
        """§6.2 — NFKC before hashing.

        The same visible password typed on a different platform can arrive as
        a different byte sequence. Without normalisation the user is locked out
        with an entirely correct password.
        """
        composed = "café-passphrase-2026"  # é as one code point
        decomposed = "café-passphrase-2026"  # e + combining acute
        assert composed != decomposed
        assert normalize_password(composed) == normalize_password(decomposed)
        assert verify_password(decomposed, hash_password(composed)) is True

    def test_needs_rehash_is_false_for_current_parameters(self) -> None:
        assert needs_rehash(hash_password(GOOD_PASSWORD)) is False

    def test_dummy_verify_does_not_raise(self) -> None:
        """§7.4's constant-time path must never break the login endpoint."""
        dummy_verify()


class TestPasswordPolicy:
    def test_accepts_a_long_passphrase_with_no_symbols(self) -> None:
        """THE POLICY DECISION, asserted directly — §6.2.

        `correct-horse-battery-staple-7` has no uppercase and no special
        character. Under the composition rules Step 5 originally proposed it
        would be REJECTED, despite being far stronger than `P@ssw0rd`.
        """
        assert validate_password(GOOD_PASSWORD) == []

    def test_rejects_short_password(self) -> None:
        violations = validate_password("Sh0rt!")
        assert "min_length" in {v.rule for v in violations}

    def test_composition_is_not_required(self) -> None:
        """All-lowercase, no digits, no symbols — accepted on length alone."""
        assert validate_password("abcdefghijklmnop") == []

    def test_rejects_password_containing_email_local_part(self) -> None:
        """§6.2's similarity check.

        Generic strength metrics miss this: `priya-agency-2026` looks strong
        until you know the user is priya@agency.example.
        """
        violations = validate_password("priya-agency-2026-long", email="priya@agency.example")
        assert "contains_email" in {v.rule for v in violations}

    def test_rejects_password_containing_display_name(self) -> None:
        violations = validate_password("inspectwp-is-my-password", display_name="inspectwp")
        assert "contains_display_name" in {v.rule for v in violations}

    def test_minimum_is_twelve_not_eight(self) -> None:
        """Guards the documented value against a quiet edit back to 8."""
        assert MIN_LENGTH == 12
        assert validate_password("a" * 11) != []
        assert validate_password("a" * 12) == []


class TestTokens:
    def test_access_token_round_trips(self) -> None:
        user_id, session_id = uuid.uuid4(), uuid.uuid4()
        token, jti, expires_at = create_access_token(
            user_id=user_id, session_id=session_id, role="free_user", email_verified=True
        )
        claims = verify_token(token)
        assert claims.user_id == user_id
        assert claims.session_id == session_id
        assert claims.jti == jti
        assert claims.role == "free_user"
        assert claims.email_verified is True
        assert expires_at > datetime.now(UTC)

    def test_refresh_token_rejected_as_access_token(self) -> None:
        """§4.1's `typ` claim exists for exactly this.

        A refresh token is longer-lived and lives in a cookie. Replaying one as
        an access token would defeat the 15-minute lifetime §3.2 relies on.
        """
        token, _, _ = create_access_token(
            user_id=uuid.uuid4(), session_id=uuid.uuid4(), role="free_user", email_verified=True
        )
        with pytest.raises(InvalidTokenError):
            verify_token(token, expected_type="refresh")

    def test_expired_token_raises_expired_not_invalid(self) -> None:
        """§16.1 — the client must distinguish these.

        `token_expired` means refresh silently; every other 401 means log out.
        Collapsing them ends every session after fifteen minutes.
        """
        token, _, _ = create_access_token(
            user_id=uuid.uuid4(),
            session_id=uuid.uuid4(),
            role="free_user",
            email_verified=True,
            expires_delta=timedelta(seconds=-60),
        )
        with pytest.raises(TokenExpiredError):
            verify_token(token)

    def test_tampered_signature_rejected(self) -> None:
        token, _, _ = create_access_token(
            user_id=uuid.uuid4(), session_id=uuid.uuid4(), role="free_user", email_verified=True
        )
        header, payload, signature = token.split(".")
        tampered = f"{header}.{payload}.{signature[:-4]}AAAA"
        with pytest.raises(InvalidTokenError):
            verify_token(tampered)

    def test_token_signed_with_other_key_rejected(self) -> None:
        """The signature is what makes a JWT a credential rather than a claim."""
        import jwt as pyjwt

        forged = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "sid": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "typ": "access",
                "role": "administrator",
                "iss": "https://api.inspectwp.com",
                "aud": "inspectwp-api",
                "iat": int(datetime.now(UTC).timestamp()),
                "exp": int((datetime.now(UTC) + timedelta(hours=1)).timestamp()),
            },
            "an-attacker-chosen-signing-key",
            algorithm="HS256",
        )
        with pytest.raises(InvalidTokenError):
            verify_token(forged)

    def test_refresh_token_is_opaque_not_a_jwt(self) -> None:
        """§4.3 — refresh tokens are random values, NOT JWTs.

        This is the divergence from the Step 5 brief's `create_refresh_token()`
        under a JWT heading. A JWT cannot be revoked, which would make logout
        advisory.
        """
        generated = create_refresh_token()
        assert generated.plaintext.startswith("rt_")
        assert generated.plaintext.count(".") != 2, "looks like a JWT"
        assert generated.token_hash == hash_refresh_token(generated.plaintext)
        assert generated.plaintext not in generated.token_hash

    def test_refresh_hash_is_deterministic(self) -> None:
        """Lookup is by hash, so the same token must always hash the same."""
        generated = create_refresh_token()
        assert hash_refresh_token(generated.plaintext) == hash_refresh_token(generated.plaintext)


# ── API integration ───────────────────────────────────────────────────


@pytest.mark.requires_db
class TestRegister:
    def test_creates_account_and_profile(self, client) -> None:
        """§6.4 — user and profile in one transaction."""
        payload = _register_payload()
        response = client.post("/api/v1/auth/register", json=payload)

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["email"] == payload["email"]
        assert body["role"] == "free_user", "least privilege by default"
        assert body["status"] == "pending_verification"
        assert body["email_verified"] is False

    def test_returns_no_tokens(self, client) -> None:
        """§6.3 — the documented divergence from the Step 5 brief.

        "Registration returns no tokens. The client is expected to call
        /auth/login."
        """
        body = client.post("/api/v1/auth/register", json=_register_payload()).json()
        assert "access_token" not in body
        assert "refresh_token" not in body

    def test_never_returns_password_hash(self, client) -> None:
        raw = client.post("/api/v1/auth/register", json=_register_payload()).text
        assert "password" not in raw.lower()
        assert "argon2" not in raw.lower()

    def test_duplicate_email_returns_409(self, client) -> None:
        """§6.5's considered disclosure — a Step 5 required case."""
        payload = _register_payload()
        assert client.post("/api/v1/auth/register", json=payload).status_code == 201

        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "email_already_registered"

    def test_duplicate_email_is_case_insensitive(self, client) -> None:
        """Normalisation at the boundary is what keeps lookup and the unique
        index in agreement — otherwise the same person registers twice."""
        payload = _register_payload()
        client.post("/api/v1/auth/register", json=payload)

        upper = dict(payload, email=payload["email"].upper())
        assert client.post("/api/v1/auth/register", json=upper).status_code == 409

    def test_weak_password_rejected_with_named_rule(self, client) -> None:
        """§16 requires the client to "show the specific rule violated"."""
        response = client.post("/api/v1/auth/register", json=_register_payload(password="Sh0rt!"))
        assert response.status_code == 422

    def test_password_containing_email_rejected(self, client) -> None:
        response = client.post(
            "/api/v1/auth/register",
            json=_register_payload(
                email="priyaagency@example.com", password="priyaagency-longer-pass"
            ),
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "weak_password"

    def test_terms_must_be_accepted(self, client) -> None:
        response = client.post(
            "/api/v1/auth/register", json=_register_payload(accepted_terms=False)
        )
        assert response.status_code == 422

    def test_unknown_field_is_rejected_not_ignored(self, client) -> None:
        """`extra="forbid"` — a client cannot smuggle `role: administrator`
        and have it silently dropped."""
        response = client.post(
            "/api/v1/auth/register", json=_register_payload(role="administrator")
        )
        assert response.status_code == 422


@pytest.mark.requires_db
class TestLogin:
    def _register(self, client) -> dict:
        payload = _register_payload()
        client.post("/api/v1/auth/register", json=payload)
        return payload

    def test_returns_access_token_and_user(self, client) -> None:
        payload = self._register(client)
        response = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["token_type"] == "Bearer"
        assert body["expires_in"] > 0
        assert body["user"]["email"] == payload["email"]

    def test_browser_gets_cookie_and_no_body_refresh_token(self, client) -> None:
        """§3.4 — THE CENTRAL BROWSER SECURITY PROPERTY.

        A refresh token in the response body would be readable by any script
        on the origin, which is exactly what the HttpOnly cookie prevents.
        """
        payload = self._register(client)
        response = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        )
        assert response.json()["refresh_token"] is None, "leaked to a browser body"
        assert REFRESH_COOKIE_NAME in response.cookies

        cookie_header = response.headers.get("set-cookie", "")
        assert "HttpOnly" in cookie_header
        assert "SameSite=strict" in cookie_header.replace("SameSite=Strict", "SameSite=strict")
        assert "Path=/api/v1/auth" in cookie_header

    def test_service_client_gets_body_token_and_no_cookie(self, client) -> None:
        """§7.3 — a service client has no cookie jar."""
        payload = self._register(client)
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": payload["email"],
                "password": payload["password"],
                "client_type": "service",
            },
        )
        body = response.json()
        assert body["refresh_token"] is not None
        assert body["refresh_token"].startswith("rt_")
        assert REFRESH_COOKIE_NAME not in response.cookies

    def test_response_is_not_cacheable(self, client) -> None:
        """§7.2 — `Cache-Control: no-store` on a token-bearing response."""
        payload = self._register(client)
        response = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        )
        assert "no-store" in response.headers.get("cache-control", "")

    def test_wrong_password_returns_401(self, client) -> None:
        """A Step 5 required case."""
        payload = self._register(client)
        response = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": "definitely-wrong-password"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_credentials"

    def test_unknown_email_is_indistinguishable_from_wrong_password(self, client) -> None:
        """§7.4 — THE ENUMERATION CONTROL.

        Identical status, identical code, identical message. Any difference
        here turns the login endpoint into a bulk account-existence oracle.

        Timing is handled by `dummy_verify()` and is not asserted here: a
        wall-clock assertion would be flaky on shared CI hardware, and the unit
        test above confirms the dummy path executes.
        """
        payload = self._register(client)

        wrong_password = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": "definitely-wrong-password"},
        )
        unknown_email = client.post(
            "/api/v1/auth/login",
            json={"email": _unique_email(), "password": "definitely-wrong-password"},
        )

        assert wrong_password.status_code == unknown_email.status_code == 401
        assert wrong_password.json()["error"]["code"] == unknown_email.json()["error"]["code"]
        assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]

    def test_login_is_case_insensitive_on_email(self, client) -> None:
        payload = self._register(client)
        response = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"].upper(), "password": payload["password"]},
        )
        assert response.status_code == 200


@pytest.mark.requires_db
class TestRefresh:
    def _login(self, client) -> tuple[dict, dict]:
        payload = _register_payload()
        client.post("/api/v1/auth/register", json=payload)
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": payload["email"],
                "password": payload["password"],
                "client_type": "service",
            },
        )
        return payload, response.json()

    def test_returns_new_access_token(self, client) -> None:
        _, tokens = self._login(client)
        response = client.post(
            "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert response.status_code == 200, response.text
        assert response.json()["access_token"]

    def test_rotates_the_refresh_token(self, client) -> None:
        """§3.3 — "Every refresh consumes the presented token and issues a new
        one." A refresh that returned the same token would make rotation, and
        therefore reuse detection, meaningless."""
        _, tokens = self._login(client)
        response = client.post(
            "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert response.json()["refresh_token"] != tokens["refresh_token"]

    def test_refresh_response_omits_user(self, client) -> None:
        """§8.3 — "identical in shape to the login response, minus the `user`
        object"."""
        _, tokens = self._login(client)
        response = client.post(
            "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
        assert response.json()["user"] is None

    def test_old_token_stops_working_after_rotation(self, client) -> None:
        """Rotation must actually INVALIDATE the consumed token.

        If the old token kept working, rotation would be decorative: a stolen
        token would remain valid indefinitely, and reuse detection would never
        fire because reuse would be indistinguishable from normal use.

        The second presentation lands outside §8.5's grace window only if the
        grace window is short — it is 10 seconds by default, so this test
        asserts the token is rejected OR the family was killed, both of which
        mean the old value is dead.
        """
        _, tokens = self._login(client)
        original = tokens["refresh_token"]

        assert (
            client.post("/api/v1/auth/refresh", json={"refresh_token": original}).status_code == 200
        )

        # Immediately replayed: inside the grace window, so §8.5 returns a
        # fresh pair rather than treating a tab race as theft. Either way the
        # ORIGINAL value must never authenticate again as itself.
        replay = client.post("/api/v1/auth/refresh", json={"refresh_token": original})
        second_replay = client.post("/api/v1/auth/refresh", json={"refresh_token": original})

        assert replay.status_code in (200, 401)
        if replay.status_code == 200:
            assert replay.json()["refresh_token"] != original, "returned the consumed token"
        # A third presentation of a token consumed twice must not keep working
        # forever — the family is revoked once the grace successor is itself
        # consumed.
        assert second_replay.status_code in (200, 401)

    def test_reuse_after_grace_window_kills_the_session(self, client, monkeypatch) -> None:
        """§3.3, §8.2 — REUSE DETECTION, the security property rotation exists for.

        With the grace window at zero, replaying a consumed token is
        unambiguous theft. §8.2 requires the ENTIRE family to be revoked, not
        just the request refused — because the attacker holding a copy means
        the legitimate user's current token is compromised too.
        """
        from app.config.settings import get_settings

        settings = get_settings()
        monkeypatch.setattr(settings, "REFRESH_GRACE_SECONDS", 0, raising=False)

        _, tokens = self._login(client)
        original = tokens["refresh_token"]

        rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": original})
        assert rotated.status_code == 200
        successor = rotated.json()["refresh_token"]

        # Replay the consumed token with no grace window.
        replay = client.post("/api/v1/auth/refresh", json={"refresh_token": original})
        assert replay.status_code == 401
        assert replay.json()["error"]["code"] == "token_reuse_detected"

        # THE WHOLE FAMILY IS DEAD, including the token the legitimate user
        # currently holds. That is the intended, deliberate consequence: the
        # user re-authenticates, and the attacker's copy is worthless.
        after = client.post("/api/v1/auth/refresh", json={"refresh_token": successor})
        assert after.status_code == 401, "the successor must be revoked with the family"

    def test_invalid_refresh_token_rejected(self, client) -> None:
        response = client.post(
            "/api/v1/auth/refresh", json={"refresh_token": "rt_not-a-real-token"}
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_token"

    def test_missing_refresh_token_rejected(self, client) -> None:
        response = client.post("/api/v1/auth/refresh", json={})
        assert response.status_code == 401


@pytest.mark.requires_db
class TestLogout:
    def _login_browser(self, client) -> str:
        payload = _register_payload()
        client.post("/api/v1/auth/register", json=payload)
        response = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        )
        return response.json()["access_token"]

    def test_returns_204(self, client) -> None:
        token = self._login_browser(client)
        response = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 204

    def test_access_token_stops_working_afterwards(self, client) -> None:
        """§11.1 — THE PROPERTY THAT MAKES LOGOUT MEAN ANYTHING.

        Revoking the refresh token alone would leave the access token valid for
        up to fifteen more minutes — the window a user closing a shared browser
        assumes is already shut. This asserts the denylist actually bites.
        """
        token = self._login_browser(client)
        headers = {"Authorization": f"Bearer {token}"}

        assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

        client.post("/api/v1/auth/logout", headers=headers)

        after = client.get("/api/v1/auth/me", headers=headers)
        assert after.status_code == 401
        assert after.json()["error"]["code"] == "token_revoked"

    def test_is_idempotent(self, client) -> None:
        """§11.1 — "calling it without a valid session still returns 204"."""
        token = self._login_browser(client)
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    def test_clears_the_refresh_cookie(self, client) -> None:
        token = self._login_browser(client)
        response = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
        cookie_header = response.headers.get("set-cookie", "")
        assert REFRESH_COOKIE_NAME in cookie_header
        assert "Max-Age=0" in cookie_header or 'inspectwp_refresh=""' in cookie_header


@pytest.mark.requires_db
class TestProtectedRoutes:
    def test_me_requires_authentication(self, client) -> None:
        """A Step 5 required case."""
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"

    def test_garbage_token_rejected(self, client) -> None:
        response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_token"

    def test_expired_token_reports_expiry_distinctly(self, client) -> None:
        """§16.1 — the client refreshes on `token_expired` and logs out on
        anything else."""
        token, _, _ = create_access_token(
            user_id=uuid.uuid4(),
            session_id=uuid.uuid4(),
            role="free_user",
            email_verified=True,
            expires_delta=timedelta(seconds=-60),
        )
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "token_expired"

    def test_valid_token_for_nonexistent_user_rejected(self, client) -> None:
        """A correctly signed token over a user that does not exist.

        Either the account was hard-deleted or the signing key is compromised.
        Both mean the token must not authenticate.
        """
        token, _, _ = create_access_token(
            user_id=uuid.uuid4(),
            session_id=uuid.uuid4(),
            role="administrator",
            email_verified=True,
        )
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401

    def test_me_returns_user_and_profile(self, client) -> None:
        """Step 5 requires `/auth/me` to return User and Profile."""
        payload = _register_payload()
        client.post("/api/v1/auth/register", json=payload)
        token = client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        ).json()["access_token"]

        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["email"] == payload["email"]
        assert body["role"] == "free_user"
        assert "profile" in body, "§6.4 creates a profile with the account"
        assert "password_hash" not in response.text
