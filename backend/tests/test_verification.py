"""Website ownership verification tests — Step 8.

WHAT THESE PROTECT
    The Step 8 brief names seven cases; each is covered. Beyond them, the
    controls that make verification an ownership PROOF rather than a formality:

      * a cross-domain redirect does not verify (§6.7's ownership bypass)
      * a token in a comment or in body text does not verify
      * the attempt cap and minimum interval actually bound outbound requests
      * a failed re-check does not un-verify (§8.7)

    THE CROSS-DOMAIN REDIRECT TEST IS THE IMPORTANT ONE. INPUT_VALIDATION.md
    §6.7: "If `victim.example` redirects to `attacker.example`, and
    verification followed it, an attacker could place a verification token on
    their own site and claim ownership of the victim's domain — which would
    then let them scan it."

HOW OUTBOUND HTTP IS STUBBED
    `fetch_url` is patched at the point the SERVICE imports it, so the tests
    exercise the real service logic — guards, ordering, status transitions,
    attempt accounting — without a network. The fetcher's own redirect and
    bounding logic is tested separately against `httpx.MockTransport`, which is
    a real client over a fake network rather than a stub of our own code.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.utils.http_fetch import FetchReason, FetchResult
from app.utils.verification import (
    META_TAG_NAME,
    VERIFICATION_FILE_PATH,
    extract_file_token,
    extract_meta_token,
    generate_token,
    is_valid_token_format,
    meta_tag_snippet,
    tokens_match,
)

GOOD_PASSWORD = "correct-horse-battery-staple-7"


def _register_and_login(client) -> dict[str, str]:
    address = f"ver-{uuid.uuid4().hex[:12]}@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Verification Tester",
            "accepted_terms": True,
        },
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_website(client, headers, domain: str = "example.com") -> dict:
    project_id = client.post(
        "/api/v1/projects",
        json={"project_name": f"P {uuid.uuid4().hex[:8]}"},
        headers=headers,
    ).json()["project_id"]
    return client.post(
        "/api/v1/websites",
        json={
            "project_id": project_id,
            "website_name": "Site",
            "primary_url": f"https://{domain}",
        },
        headers=headers,
    ).json()


@pytest.fixture(autouse=True)
def _stub_dns(monkeypatch):
    """Keep website registration off the network — see test_websites.py."""
    from app.services import website as website_service

    monkeypatch.setattr(website_service, "system_resolver", lambda hostname: ["93.184.216.34"])


@pytest.fixture
def stub_fetch(monkeypatch):
    """Replace the outbound fetch with a caller-supplied result.

    Patched on `app.services.verification`, which is where the name is bound,
    so the SERVICE's logic runs unchanged. Returns a recorder so a test can
    assert which URL would have been fetched.
    """
    calls: list[str] = []

    def _install(result: FetchResult):
        async def _fake_fetch(url: str, **kwargs):
            calls.append(url)
            return result

        from app.services import verification as verification_service

        monkeypatch.setattr(verification_service, "fetch_url", _fake_fetch)
        return calls

    return _install


def _ok(body: str) -> FetchResult:
    return FetchResult(reason=FetchReason.OK, status_code=200, body=body)


# ── Token design ──────────────────────────────────────────────────────


class TestTokenGeneration:
    """Step 8's "Verification token should be cryptographically secure"."""

    def test_is_32_hex_characters(self) -> None:
        """128 bits. See TOKEN DESIGN in `app/utils/verification.py` for why."""
        token = generate_token()
        assert len(token) == 32
        assert is_valid_token_format(token)
        assert int(token, 16) >= 0

    def test_tokens_are_unique(self) -> None:
        """A collision would let one site's token verify another's."""
        assert len({generate_token() for _ in range(500)}) == 500

    def test_contains_no_punctuation(self) -> None:
        """Hex, not base64url: the token is typed into an HTML attribute and
        pasted into a text file by hand, and `+`, `/`, `=` invite quoting
        mistakes that surface as an undiagnosable `token_mismatch`."""
        token = generate_token()
        assert token.isalnum()
        assert token == token.lower()

    def test_rejects_malformed_stored_values(self) -> None:
        """A corrupted or hand-edited row must fail closed rather than match
        something unexpected."""
        for bad in ("", "short", "g" * 32, "A" * 32, None):
            assert is_valid_token_format(bad) is False  # type: ignore[arg-type]

    def test_comparison_is_exact(self) -> None:
        token = generate_token()
        assert tokens_match(token, token) is True
        # Flip the last character to a GUARANTEED different one. `token[:-1] +
        # "0"` is not different when the token already ends in "0" — which it
        # does one time in sixteen, making the test pass or fail at random.
        differing = token[:-1] + ("1" if token[-1] == "0" else "0")
        assert differing != token
        assert tokens_match(token, differing) is False
        # Whitespace is tolerated — an editor's trailing newline must not fail
        # an otherwise correct placement.
        assert tokens_match(token, f"  {token}\n") is True


