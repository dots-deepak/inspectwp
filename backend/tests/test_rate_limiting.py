"""Tests for rate limiting — docs/04_API/RATE_LIMITING.md.

WHAT THESE TESTS ARE FOR. A rate limiter fails in two directions and both are silent:

  * IT DOES NOT ACTUALLY LIMIT. Every request succeeds, the headers look right, and
    nobody notices until the endpoint is being abused. So the tests below exhaust
    real buckets rather than asserting on configuration.
  * IT LIMITS THE WRONG THING. A limiter keyed on something a caller controls is a
    limiter they can evade; one that catches liveness probes turns a load spike into
    an outage.

The credential-lockout tests matter most. §6 exists because generic rate limiting is
insufficient against credential stuffing: "An attacker distributing attempts across
many IP addresses stays under any per-IP limit while still attacking one account."
"""

from __future__ import annotations

import uuid

import pytest

from app.core import login_attempts, rate_limit
from app.middleware.rate_limit import bucket_for

pytestmark = pytest.mark.requires_db

PASSWORD = "correct horse battery staple"


# ── Bucket selection — §5.1 ───────────────────────────────────────────


class TestBucketSelection:
    def test_reads_and_writes_land_in_the_right_bucket(self) -> None:
        assert bucket_for("/api/v1/projects", "GET") == "read"
        assert bucket_for("/api/v1/projects", "POST") == "write"
        assert bucket_for("/api/v1/projects/abc", "PATCH") == "write"
        assert bucket_for("/api/v1/projects/abc", "DELETE") == "write"

    def test_the_specific_buckets_win_over_the_generic_ones(self) -> None:
        """§3.3 groups by COST. A scan costs a worker and somebody else's
        bandwidth; a status poll costs a Redis read. Both are `POST`/`GET` on
        `/scans`, and collapsing them into `write`/`read` would either throttle
        polling or leave scanning unbounded."""
        assert bucket_for("/api/v1/scans", "POST") == "scan"
        assert bucket_for("/api/v1/scans/abc-123/status", "GET") == "status"
        assert bucket_for("/api/v1/auth/login", "POST") == "auth"
        assert bucket_for("/api/v1/auth/password/forgot", "POST") == "auth_recovery"
        assert bucket_for("/api/v1/knowledge-base", "GET") == "knowledge_base"
        assert bucket_for("/api/v1/security-checks/HDR-001", "GET") == "knowledge_base"

    def test_health_checks_are_never_limited(self) -> None:
        """THE ONE EXEMPTION THAT IS NOT CONVENIENCE. Throttling a liveness probe
        makes the orchestrator conclude the service is dead during exactly the
        traffic spike the limiter exists to survive — and restart it."""
        assert bucket_for("/health", "GET") is None
        assert bucket_for("/health/ready", "GET") is None
        assert bucket_for("/metrics", "GET") is None

        # THE VERSIONED PATHS TOO, and this is the half the first version missed.
        # Probes exist at the root for `DOCKER.md` §10.1's container healthcheck AND
        # under `/api/v1` for `MONITORING.md` §4.2. Exempting only the root throttles
        # the monitoring system while leaving the container check working, so the
        # symptom is alerts firing rather than anything obviously broken.
        assert bucket_for("/api/v1/health", "GET") is None
        assert bucket_for("/api/v1/system/health", "GET") is None
        assert bucket_for("/api/v1/system/ready", "GET") is None

    def test_preflight_is_not_limited(self) -> None:
        """A CORS preflight is issued by the browser, not chosen by the caller.
        Limiting it breaks browsers rather than attackers."""
        assert bucket_for("/api/v1/projects", "OPTIONS") is None


# ── Limits — §5.4 ─────────────────────────────────────────────────────


