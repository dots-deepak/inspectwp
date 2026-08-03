"""Website management tests — Step 7.

WHAT THESE PROTECT
    The Step 7 brief names eleven cases; each is covered. Beyond them, this
    file carries the assertions docs/04_API/websites.md §17 singles out:

        "The DNS-based blocking and scan-time revalidation tests are the two
        most important in this document. They are the automated evidence that
        InspectWP cannot be used as an SSRF proxy, and they must fail the build
        if broken."

    Scan-time revalidation belongs to the scanner. Registration-time DNS
    blocking is here, in `TestDnsBlocking`, and it uses an INJECTED RESOLVER —
    so it tests the blocking logic rather than the state of somebody's DNS.
"""

from __future__ import annotations

import uuid

import pytest

from app.utils.url import (
    UrlRejection,
    UrlValidationError,
    domain_to_slug,
    is_blocked_address,
    normalize_url,
    validate_target,
)

GOOD_PASSWORD = "correct-horse-battery-staple-7"


def _register_and_login(client) -> dict[str, str]:
    address = f"web-{uuid.uuid4().hex[:12]}@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Website Tester",
            "accepted_terms": True,
        },
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_project(client, headers, name: str | None = None) -> str:
    response = client.post(
        "/api/v1/projects",
        json={"project_name": name or f"Project {uuid.uuid4().hex[:8]}"},
        headers=headers,
    )
    return response.json()["project_id"]


def _create_website(client, headers, project_id: str, url: str, name: str = "Site"):
    return client.post(
        "/api/v1/websites",
        json={"project_id": project_id, "website_name": name, "primary_url": url},
        headers=headers,
    )


@pytest.fixture(autouse=True)
def _stub_dns(monkeypatch):
    """Resolve every hostname to a public address, except where a test says otherwise.

    WITHOUT THIS, every registration test depends on live DNS: slow, flaky in
    CI, and silently passing if the network is unavailable and the resolver
    happens to error in a way the code tolerates.

    Tests that need a SPECIFIC resolution override `WebsiteService`'s resolver
    directly, which is the seam the service exposes for exactly this.
    """
    from app.services import website as website_service

    # 93.184.216.34 — a genuinely routable public address.
    #
    # NOT 203.0.113.10, which the documentation uses in its examples: Python
    # 3.12+ classifies TEST-NET-3 (203.0.113.0/24) as private, because it is a
    # DOCUMENTATION range reserved by RFC 5737 and is not routable. Blocking it
    # is correct behaviour, which makes it unusable as a test fixture.
    monkeypatch.setattr(website_service, "system_resolver", lambda hostname: ["93.184.216.34"])


# ── Pure unit tests: normalization ────────────────────────────────────


class TestNormalization:
    """§6.1's pipeline and §17's normalization assertions."""

    def test_full_pipeline(self) -> None:
        """§6.1's worked example, end to end."""
        result = normalize_url("  HTTPS://WWW.Example.COM:443/index.php?utm_source=x#top  ")
        assert result.primary_url == "https://www.example.com"
        assert result.normalized_domain == "www.example.com"
        assert result.display_url == "HTTPS://WWW.Example.COM:443/index.php?utm_source=x#top"

    def test_is_idempotent(self) -> None:
        """§17 — "Normalizing a normalized URL is a no-op".

        Normalization runs at registration and could run again in a migration
        or a repair script; a non-idempotent pipeline would rewrite identities.
        """
        once = normalize_url("https://example.com/")
        twice = normalize_url(once.primary_url)
        assert once.primary_url == twice.primary_url == "https://example.com"

    def test_trailing_slash_and_default_port_dropped(self) -> None:
        for candidate in (
            "https://example.com",
            "https://example.com/",
            "https://example.com:443/",
        ):
            assert normalize_url(candidate).primary_url == "https://example.com"

    def test_query_and_fragment_dropped(self) -> None:
        """§6.2 — "A query string identifies a page, not a site"."""
        result = normalize_url("https://example.com/?utm_source=newsletter#section")
        assert result.primary_url == "https://example.com"

    def test_www_is_preserved(self) -> None:
        """§17 and §6.2 — `example.com` and `www.example.com` stay SEPARATE.

        "They can legitimately serve different content, present different
        certificates, and carry different security headers — collapsing them
        would produce findings attributed to a host that was never scanned."
        """
        assert normalize_url("https://example.com").normalized_domain == "example.com"
        assert normalize_url("https://www.example.com").normalized_domain == "www.example.com"

    def test_scheme_is_not_upgraded(self) -> None:
        """§17 and §6.2 — `http://` is NOT silently upgraded.

        "SSL-001 HTTPS Not Enabled is a Critical finding. Silently upgrading
        the scheme at registration would suppress the single most important
        finding the scanner produces."
        """
        assert normalize_url("http://example.com").primary_url == "http://example.com"

    def test_idn_becomes_punycode(self) -> None:
        """§17 — "`münchen.example` is stored as punycode"."""
        result = normalize_url("https://münchen.example.com")
        assert result.normalized_domain.startswith("xn--")
        assert "münchen" not in result.primary_url

    def test_path_is_preserved(self) -> None:
        """§6.3 — "path-scoped sites are permitted"."""
        assert normalize_url("https://example.com/subsite").primary_url == (
            "https://example.com/subsite"
        )

    def test_trailing_dot_is_stripped(self) -> None:
        """§6.9 — a trailing dot is a valid FQDN terminator that a denylist
        string comparison would miss."""
        assert normalize_url("https://example.com.").normalized_domain == "example.com"