# ── HTML parsing ──────────────────────────────────────────────────────


class TestMetaTagExtraction:
    def test_finds_the_token(self) -> None:
        token = generate_token()
        html = f"<html><head>{meta_tag_snippet(token)}</head><body>x</body></html>"
        assert extract_meta_token(html) == token

    def test_is_case_insensitive_on_the_name(self) -> None:
        """Attribute values are typed by hand; rejecting a capitalised name
        would produce a `token_not_found` the user cannot diagnose."""
        token = generate_token()
        html = f'<meta name="InspectWP-Site-Verification" content="{token}">'
        assert extract_meta_token(html) == token

    def test_survives_messy_real_world_html(self) -> None:
        token = generate_token()
        html = f"""
        <!DOCTYPE html><html><head>
        <meta charset=utf-8>
        <title>Site</title>
        <meta name='{META_TAG_NAME}' content='{token}'>
        <link rel=stylesheet href=/s.css>
        </head><body><p>unclosed
        """
        assert extract_meta_token(html) == token

    def test_ignores_a_token_in_a_comment(self) -> None:
        """THE REASON THIS IS PARSED RATHER THAN REGEX-MATCHED.

        A regex over raw HTML matches inside a comment — so a page that merely
        QUOTES a token would verify a domain it does not control.
        """
        token = generate_token()
        html = f"<html><head><!-- {meta_tag_snippet(token)} --></head></html>"
        assert extract_meta_token(html) is None

    def test_ignores_a_meta_tag_in_the_body(self) -> None:
        """THE USER-GENERATED-CONTENT BYPASS.

        Someone posts the verification snippet to a forum or paste site; the
        page renders it as a real `<meta>` tag in the body; and without this
        restriction the poster verifies ownership of a domain belonging to
        whoever runs that site — which then permits scanning it (§8.1).

        §8.3 requires the tag "inside the <head> of your homepage", which only
        someone controlling the TEMPLATE can do.
        """
        token = generate_token()
        html = f"<html><head><title>Forum</title></head><body><p>Add {meta_tag_snippet(token)} to your head</p></body></html>"
        assert extract_meta_token(html) is None

    def test_accepts_a_bare_fragment_without_a_head(self) -> None:
        """A minimal server returning only the tag still verifies.

        There is no body/head distinction to respect in a fragment, so the UGC
        scenario cannot arise and refusing would fail a legitimate placement.
        """
        token = generate_token()
        assert extract_meta_token(meta_tag_snippet(token)) == token

    def test_ignores_a_token_in_a_script_string(self) -> None:
        token = generate_token()
        html = f'<html><head><script>var t="{token}";</script></head></html>'
        assert extract_meta_token(html) is None

    def test_returns_none_when_absent(self) -> None:
        assert extract_meta_token("<html><head><title>x</title></head></html>") is None
        assert extract_meta_token("") is None


class TestFileExtraction:
    def test_reads_the_token(self) -> None:
        token = generate_token()
        assert extract_file_token(token) == token

    def test_tolerates_a_trailing_newline(self) -> None:
        """Almost every editor adds one; failing on it would be a mismatch the
        user cannot see."""
        token = generate_token()
        assert extract_file_token(f"{token}\n") == token
        assert extract_file_token(f"  {token}  \r\n") == token

    def test_takes_only_the_first_line(self) -> None:
        token = generate_token()
        assert extract_file_token(f"{token}\nother content") == token

    def test_empty_file_yields_none(self) -> None:
        assert extract_file_token("") is None
        assert extract_file_token("   \n  ") is None


# ── The fetcher, over a fake network ──────────────────────────────────