class TestBucketLimits:
    def test_the_documented_numbers_are_the_configured_ones(self) -> None:
        """§5.1's table, checked field by field. A limiter with the wrong ceiling
        is indistinguishable from one with the right ceiling until it fires."""
        assert rate_limit.BUCKETS["read"].authenticated == 300
        assert rate_limit.BUCKETS["read"].unauthenticated == 60
        assert rate_limit.BUCKETS["write"].authenticated == 60
        assert rate_limit.BUCKETS["scan"].authenticated == 30
        assert rate_limit.BUCKETS["scan"].window_seconds == 3600
        assert rate_limit.BUCKETS["status"].authenticated == 600
        assert rate_limit.BUCKETS["auth"].unauthenticated == 20
        assert rate_limit.BUCKETS["auth"].window_seconds == 900
        assert rate_limit.BUCKETS["auth_recovery"].unauthenticated == 5

    def test_premium_multipliers_match_the_table(self) -> None:
        """§5.4."""
        assert rate_limit.BUCKETS["read"].premium == 600
        assert rate_limit.BUCKETS["write"].premium == 120
        assert rate_limit.BUCKETS["scan"].premium == 120

    def test_status_is_not_raised_for_premium(self) -> None:
        """§5.4 — it "is already well above any real need and raising it would only
        mask inefficient client polling"."""
        status = rate_limit.BUCKETS["status"]
        assert status.premium is None
        assert status.limit_for(authenticated=True, premium=True) == 600

    def test_an_unauthenticated_caller_gets_the_lower_ceiling(self) -> None:
        read = rate_limit.BUCKETS["read"]
        assert read.limit_for(authenticated=False, premium=False) == 60
        assert read.limit_for(authenticated=True, premium=False) == 300

    def test_a_bucket_with_no_anonymous_limit_returns_none(self) -> None:
        """`None` means "does not apply", not "zero". Returning 0 would refuse
        every anonymous request to a write endpoint before authentication could."""
        assert rate_limit.BUCKETS["write"].limit_for(authenticated=False, premium=False) is None


# ── The counter itself ────────────────────────────────────────────────


class TestSlidingWindow:
    @pytest.mark.anyio
    async def test_it_allows_up_to_the_limit_and_then_refuses(self) -> None:
        """THE TEST THAT PROVES IT LIMITS AT ALL. Everything else here checks
        configuration; this exhausts a real bucket against real Redis."""
        key = f"test:{uuid.uuid4().hex}"
        limit = rate_limit.BUCKETS["auth_recovery"].unauthenticated
        assert limit == 5

        decisions = [
            await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)
            for _ in range(limit + 2)
        ]

        assert all(d is not None for d in decisions)
        allowed = [d for d in decisions if d and d.allowed]
        refused = [d for d in decisions if d and not d.allowed]
        assert len(allowed) == limit, "the ceiling was not honoured"
        assert len(refused) == 2

    @pytest.mark.anyio
    async def test_remaining_counts_down(self) -> None:
        key = f"test:{uuid.uuid4().hex}"
        first = await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)
        second = await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)
        assert first and second
        assert second.remaining < first.remaining

    @pytest.mark.anyio
    async def test_keys_are_independent(self) -> None:
        """One caller exhausting a bucket must not refuse another. This is the
        difference between a rate limiter and an outage."""
        exhausted = f"test:{uuid.uuid4().hex}"
        for _ in range(6):
            await rate_limit.check(key=exhausted, bucket="auth_recovery", authenticated=False)

        other = await rate_limit.check(
            key=f"test:{uuid.uuid4().hex}", bucket="auth_recovery", authenticated=False
        )
        assert other and other.allowed

    @pytest.mark.anyio
    async def test_buckets_are_independent(self) -> None:
        """Exhausting `auth_recovery` must not refuse a read."""
        key = f"test:{uuid.uuid4().hex}"
        for _ in range(6):
            await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)

        read = await rate_limit.check(key=key, bucket="read", authenticated=False)
        assert read and read.allowed

    @pytest.mark.anyio
    async def test_reset_clears_both_windows(self) -> None:
        """Clearing only the current window leaves the previous one still weighting
        against the caller — a "reset" that does not reset."""
        key = f"test:{uuid.uuid4().hex}"
        for _ in range(6):
            await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)
        assert (
            await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)
        ).allowed is False

        await rate_limit.reset(key=key, bucket="auth_recovery")
        after = await rate_limit.check(key=key, bucket="auth_recovery", authenticated=False)
        assert after and after.allowed

    @pytest.mark.anyio
    async def test_an_unknown_bucket_does_not_refuse_the_request(self) -> None:
        """Failing open on a configuration mistake. A typo in a bucket name should
        not take an endpoint offline."""
        assert await rate_limit.check(key="k", bucket="nope", authenticated=True) is None


# ── Headers — §10.1 ───────────────────────────────────────────────────