class TestRejectedUrlClasses:
    """§6.3's rejected table — §17: "Each row returns the documented field code"."""

    def _reject(self, url: str) -> UrlValidationError:
        with pytest.raises(UrlValidationError) as exc:
            validate_target(normalize_url(url))
        return exc.value

    @pytest.mark.parametrize(
        "url", ["ftp://example.com", "file:///etc/passwd", "gopher://example.com"]
    )
    def test_unsupported_scheme(self, url: str) -> None:
        """An ALLOW-LIST, not a denylist — a denylist misses whatever the HTTP
        library supports next."""
        with pytest.raises(UrlValidationError) as exc:
            normalize_url(url)
        assert exc.value.code == UrlRejection.INVALID_URL_SCHEME

    @pytest.mark.parametrize("url", ["https://localhost", "https://app.localhost"])
    def test_loopback_by_name(self, url: str) -> None:
        assert self._reject(url).code == UrlRejection.BLOCKED_URL_TARGET

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.local",
            "https://example.internal",
            "https://example.test",
            "https://example.invalid",
            "https://site.example",
        ],
    )
    def test_reserved_tld(self, url: str) -> None:
        assert self._reject(url).code == UrlRejection.BLOCKED_URL_TARGET

    def test_platform_service_names_blocked(self) -> None:
        """INPUT_VALIDATION.md §6.4 — the platform's OWN hostnames.

        "Without denying them, a user could register `http://redis:6379/` and
        have the scanner speak to the platform's own datastore."
        """
        for host in ("http://redis", "http://postgres"):
            assert self._reject(host).code == UrlRejection.BLOCKED_URL_TARGET

    @pytest.mark.parametrize("url", ["https://example.com:8080", "https://example.com:3000"])
    def test_non_standard_port(self, url: str) -> None:
        with pytest.raises(UrlValidationError) as exc:
            normalize_url(url)
        assert exc.value.code == UrlRejection.INVALID_URL

    def test_embedded_credentials_rejected_not_stripped(self) -> None:
        """INPUT_VALIDATION.md §6.3 — REJECTED, not stripped.

        "`https://expected.example@attacker.example/` is read by humans as
        pointing at expected.example and by parsers as pointing at
        attacker.example. Rejecting removes the ambiguity entirely; stripping
        silently changes the target the user asked for."
        """
        with pytest.raises(UrlValidationError) as exc:
            normalize_url("https://user:pass@example.com")
        assert exc.value.code == UrlRejection.INVALID_URL

    @pytest.mark.parametrize("url", ["https://203.0.113.10", "https://127.0.0.1", "https://[::1]"])
    def test_bare_ip_rejected(self, url: str) -> None:
        """§6.3 — even a PUBLIC bare address is refused.

        The reason is ownership rather than SSRF: verification proves control
        of a DOMAIN, and there is no way to prove control of a bare address, so
        such a website could never become scannable.
        """
        self._reject(url)

    def test_over_length_url(self) -> None:
        with pytest.raises(UrlValidationError) as exc:
            normalize_url("https://example.com/" + "a" * 2100)
        assert exc.value.code == UrlRejection.TOO_LONG

    @pytest.mark.parametrize("url", ["https://", "not-a-url", "https://exa mple.com", ""])
    def test_malformed(self, url: str) -> None:
        with pytest.raises(UrlValidationError):
            validate_target(normalize_url(url))

    @pytest.mark.parametrize(
        "url",
        [
            "http://2130706433/",  # decimal loopback
            "http://0x7f000001/",  # hex loopback
            "http://0177.0.0.1/",  # octal loopback
            "http://127.1/",  # partial loopback
        ],
    )
    def test_encoded_loopback_urls_rejected(self, url: str) -> None:
        """§6.9 — the bypass must be closed at the URL level, not only in the
        address checker.

        `http://127.1/` is the dangerous one: it has two dot-separated labels,
        so a hostname-shaped validator sees a perfectly ordinary domain and
        passes it to a client that resolves it to loopback.
        """
        with pytest.raises(UrlValidationError):
            validate_target(normalize_url(url))