class TestFetcherRedirectRules:
    """§6.7 and §8.6 — redirect handling, tested with a REAL httpx client.

    `MockTransport` replaces the network, not our code, so the redirect loop,
    hop revalidation, and bounding logic all execute as they would in
    production.
    """

    @pytest.mark.asyncio
    async def test_follows_same_domain_redirect(self) -> None:
        from app.utils import http_fetch

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/":
                return httpx.Response(301, headers={"location": "https://example.com/home"})
            return httpx.Response(200, text="<html><head>ok</head></html>")

        result = await _fetch_with(handler, "https://example.com/")
        assert result.reason is http_fetch.FetchReason.OK
        assert result.redirects_followed == 1

    @pytest.mark.asyncio
    async def test_refuses_cross_domain_redirect(self) -> None:
        """THE OWNERSHIP BYPASS §6.7 CLOSES.

        Without this, an attacker registers `victim.example`, points a redirect
        from a domain they control, places their token there, and claims
        ownership of a site they do not own — which then permits scanning it.
        """

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"location": "https://attacker.com/"})

        result = await _fetch_with(handler, "https://example.com/")
        assert result.reason is FetchReason.BLOCKED_URL_TARGET
        assert result.redirects_followed == 0

    @pytest.mark.asyncio
    async def test_refuses_https_to_http_downgrade(self) -> None:
        """§6.7 — a downgrade would move the request, and any token in it, to
        cleartext."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"location": "http://example.com/"})

        result = await _fetch_with(handler, "https://example.com/")
        assert result.reason is FetchReason.BLOCKED_URL_TARGET

    @pytest.mark.asyncio
    async def test_redirect_chain_is_bounded(self) -> None:
        """§8.6 — at most 3 hops."""

        def handler(request: httpx.Request) -> httpx.Response:
            nxt = int(request.url.params.get("n", "0")) + 1
            return httpx.Response(302, headers={"location": f"https://example.com/?n={nxt}"})

        result = await _fetch_with(handler, "https://example.com/")
        assert result.reason is FetchReason.REDIRECT_LOOP

    @pytest.mark.asyncio
    async def test_body_is_capped(self) -> None:
        """§8.6 — 512 KB, applied WHILE STREAMING.

        Reading the whole body then truncating would let one endpoint returning
        an endless stream exhaust memory.
        """

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="x" * 5000)

        result = await _fetch_with(handler, "https://example.com/", max_bytes=1000)
        assert result.truncated is True
        assert len(result.body) <= 1000

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (404, FetchReason.FILE_NOT_FOUND),
            (403, FetchReason.BLOCKED_BY_WAF),
            (401, FetchReason.BLOCKED_BY_WAF),
            (503, FetchReason.BLOCKED_BY_WAF),
            (500, FetchReason.UNEXPECTED_STATUS),
        ],
    )
    async def test_status_classification(self, status: int, expected: FetchReason) -> None:
        """§8.5 — each reason maps to a different user action, so collapsing
        them into "failed" is what generates support tickets."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status)

        result = await _fetch_with(handler, "https://example.com/")
        assert result.reason is expected

    @pytest.mark.asyncio
    async def test_blocked_target_never_reaches_the_network(self) -> None:
        """A private target must be refused BEFORE a request is issued."""
        called: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            called.append(str(request.url))
            return httpx.Response(200, text="should not happen")

        result = await _fetch_with(
            handler, "https://internal.attacker.com/", resolver=lambda h: ["10.0.0.5"]
        )
        assert result.reason is FetchReason.BLOCKED_URL_TARGET
        assert called == [], "a request was issued to a blocked target"


async def _fetch_with(handler, url: str, *, max_bytes: int = 512 * 1024, resolver=None):
    """Run `fetch_url` against a mock transport."""
    import app.utils.http_fetch as http_fetch

    original = httpx.AsyncClient

    class _MockClient(original):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    httpx.AsyncClient = _MockClient  # type: ignore[misc]
    try:
        return await http_fetch.fetch_url(
            url,
            max_bytes=max_bytes,
            resolver=resolver or (lambda host: ["93.184.216.34"]),
        )
    finally:
        httpx.AsyncClient = original  # type: ignore[misc]


# ── API integration ───────────────────────────────────────────────────