class TestHeaders:
    def test_a_successful_response_carries_the_budget(self, client) -> None:
        """§10.1 — "on every rate-limited response", not only on a 429. A client
        that only learns its budget when it runs out cannot pace itself."""
        response = client.get("/api/v1/knowledge-base")
        assert response.status_code == 200
        assert response.headers["X-RateLimit-Bucket"] == "knowledge_base"
        assert int(response.headers["X-RateLimit-Limit"]) == 120
        assert int(response.headers["X-RateLimit-Remaining"]) >= 0
        assert int(response.headers["X-RateLimit-Reset"]) > 0

    def test_the_bucket_is_named(self, client) -> None:
        """§10.1 — "a developer seeing `429` on a page that issues several kinds of
        request cannot tell whether they exhausted reads, writes, or scans"."""
        assert (
            client.get("/api/v1/security-checks").headers["X-RateLimit-Bucket"] == "knowledge_base"
        )

    def test_health_carries_no_headers(self, client) -> None:
        assert "X-RateLimit-Bucket" not in client.get("/health").headers


# ── Refusal — §10.2 ───────────────────────────────────────────────────


class TestRefusal:
    def test_exhausting_a_bucket_returns_the_documented_envelope(self, client) -> None:
        """§10.2, field by field. The middleware builds this by hand because it runs
        outside the exception handlers, so nothing else keeps it in shape."""
        address = f"limit-{uuid.uuid4().hex[:10]}@example.com"

        last = None
        for _ in range(8):
            last = client.post("/api/v1/auth/password/forgot", json={"email": address})
            if last.status_code == 429:
                break

        assert last is not None and last.status_code == 429, "the bucket never fired"

        body = last.json()["error"]
        assert body["code"] == "rate_limit_exceeded"
        assert body["category"] == "business"
        assert body["details"]["bucket"] == "auth_recovery"
        assert body["details"]["limit"] == 5
        assert body["retry_after"] >= 1
        assert "timestamp" in body
        assert "documentation_url" in body

        assert last.headers["Retry-After"] == str(body["retry_after"])
        assert last.headers["X-RateLimit-Remaining"] == "0"

    def test_retry_after_is_never_zero(self, client) -> None:
        """A `Retry-After: 0` invites an immediate retry that is certain to fail."""
        address = f"limit-{uuid.uuid4().hex[:10]}@example.com"
        for _ in range(8):
            response = client.post("/api/v1/auth/password/forgot", json={"email": address})
            if response.status_code == 429:
                assert int(response.headers["Retry-After"]) >= 1
                return
        pytest.fail("the bucket never fired")


# ── Credential lockout — §6 ───────────────────────────────────────────


def _register(client) -> str:
    address = f"lock-{uuid.uuid4().hex[:12]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": PASSWORD,
            "display_name": "Lock Tester",
            "accepted_terms": True,
        },
    )
    assert response.status_code == 201, response.text
    return address