class TestBlockedAddresses:
    """INPUT_VALIDATION.md §6.4, §6.8, §6.9 — address classification."""

    @pytest.mark.parametrize(
        "address",
        [
            "127.0.0.1",
            "10.0.0.5",
            "172.16.0.1",
            "192.168.1.1",
            "169.254.0.1",
            "169.254.169.254",  # cloud metadata
            "100.64.0.1",  # carrier-grade NAT
            "0.0.0.0",
            "224.0.0.1",
            "240.0.0.1",
            "::1",
            "fe80::1",
            "fc00::1",
        ],
    )
    def test_blocked(self, address: str) -> None:
        assert is_blocked_address(address) is True

    @pytest.mark.parametrize("address", ["93.184.216.34", "8.8.8.8", "2001:4860:4860::8888"])
    def test_allowed(self, address: str) -> None:
        assert is_blocked_address(address) is False

    @pytest.mark.parametrize("address", ["192.0.2.1", "198.51.100.1", "203.0.113.10"])
    def test_documentation_ranges_are_blocked(self, address: str) -> None:
        """RFC 5737 documentation ranges are NOT routable, so they are refused.

        Worth an explicit test because the API documentation uses
        `203.0.113.10` in its examples, which reads as though it were a valid
        target. It is not — no packet reaches it — so a website resolving there
        could never be scanned.
        """
        assert is_blocked_address(address) is True

    def test_ipv4_mapped_ipv6_is_unwrapped(self) -> None:
        """§6.8 — "This is the kind of bypass that is obvious once known and
        absent from most implementations".

        `::ffff:7f00:1` IS `127.0.0.1`. A validator comparing IPv4 ranges
        against an IPv6 string finds no match and permits it.
        """
        assert is_blocked_address("::ffff:127.0.0.1") is True
        assert is_blocked_address("::ffff:10.0.0.1") is True

    @pytest.mark.parametrize("encoded", ["2130706433", "0x7f000001", "0177.0.0.1", "127.1"])
    def test_alternate_encodings_normalize(self, encoded: str) -> None:
        """§6.9 — decimal, hex, octal, and partial forms all denote 127.0.0.1.

        "The general rule: normalize, then compare."

        THESE ARE NOT HANDLED BY `ipaddress` ALONE. Python's parser is strict
        and REJECTS every one of them, so a naive implementation treats them as
        ordinary hostnames — while `inet_aton`, the OS resolver, and most HTTP
        clients all reach loopback. That gap between validator and client is
        precisely the bypass §6.9 describes.
        """
        assert is_blocked_address(encoded) is True

    @pytest.mark.parametrize(
        "host", ["example.com", "www.example.co.uk", "site-1.example.org", "0x-store.com"]
    )
    def test_real_hostnames_are_not_mistaken_for_addresses(self, host: str) -> None:
        """The relaxed parser must not swallow legitimate domains.

        A hostname beginning `0x`, or one made of digits and dots that is not a
        valid address, has to remain a hostname — over-eager parsing would
        reject real customer domains.
        """
        assert is_blocked_address(host) is False