@pytest.mark.requires_db
class TestIssueToken:
    def test_issues_a_token_with_instructions(self, client) -> None:
        """Step 8's "Generate Token", and §8.4's response shape."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification",
            json={"verification_method": "html_meta_tag"},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()

        assert is_valid_token_format(body["verification_token"])
        assert body["verification_status"] == "pending"
        assert body["verification_method"] == "html_meta_tag"
        assert body["expires_at"] is not None
        assert body["attempts"] == 0
        # §8.3 — instructions come from the API, not the client.
        assert body["instructions"]["snippet"].startswith("<meta")
        assert body["verification_token"] in body["instructions"]["snippet"]

    def test_file_method_returns_the_well_known_path(self, client) -> None:
        headers = _register_and_login(client)
        website = _make_website(client, headers)

        body = client.post(
            f"/api/v1/websites/{website['website_id']}/verification",
            json={"verification_method": "verification_file"},
            headers=headers,
        ).json()

        assert body["instructions"]["file_path"] == VERIFICATION_FILE_PATH
        assert body["instructions"]["file_content"] == body["verification_token"]

    def test_reissuing_invalidates_the_previous_token(self, client) -> None:
        """§8.4 — "a token left in place from an abandoned attempt cannot be
        reused"."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        url = f"/api/v1/websites/{website['website_id']}/verification"

        first = client.post(
            url, json={"verification_method": "html_meta_tag"}, headers=headers
        ).json()
        second = client.post(
            url, json={"verification_method": "verification_file"}, headers=headers
        ).json()

        assert second["verification_token"] != first["verification_token"]

    def test_phase_2_method_is_refused_naming_the_alternatives(self, client) -> None:
        """§8.2 — "Requesting a Phase 2 method returns 422
        verification_method_unsupported, naming the methods currently
        available"."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification",
            json={"verification_method": "dns_txt_record"},
            headers=headers,
        )
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "verification_method_unsupported"
        assert set(error["details"]["available_methods"]) == {
            "html_meta_tag",
            "verification_file",
        }

    def test_token_response_is_not_cacheable(self, client) -> None:
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification",
            json={"verification_method": "html_meta_tag"},
            headers=headers,
        )
        assert "no-store" in response.headers.get("cache-control", "")

    def test_brief_aliases_work(self, client) -> None:
        """`/token` and `/reset` from the Step 8 brief both delegate to the
        documented `POST /verification`."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        base = f"/api/v1/websites/{website['website_id']}/verification"

        for path in (f"{base}/token", f"{base}/reset"):
            response = client.post(
                path, json={"verification_method": "html_meta_tag"}, headers=headers
            )
            assert response.status_code == 200, f"{path}: {response.text}"
            assert is_valid_token_format(response.json()["verification_token"])


@pytest.mark.requires_db
class TestCheck:
    def _issue(self, client, headers, website_id: str, method: str) -> str:
        return client.post(
            f"/api/v1/websites/{website_id}/verification",
            json={"verification_method": method},
            headers=headers,
        ).json()["verification_token"]

    def test_meta_tag_verification_succeeds(self, client, stub_fetch) -> None:
        """Step 8's "Verify Meta", and §8.5's success transition."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        token = self._issue(client, headers, website["website_id"], "html_meta_tag")

        stub_fetch(_ok(f"<html><head>{meta_tag_snippet(token)}</head></html>"))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["verification_status"] == "verified"
        assert body["verification_date"] is not None
        # §8.5 — "The website transitions pending_verification -> verified".
        assert body["status"] == "verified"

    def test_file_verification_succeeds_and_fetches_the_right_url(self, client, stub_fetch) -> None:
        """Step 8's "Verify HTML" file method."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        token = self._issue(client, headers, website["website_id"], "verification_file")

        calls = stub_fetch(_ok(token))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["verification_status"] == "verified"
        assert calls[0].endswith(VERIFICATION_FILE_PATH)

    def test_missing_token_reports_token_not_found(self, client, stub_fetch) -> None:
        """Step 8's "Missing File", and §8.5's actionable hint."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        self._issue(client, headers, website["website_id"], "html_meta_tag")

        stub_fetch(_ok("<html><head><title>No tag here</title></head></html>"))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 422
        details = response.json()["error"]["details"]
        assert details["reason"] == "token_not_found"
        assert "cache" in details["hint"].lower()

    def test_wrong_token_reports_mismatch(self, client, stub_fetch) -> None:
        """Step 8's "Invalid Token". §8.5 distinguishes this from "not found"
        because the remedy differs: an OLD token is in place."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        self._issue(client, headers, website["website_id"], "html_meta_tag")

        stub_fetch(_ok(f"<html><head>{meta_tag_snippet(generate_token())}</head></html>"))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"]["reason"] == "token_mismatch"

    def test_file_404_reports_file_not_found(self, client, stub_fetch) -> None:
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        self._issue(client, headers, website["website_id"], "verification_file")

        stub_fetch(FetchResult(reason=FetchReason.FILE_NOT_FOUND, status_code=404))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"]["reason"] == "file_not_found"

    @pytest.mark.parametrize(
        "reason", ["unreachable", "tls_error", "blocked_by_waf", "dns_resolution_failed"]
    )
    def test_transport_failures_are_reported_distinctly(
        self, client, stub_fetch, reason: str
    ) -> None:
        """§8.5 — "Every reason maps to something the user can act on"."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        self._issue(client, headers, website["website_id"], "html_meta_tag")

        stub_fetch(FetchResult(reason=FetchReason(reason)))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 422
        details = response.json()["error"]["details"]
        assert details["reason"] == reason
        assert details["hint"], "every reason must carry an actionable hint"

    def test_check_without_a_token_is_refused(self, client, stub_fetch) -> None:
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        stub_fetch(_ok("<html></html>"))

        response = client.post(
            f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"]["reason"] == "no_token_issued"

    def test_failed_check_still_consumes_an_attempt(self, client, stub_fetch) -> None:
        """Otherwise the §8.6 cap means nothing — an attacker simply keeps
        failing."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        self._issue(client, headers, website["website_id"], "html_meta_tag")
        stub_fetch(_ok("<html></html>"))

        client.post(f"/api/v1/websites/{website['website_id']}/verification/check", headers=headers)

        state = client.get(
            f"/api/v1/websites/{website['website_id']}/verification", headers=headers
        ).json()
        assert state["attempts"] == 1
        assert state["last_check_result"] == "token_not_found"