class TestCredentialLockout:
    @pytest.mark.anyio
    async def test_ten_failures_lock_the_account(self) -> None:
        """§6.1's per-email counter, driven directly.

        NOT THROUGH THE ENDPOINT, because §6.2's progressive delay would make this
        test sleep 31 seconds. The delay is covered separately, without sleeping.
        """
        email = f"lock-{uuid.uuid4().hex[:10]}@example.com"

        for _ in range(login_attempts.EMAIL_FAILURE_LIMIT - 1):
            await login_attempts.record_failure(email)
        assert (await login_attempts.is_locked(email)).locked is False

        await login_attempts.record_failure(email)
        state = await login_attempts.is_locked(email)
        assert state.locked is True
        assert state.retry_after > 0
        assert state.locked_until is not None

        await login_attempts.clear(email)

    def test_a_successful_login_clears_the_counters(self, client, monkeypatch) -> None:
        """§6.4 — "A legitimate user who mistyped a password four times is not
        penalized once they succeed."

        DRIVEN THROUGH THE ENDPOINT, WITH §6.2's DELAY PATCHED OUT. Ten real failed
        logins would sleep 31 seconds, and a test that slow gets deleted by the first
        person in a hurry. The delay is verified separately as a table; what this
        needs is the real login path, counters and all.
        """
        monkeypatch.setattr("app.core.login_attempts.PROGRESSIVE_DELAY", {})
        address = _register(client)

        for _ in range(4):
            assert (
                client.post(
                    "/api/v1/auth/login", json={"email": address, "password": "wrong-one"}
                ).status_code
                == 401
            )

        assert (
            client.post(
                "/api/v1/auth/login", json={"email": address, "password": PASSWORD}
            ).status_code
            == 200
        )

        # Six more failures must not lock — the counter restarted at zero, so this
        # is four short of the threshold rather than at it.
        for _ in range(6):
            client.post("/api/v1/auth/login", json={"email": address, "password": "wrong-one"})

        assert (
            client.post(
                "/api/v1/auth/login", json={"email": address, "password": PASSWORD}
            ).status_code
            == 200
        ), "the successful login did not clear the counters"

    def test_a_locked_account_is_refused_before_the_password_is_checked(
        self, client, monkeypatch
    ) -> None:
        """§6.3 — 429 `too_many_attempts`, not 401.

        THE CORRECT PASSWORD IS ALSO REFUSED, which is what proves the check runs
        BEFORE verification. If it ran after, a locked-out user supplying the right
        password would be let straight in and the lockout would protect nothing.
        """
        monkeypatch.setattr("app.core.login_attempts.PROGRESSIVE_DELAY", {})
        address = _register(client)

        for _ in range(login_attempts.EMAIL_FAILURE_LIMIT):
            client.post("/api/v1/auth/login", json={"email": address, "password": "wrong-one"})

        response = client.post("/api/v1/auth/login", json={"email": address, "password": PASSWORD})
        assert response.status_code == 429, response.text
        assert response.json()["error"]["code"] == "too_many_attempts"
        assert response.json()["error"]["retry_after"] > 0

    def test_the_progressive_delay_matches_the_table(self) -> None:
        """§6.2. Checked as a table rather than by sleeping — a test that waited
        31 seconds to prove this would be deleted by the first person in a hurry."""
        assert login_attempts.delay_for(1) == 0
        assert login_attempts.delay_for(4) == 0
        assert login_attempts.delay_for(5) == 1
        assert login_attempts.delay_for(6) == 2
        assert login_attempts.delay_for(7) == 4
        assert login_attempts.delay_for(8) == 8
        assert login_attempts.delay_for(9) == 16
        # 10 is a lockout, not a delay.
        assert login_attempts.delay_for(10) == 0

    @pytest.mark.anyio
    async def test_email_keys_are_hashed(self) -> None:
        """§6.1 — "so that a Redis disclosure does not yield a list of registered
        addresses"."""
        email = "priya@agency.example"
        digest = rate_limit.hash_email(email)

        assert email not in digest
        assert "@" not in digest
        assert len(digest) == 32

    @pytest.mark.anyio
    async def test_hashing_is_case_and_whitespace_insensitive(self) -> None:
        """`Priya@Example.com` and `priya@example.com` are one account and must
        share one counter — otherwise capitalising a letter resets the lockout."""
        assert rate_limit.hash_email("  Priya@Example.COM ") == rate_limit.hash_email(
            "priya@example.com"
        )


# ── Recovery endpoints — §6.5 ─────────────────────────────────────────


class TestRecoveryLimits:
    def test_the_per_email_limit_still_returns_202(self, client) -> None:
        """§6.5 — THE SUBTLE ONE.

        "Both endpoints return `202 Accepted` with a non-disclosing message even
        when rate limited by email, so the response cannot be used to determine
        whether an address is registered." A 429 keyed on the email would confirm
        that this address had been asked about five times, which is only
        interesting if it belongs to somebody.

        The per-IP limit DOES return 429 — that one discloses nothing about any
        particular address.
        """
        address = _register(client)

        # Same address, from the same IP. The IP bucket is 5/hour too, so this
        # asserts the shape of whichever fires — and neither may leak existence.
        statuses = set()
        for _ in range(7):
            response = client.post("/api/v1/auth/password/forgot", json={"email": address})
            statuses.add(response.status_code)
            if response.status_code == 202:
                assert response.json() == {
                    "message": (
                        "If an account exists for that address, a reset link has been sent."
                    )
                }

        assert statuses <= {202, 429}, statuses

    def test_a_known_and_unknown_address_are_still_indistinguishable(self, client) -> None:
        """The property the whole endpoint exists to preserve, re-checked now that
        a limiter sits in front of it. A limiter that fired for registered
        addresses only would be a perfect existence oracle."""
        known = _register(client)
        unknown = f"nobody-{uuid.uuid4().hex[:10]}@example.com"

        first = client.post("/api/v1/auth/password/forgot", json={"email": known})
        second = client.post("/api/v1/auth/password/forgot", json={"email": unknown})

        assert first.status_code == second.status_code

        # `request_id` and `timestamp` differ per request by design, so the
        # comparison is of everything that carries meaning about the ADDRESS.
        def comparable(response) -> object:
            body = response.json()
            if "error" in body:
                return {
                    k: v for k, v in body["error"].items() if k not in ("request_id", "timestamp")
                }
            return body

        assert comparable(first) == comparable(second)