class TestDnsBlocking:
    """§6.4, INPUT_VALIDATION.md §6.5 — THE TEST §17 SAYS MUST FAIL THE BUILD.

    "Syntactic validation alone is insufficient. A hostname such as
    `internal.attacker.example` can resolve to `10.0.0.5`, passing every string
    check while pointing at private infrastructure. This is the standard
    DNS-rebinding path into SSRF, and blocking it requires resolving the name."
    """

    def test_public_name_resolving_privately_is_rejected(self) -> None:
        """§17 — "A public hostname resolving to 10.0.0.5 is rejected"."""
        normalized = normalize_url("https://internal.attacker.com")
        with pytest.raises(UrlValidationError) as exc:
            validate_target(normalized, resolver=lambda host: ["10.0.0.5"])
        assert exc.value.code == UrlRejection.BLOCKED_URL_TARGET

    def test_every_address_is_checked_not_just_the_first(self) -> None:
        """§6.5 — THE EVASION THIS CLOSES.

        "return one public and one private address and hope the validator
        samples the public one while the HTTP client picks the private one."
        """
        normalized = normalize_url("https://mixed.attacker.com")
        with pytest.raises(UrlValidationError) as exc:
            validate_target(normalized, resolver=lambda host: ["93.184.216.34", "10.0.0.5"])
        assert exc.value.code == UrlRejection.BLOCKED_URL_TARGET

    def test_ipv6_only_private_path_is_rejected(self) -> None:
        """§6.5 — "An IPv6-only path would otherwise bypass the check"."""
        normalized = normalize_url("https://v6.attacker.com")
        with pytest.raises(UrlValidationError):
            validate_target(normalized, resolver=lambda host: ["fc00::1"])

    def test_resolution_failure_rejects(self) -> None:
        """An unresolvable target cannot be scanned, so accepting it would
        create a website permanently stuck at registration."""
        normalized = normalize_url("https://nx.example.com")
        with pytest.raises(UrlValidationError) as exc:
            validate_target(normalized, resolver=lambda host: [])
        assert exc.value.code == UrlRejection.DNS_RESOLUTION_FAILED

    def test_public_resolution_is_accepted(self) -> None:
        validate_target(
            normalize_url("https://example.com"), resolver=lambda host: ["93.184.216.34"]
        )

    def test_error_message_never_reveals_the_resolved_address(self) -> None:
        """§6.5 and API_SECURITY.md §10.5 — "The resolved address is never
        returned to the caller... otherwise this is a DNS oracle".

        Returning it would let an attacker map a victim's internal network by
        registering hostnames and reading the errors.
        """
        normalized = normalize_url("https://internal.attacker.com")
        with pytest.raises(UrlValidationError) as exc:
            validate_target(normalized, resolver=lambda host: ["10.11.12.13"])
        assert "10.11.12.13" not in str(exc.value)


class TestSlug:
    def test_dots_become_hyphens(self) -> None:
        """§7 — `blog.example.co.uk` -> `blog-example-co-uk`."""
        assert domain_to_slug("blog.example.co.uk") == "blog-example-co-uk"


# ── API integration ───────────────────────────────────────────────────