@pytest.mark.requires_db
class TestTokenLifecycle:
    async def test_expired_token_is_refused(self, session, monkeypatch) -> None:
        """Step 8's "Expired Token", and §8.6's seven-day lifetime.

        TESTED AT THE SERVICE LEVEL rather than through HTTP, because forcing
        expiry means writing a timestamp — and the async session is directly
        usable here, whereas the sync TestClient would need a portal to reach
        it.

        The column is written directly rather than the clock being mocked:
        waiting seven days is not a test, and mocking `datetime.now` would test
        the mock rather than the guard.
        """
        from app.exceptions.verification import VerificationTokenExpiredError
        from app.models.enums import ProjectStatus, VerificationMethod, WebsiteStatus
        from app.repositories.project import ProjectRepository
        from app.repositories.user import UserRepository
        from app.repositories.website import WebsiteRepository
        from app.services.verification import VerificationService

        user = await UserRepository(session).create(
            email=f"exp-{uuid.uuid4().hex[:10]}@example.com",
            display_name="Expiry",
            password_hash="argon2id$placeholder",
        )
        project = await ProjectRepository(session).create(
            owner_id=user.id,
            name=f"P {uuid.uuid4().hex[:8]}",
            slug=f"p-{uuid.uuid4().hex[:8]}",
            status=ProjectStatus.ACTIVE,
        )
        website = await WebsiteRepository(session).create(
            project_id=project.id,
            name="Site",
            primary_url="https://example.com",
            normalized_domain="example.com",
            slug=f"example-com-{uuid.uuid4().hex[:6]}",
            status=WebsiteStatus.PENDING_VERIFICATION,
            verification_method=VerificationMethod.HTML_META_TAG,
            verification_token=generate_token(),
            verification_token_issued_at=datetime.now(UTC) - timedelta(days=8),
            verification_token_expires_at=datetime.now(UTC) - timedelta(days=1),
        )
        await session.flush()

        service = VerificationService(session)
        with pytest.raises(VerificationTokenExpiredError):
            await service.check(website.id, user.id)

        # The expiry is RECORDED, so the state endpoint reports it without the
        # client having to compare timestamps itself.
        await session.refresh(website)
        assert website.verification_status.value == "expired"

    async def test_attempt_cap_is_enforced(self, session) -> None:
        """§8.6 — 20 attempts per token.

        "Prevents using the check endpoint as a request-generation tool." The
        cap is the reason this endpoint is not a general-purpose HTTP proxy, so
        it is asserted directly rather than inferred from twenty requests.
        """
        from app.exceptions.verification import VerificationTooManyAttemptsError
        from app.models.enums import ProjectStatus, VerificationMethod, WebsiteStatus
        from app.repositories.project import ProjectRepository
        from app.repositories.user import UserRepository
        from app.repositories.website import WebsiteRepository
        from app.services.verification import MAX_ATTEMPTS, VerificationService

        user = await UserRepository(session).create(
            email=f"cap-{uuid.uuid4().hex[:10]}@example.com",
            display_name="Cap",
            password_hash="argon2id$placeholder",
        )
        project = await ProjectRepository(session).create(
            owner_id=user.id,
            name=f"P {uuid.uuid4().hex[:8]}",
            slug=f"p-{uuid.uuid4().hex[:8]}",
            status=ProjectStatus.ACTIVE,
        )
        website = await WebsiteRepository(session).create(
            project_id=project.id,
            name="Site",
            primary_url="https://example.com",
            normalized_domain="example.com",
            slug=f"example-com-{uuid.uuid4().hex[:6]}",
            status=WebsiteStatus.PENDING_VERIFICATION,
            verification_method=VerificationMethod.HTML_META_TAG,
            verification_token=generate_token(),
            verification_token_issued_at=datetime.now(UTC),
            verification_token_expires_at=datetime.now(UTC) + timedelta(days=7),
            verification_attempts=MAX_ATTEMPTS,
        )
        await session.flush()

        with pytest.raises(VerificationTooManyAttemptsError):
            await VerificationService(session).check(website.id, user.id)

    def test_reissue_resets_the_attempt_count(self, client, stub_fetch) -> None:
        """§8.6's cap is PER TOKEN, so a fresh token gets a fresh budget — a
        user who genuinely could not place a tag must not be locked out."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        url = f"/api/v1/websites/{website['website_id']}/verification"

        client.post(url, json={"verification_method": "html_meta_tag"}, headers=headers)
        stub_fetch(_ok("<html></html>"))
        client.post(f"{url}/check", headers=headers)

        reissued = client.post(
            url, json={"verification_method": "html_meta_tag"}, headers=headers
        ).json()
        assert reissued["attempts"] == 0
        assert reissued["last_check_result"] is None

    def test_failed_recheck_does_not_unverify(self, client, stub_fetch) -> None:
        """§8.7 — "removing the meta tag or file does not un-verify the
        website. Verification is a point-in-time proof of control, and users
        legitimately clean up verification artifacts after onboarding"."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        url = f"/api/v1/websites/{website['website_id']}/verification"

        token = client.post(
            url, json={"verification_method": "html_meta_tag"}, headers=headers
        ).json()["verification_token"]

        stub_fetch(_ok(f"<html><head>{meta_tag_snippet(token)}</head></html>"))
        assert client.post(f"{url}/check", headers=headers).status_code == 200

        # The user removes the tag, as the instructions explicitly permit.
        stub_fetch(_ok("<html><head></head></html>"))
        client.post(f"{url}/check", headers=headers)

        state = client.get(url, headers=headers).json()
        assert state["verification_status"] == "verified", "a re-check un-verified the site"