@pytest.mark.requires_db
class TestCreateWebsite:
    def test_registers_with_normalized_identity(self, client) -> None:
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)

        response = _create_website(client, headers, project_id, "https://Example.COM/index.php")
        assert response.status_code == 201, response.text
        body = response.json()

        assert body["primary_url"] == "https://example.com"
        assert body["normalized_domain"] == "example.com"
        assert body["display_url"] == "https://Example.COM/index.php"
        assert body["slug"] == "example-com"

    def test_new_website_is_pending_and_unscanned(self, client) -> None:
        """§5.2 — a new website "cannot be scanned", and detection fields are
        null because "registration performs no outbound request beyond DNS
        validation"."""
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        body = _create_website(client, headers, project_id, "https://example.com").json()

        assert body["status"] == "pending_verification"
        assert body["platform"] is None
        assert body["hosting_provider"] is None
        assert body["ip_address"] is None
        # §11.4 — null, not zero.
        assert body["latest_security_score"] is None
        assert body["latest_scan_at"] is None
        # Counts genuinely are zero.
        assert body["open_finding_count"] == 0
        assert body["total_scan_count"] == 0

    def test_never_exposes_the_verification_token(self, client) -> None:
        """The token is a secret: publishing it would let anyone who can read
        the API place it and verify a domain they do not own."""
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        response = _create_website(client, headers, project_id, "https://example.com")
        assert "verification_token" not in response.text

    def test_duplicate_domain_returns_409(self, client) -> None:
        """A Step 7 required case, and §17's "Duplicate detection"."""
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        _create_website(client, headers, project_id, "https://example.com")

        response = _create_website(client, headers, project_id, "https://example.com/")
        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "website_url_taken"
        # §5.4 — naming the existing project is what makes it actionable.
        assert error["details"]["existing_project_name"]

    def test_duplicate_detected_across_the_users_other_projects(self, client) -> None:
        """§5.4 — "with an additional check across the user's other projects to
        prevent accidental duplication"."""
        headers = _register_and_login(client)
        first = _make_project(client, headers, "First")
        second = _make_project(client, headers, "Second")

        _create_website(client, headers, first, "https://example.com")
        response = _create_website(client, headers, second, "https://example.com")
        assert response.status_code == 409

    def test_two_users_may_register_the_same_domain(self, client) -> None:
        """§17 and §5.4 — "Two agencies auditing the same client site is a
        legitimate and expected scenario"."""
        alice = _register_and_login(client)
        bob = _register_and_login(client)

        assert (
            _create_website(
                client, alice, _make_project(client, alice), "https://example.com"
            ).status_code
            == 201
        )
        assert (
            _create_website(
                client, bob, _make_project(client, bob), "https://example.com"
            ).status_code
            == 201
        )

    def test_www_and_apex_are_separate_records(self, client) -> None:
        """§17 — "`example.com` and `www.example.com` are separate records"."""
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)

        assert (
            _create_website(client, headers, project_id, "https://example.com").status_code == 201
        )
        assert (
            _create_website(client, headers, project_id, "https://www.example.com").status_code
            == 201
        )

    def test_blocked_url_returns_documented_field_code(self, client) -> None:
        """§6.6's error envelope, with the field code a client branches on."""
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)

        response = _create_website(client, headers, project_id, "https://localhost")
        assert response.status_code == 422
        fields = response.json()["error"]["details"]["fields"]
        assert fields[0]["field"] == "primary_url"
        assert fields[0]["code"] == "blocked_url_target"

    def test_dns_blocking_at_registration(self, client, monkeypatch) -> None:
        """THE SSRF TEST, THROUGH THE FULL API PATH.

        A syntactically perfect public hostname that resolves privately must be
        refused at the endpoint, not merely by the utility function.
        """
        from app.services import website as website_service

        monkeypatch.setattr(website_service, "system_resolver", lambda host: ["10.0.0.5"])

        headers = _register_and_login(client)
        project_id = _make_project(client, headers)

        response = _create_website(client, headers, project_id, "https://internal.attacker.com")
        assert response.status_code == 422
        assert response.json()["error"]["details"]["fields"][0]["code"] == "blocked_url_target"

    def test_unknown_project_returns_404(self, client) -> None:
        headers = _register_and_login(client)
        response = _create_website(client, headers, str(uuid.uuid4()), "https://example.com")
        assert response.status_code == 404

    def test_another_users_project_returns_404(self, client) -> None:
        """A 403 would confirm the project exists."""
        alice = _register_and_login(client)
        alice_project = _make_project(client, alice)
        bob = _register_and_login(client)

        assert _create_website(client, bob, alice_project, "https://example.com").status_code == 404

    def test_archived_project_returns_409(self, client) -> None:
        """§5.3 — `project_archived`."""
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        client.post(f"/api/v1/projects/{project_id}/archive", headers=headers)

        response = _create_website(client, headers, project_id, "https://example.com")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "project_archived"

    def test_rejects_html_in_name(self, client) -> None:
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        response = _create_website(
            client, headers, project_id, "https://example.com", name="<script>x</script>"
        )
        assert response.status_code == 422