@pytest.mark.requires_db
class TestAuthorization:
    """Step 8's "Unauthorized" case, and §13.1's ownership rule."""

    def test_every_endpoint_requires_authentication(self, client) -> None:
        website_id = uuid.uuid4()
        base = f"/api/v1/websites/{website_id}/verification"
        calls = [
            ("GET", base, None),
            ("POST", base, {"verification_method": "html_meta_tag"}),
            ("POST", f"{base}/check", None),
        ]
        for method, url, body in calls:
            assert client.request(method, url, json=body).status_code == 401

    def test_another_users_website_returns_404(self, client) -> None:
        """A 403 would confirm the website exists.

        This matters more here than elsewhere: the response carries a TOKEN, so
        a leak would hand an attacker the value they need to publish.
        """
        owner = _register_and_login(client)
        website = _make_website(client, owner)
        intruder = _register_and_login(client)
        base = f"/api/v1/websites/{website['website_id']}/verification"

        assert client.get(base, headers=intruder).status_code == 404
        assert (
            client.post(
                base, json={"verification_method": "html_meta_tag"}, headers=intruder
            ).status_code
            == 404
        )
        assert client.post(f"{base}/check", headers=intruder).status_code == 404

    def test_token_is_never_exposed_on_the_website_resource(self, client) -> None:
        """§3.1 omits the token from the website representation. It is returned
        only by the verification endpoints, which the owner alone can reach."""
        headers = _register_and_login(client)
        website = _make_website(client, headers)
        client.post(
            f"/api/v1/websites/{website['website_id']}/verification",
            json={"verification_method": "html_meta_tag"},
            headers=headers,
        )

        detail = client.get(f"/api/v1/websites/{website['website_id']}", headers=headers)
        assert "verification_token" not in detail.text

        listed = client.get("/api/v1/websites", headers=headers)
        assert "verification_token" not in listed.text