@pytest.mark.requires_db
class TestUpdate:
    def _setup(self, client):
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        website = _create_website(client, headers, project_id, "https://example.com").json()
        return headers, project_id, website

    def test_updates_name_and_scan_settings(self, client) -> None:
        headers, _, website = self._setup(client)
        response = client.patch(
            f"/api/v1/websites/{website['website_id']}",
            json={"website_name": "Renamed", "auto_scan_enabled": True},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["website_name"] == "Renamed"
        assert response.json()["auto_scan_enabled"] is True

    def test_primary_url_is_immutable(self, client) -> None:
        """§17 and §9.4 — "Setting `primary_url` returns `immutable_field`".

        "A record whose URL changed would attribute July's findings for
        old.example.com to new.example.com, which is a correctness failure
        rather than an inconvenience."
        """
        headers, _, website = self._setup(client)
        response = client.patch(
            f"/api/v1/websites/{website['website_id']}",
            json={"primary_url": "https://other.com"},
            headers=headers,
        )
        assert response.status_code == 422

    def test_moves_between_owned_projects(self, client) -> None:
        """§9.3 — a move within one user's projects is permitted."""
        headers, _, website = self._setup(client)
        target = _make_project(client, headers, "Target")

        response = client.patch(
            f"/api/v1/websites/{website['website_id']}",
            json={"project_id": target},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["project_id"] == target

    def test_move_to_another_users_project_returns_404(self, client) -> None:
        """§17 — "Move to another user's project — Returns 404".

        Not 403: a 403 would let a caller discover which project ids exist.
        """
        headers, _, website = self._setup(client)
        stranger = _register_and_login(client)
        stranger_project = _make_project(client, stranger)

        response = client.patch(
            f"/api/v1/websites/{website['website_id']}",
            json={"project_id": stranger_project},
            headers=headers,
        )
        assert response.status_code == 404

    def test_move_into_archived_project_returns_409(self, client) -> None:
        headers, _, website = self._setup(client)
        target = _make_project(client, headers, "Target")
        client.post(f"/api/v1/projects/{target}/archive", headers=headers)

        response = client.patch(
            f"/api/v1/websites/{website['website_id']}",
            json={"project_id": target},
            headers=headers,
        )
        assert response.status_code == 409

    def test_stale_if_match_returns_412(self, client) -> None:
        headers, _, website = self._setup(client)
        response = client.patch(
            f"/api/v1/websites/{website['website_id']}",
            json={"website_name": "X"},
            headers={**headers, "If-Match": 'W/"0000000000000000"'},
        )
        assert response.status_code == 412


@pytest.mark.requires_db
class TestLifecycle:
    def _setup(self, client):
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        website = _create_website(client, headers, project_id, "https://example.com").json()
        return headers, project_id, website["website_id"]

    def test_archive(self, client) -> None:
        headers, _, website_id = self._setup(client)
        response = client.post(f"/api/v1/websites/{website_id}/archive", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "archived"
        assert response.json()["archived_at"] is not None

    def test_archiving_twice_is_a_conflict(self, client) -> None:
        headers, _, website_id = self._setup(client)
        client.post(f"/api/v1/websites/{website_id}/archive", headers=headers)
        response = client.post(f"/api/v1/websites/{website_id}/archive", headers=headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "invalid_state_transition"

    def test_archived_website_rejects_edits(self, client) -> None:
        """§9.5 — archival must actually prevent management, or it is a
        display flag."""
        headers, _, website_id = self._setup(client)
        client.post(f"/api/v1/websites/{website_id}/archive", headers=headers)

        response = client.patch(
            f"/api/v1/websites/{website_id}", json={"website_name": "X"}, headers=headers
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "resource_archived"

    def test_restore_returns_to_pending_verification(self, client) -> None:
        """§10.2 — restores to `active`, or `pending_verification` when never
        verified.

        Since verification is Step 8, a Step 7 website has genuinely never been
        verified — presenting it as active would claim a proof of control that
        was never established.
        """
        headers, _, website_id = self._setup(client)
        client.post(f"/api/v1/websites/{website_id}/archive", headers=headers)

        response = client.post(f"/api/v1/websites/{website_id}/restore", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "pending_verification"
        assert response.json()["archived_at"] is None

    def test_restore_into_archived_project_returns_409(self, client) -> None:
        """§17 — "Restore into archived project — Returns `project_archived`".

        "The project must be restored first, since a website cannot be active
        inside an inactive container."
        """
        headers, project_id, website_id = self._setup(client)
        client.post(f"/api/v1/websites/{website_id}/archive", headers=headers)
        client.post(f"/api/v1/projects/{project_id}/archive", headers=headers)

        response = client.post(f"/api/v1/websites/{website_id}/restore", headers=headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "project_archived"


@pytest.mark.requires_db
class TestDelete:
    def _setup(self, client):
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        website = _create_website(client, headers, project_id, "https://example.com").json()
        return headers, website

    def test_wrong_confirmation_returns_422(self, client) -> None:
        """§17 — "Delete confirmation — A wrong domain returns
        validation_failed"."""
        headers, website = self._setup(client)
        response = client.request(
            "DELETE",
            f"/api/v1/websites/{website['website_id']}",
            json={"confirmation": "wrong.com"},
            headers=headers,
        )
        assert response.status_code == 422

    def test_soft_deletes_and_becomes_invisible(self, client) -> None:
        """§10.3 — "the website returns 404 on every subsequent request"."""
        headers, website = self._setup(client)
        url = f"/api/v1/websites/{website['website_id']}"

        assert (
            client.request(
                "DELETE", url, json={"confirmation": "example.com"}, headers=headers
            ).status_code
            == 204
        )

        assert client.get(url, headers=headers).status_code == 404
        listed = client.get("/api/v1/websites", headers=headers).json()["data"]
        assert listed == []

    def test_domain_is_reusable_after_deletion(self, client) -> None:
        """The reason the unique indexes are partial: a deleted website must
        not hold its domain hostage in a record the user cannot see."""
        headers, website = self._setup(client)
        client.request(
            "DELETE",
            f"/api/v1/websites/{website['website_id']}",
            json={"confirmation": "example.com"},
            headers=headers,
        )

        again = _create_website(client, headers, website["project_id"], "https://example.com")
        assert again.status_code == 201, again.text


@pytest.mark.requires_db
class TestListSearchFilterSort:
    def _seed(self, client):
        headers = _register_and_login(client)
        project_a = _make_project(client, headers, "Alpha")
        project_b = _make_project(client, headers, "Beta")
        _create_website(client, headers, project_a, "https://alpha-shop.com", "Alpha Shop")
        _create_website(client, headers, project_a, "https://alpha-blog.com", "Alpha Blog")
        _create_website(client, headers, project_b, "https://beta-store.com", "Beta Store")
        return headers, project_a, project_b

    def test_lists_only_own_websites(self, client) -> None:
        headers, _, _ = self._seed(client)
        stranger = _register_and_login(client)
        _create_website(client, stranger, _make_project(client, stranger), "https://other.com")

        domains = {
            w["normalized_domain"]
            for w in client.get("/api/v1/websites", headers=headers).json()["data"]
        }
        assert "other.com" not in domains
        assert len(domains) == 3

    def test_search_by_name(self, client) -> None:
        headers, _, _ = self._seed(client)
        body = client.get("/api/v1/websites?q=Alpha", headers=headers).json()
        assert len(body["data"]) == 2

    def test_search_by_domain(self, client) -> None:
        """§8.2 — `/websites` searches name, domain, AND primary_url."""
        headers, _, _ = self._seed(client)
        body = client.get("/api/v1/websites?q=beta-store", headers=headers).json()
        assert {w["normalized_domain"] for w in body["data"]} == {"beta-store.com"}

    def test_search_wildcards_are_literal(self, client) -> None:
        headers, _, _ = self._seed(client)
        body = client.get("/api/v1/websites?q=a%25", headers=headers).json()
        assert body["data"] == [], "an unescaped % turned the search into a match-all"

    def test_filter_by_project(self, client) -> None:
        headers, project_a, _ = self._seed(client)
        body = client.get(f"/api/v1/websites?project_id={project_a}", headers=headers).json()
        assert len(body["data"]) == 2

    def test_filter_by_status(self, client) -> None:
        headers, project_a, _ = self._seed(client)
        listed = client.get(f"/api/v1/websites?project_id={project_a}", headers=headers).json()
        target = listed["data"][0]["website_id"]
        client.post(f"/api/v1/websites/{target}/archive", headers=headers)

        archived = client.get("/api/v1/websites?status=archived", headers=headers).json()
        assert {w["website_id"] for w in archived["data"]} == {target}

    def test_sort_by_domain(self, client) -> None:
        headers, _, _ = self._seed(client)
        body = client.get("/api/v1/websites?sort=normalized_domain", headers=headers).json()
        domains = [w["normalized_domain"] for w in body["data"]]
        assert domains == sorted(domains)

    def test_sort_by_name(self, client) -> None:
        headers, _, _ = self._seed(client)
        body = client.get("/api/v1/websites?sort=website_name", headers=headers).json()
        names = [w["website_name"] for w in body["data"]]
        assert names == sorted(names)

    def test_unsupported_sort_rejected(self, client) -> None:
        """§3.4 — strict rejection. Silently ignoring an unknown sort returns
        an arbitrary order the client believes is sorted."""
        headers, _, _ = self._seed(client)
        response = client.get("/api/v1/websites?sort=verification_token", headers=headers)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "unsupported_filter"

    def test_pagination_covers_every_row_once(self, client) -> None:
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        for i in range(11):
            _create_website(client, headers, project_id, f"https://site-{i:02d}.com", f"Site {i}")

        seen: list[str] = []
        cursor = None
        for _ in range(10):
            url = "/api/v1/websites?limit=4" + (f"&cursor={cursor}" if cursor else "")
            page = client.get(url, headers=headers).json()
            seen.extend(w["website_id"] for w in page["data"])
            assert len(page["data"]) <= 4
            if not page["pagination"]["has_more"]:
                break
            cursor = page["pagination"]["next_cursor"]

        assert len(seen) == 11
        assert len(set(seen)) == 11, "no duplicates across pages"


@pytest.mark.requires_db
class TestOwnershipIsolation:
    """§17 — "Another user's website returns 404, not 403"."""

    def _other_users_website(self, client) -> tuple[dict[str, str], str]:
        owner = _register_and_login(client)
        project_id = _make_project(client, owner)
        website_id = _create_website(client, owner, project_id, "https://example.com").json()[
            "website_id"
        ]
        return _register_and_login(client), website_id

    def test_retrieve_returns_404(self, client) -> None:
        intruder, website_id = self._other_users_website(client)
        response = client.get(f"/api/v1/websites/{website_id}", headers=intruder)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "resource_not_found"

    def test_update_returns_404(self, client) -> None:
        intruder, website_id = self._other_users_website(client)
        assert (
            client.patch(
                f"/api/v1/websites/{website_id}", json={"website_name": "X"}, headers=intruder
            ).status_code
            == 404
        )

    def test_archive_returns_404(self, client) -> None:
        intruder, website_id = self._other_users_website(client)
        assert (
            client.post(f"/api/v1/websites/{website_id}/archive", headers=intruder).status_code
            == 404
        )

    def test_delete_does_not_leak_the_domain(self, client) -> None:
        """A wrong confirmation on someone else's website must still 404 —
        otherwise iterating confirmations would leak the domain."""
        intruder, website_id = self._other_users_website(client)
        response = client.request(
            "DELETE",
            f"/api/v1/websites/{website_id}",
            json={"confirmation": "example.com"},
            headers=intruder,
        )
        assert response.status_code == 404

    def test_overview_returns_404(self, client) -> None:
        intruder, website_id = self._other_users_website(client)
        assert (
            client.get(f"/api/v1/websites/{website_id}/overview", headers=intruder).status_code
            == 404
        )


@pytest.mark.requires_db
class TestUnauthenticated:
    def test_every_endpoint_requires_authentication(self, client) -> None:
        website_id = uuid.uuid4()
        calls = [
            ("GET", "/api/v1/websites", None),
            (
                "POST",
                "/api/v1/websites",
                {
                    "project_id": str(uuid.uuid4()),
                    "website_name": "X",
                    "primary_url": "https://example.com",
                },
            ),
            ("GET", f"/api/v1/websites/{website_id}", None),
            ("PATCH", f"/api/v1/websites/{website_id}", {"website_name": "X"}),
            ("DELETE", f"/api/v1/websites/{website_id}", {"confirmation": "x"}),
            ("POST", f"/api/v1/websites/{website_id}/archive", None),
            ("POST", f"/api/v1/websites/{website_id}/restore", None),
            ("GET", f"/api/v1/websites/{website_id}/overview", None),
        ]
        for method, url, body in calls:
            response = client.request(method, url, json=body)
            assert response.status_code == 401, f"{method} {url} returned {response.status_code}"


@pytest.mark.requires_db
class TestOverview:
    def test_never_scanned_returns_null_scores(self, client) -> None:
        """§11.4 — "A score of `0` means 'scanned and catastrophic'. A score of
        `null` means 'not yet scanned'. Conflating them would show a newly
        onboarded site as the least secure asset in the portfolio."
        """
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        website = _create_website(client, headers, project_id, "https://example.com").json()

        response = client.get(f"/api/v1/websites/{website['website_id']}/overview", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["current"]["security_score"] is None
        assert body["current"]["scan_id"] is None
        assert body["findings"]["open_total"] == 0
        assert body["activity"]["total_scan_count"] == 0
        assert body["category_breakdown"] == []
        assert body["trend"]["direction"] == "unknown"
        # §11.4 — https_enabled is a DETECTION result, not a restatement of the
        # registered scheme.
        assert body["infrastructure"]["https_enabled"] is None

    def test_is_privately_cacheable(self, client) -> None:
        headers = _register_and_login(client)
        project_id = _make_project(client, headers)
        website = _create_website(client, headers, project_id, "https://example.com").json()

        response = client.get(f"/api/v1/websites/{website['website_id']}/overview", headers=headers)
        assert "private" in response.headers.get("cache-control", "")
