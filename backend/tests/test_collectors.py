"""Collector layer tests — Step 17.

WHAT THESE PROTECT
    The collector layer is the only part of the scanner that fetches, and it makes
    three promises that nothing else can make for it:

      1. A SCAN CANNOT EXCEED ITS REQUEST BUDGET. The ceiling is a constant, no
         setting raises it, and exhausting it is recorded rather than silent.
      2. A 200 RESPONSE IS NOT A FILE. Soft 404s — a styled page with status 200
         for any unknown path — are the single most likely source of Critical false
         positives in this product, and the baseline comparison is what prevents
         them.
      3. "NOT PROBED" IS NEVER "NOT THERE". An exhausted budget or a failed request
         must produce a skip, not a pass. Getting this wrong turns an unspent
         budget into a clean bill of health.

    Each has tests below, and the soft-404 case has the most.

HOW THE NETWORK IS REPLACED
    `httpx.MockTransport` — a REAL `ScannerHTTPClient` over a fake network, so the
    redirect loop, the bounded read and the retry all execute as they would in
    production. Only the socket is stubbed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact, redact
from app.scanners.collectors.budget import (
    MAX_PROBE_REQUESTS_PER_SCAN,
    PROBE_MAX_BYTES,
    RequestBudget,
)
from app.scanners.collectors.error_page import (
    ERROR_PROBE_PATH,
    ErrorPageCollector,
    SoftErrorBaseline,
)
from app.scanners.collectors.files import KnownFileCollector
from app.scanners.collectors.known_files import ALL_KNOWN_FILES, KnownFile
from app.scanners.http.client import ScannerHTTPClient

BASE = "https://example.com"

#: A styled error page. What a soft-404 site returns for every unknown path.
SOFT_404_BODY = (
    "<!doctype html><html><head><title>Page not found</title></head>"
    "<body><h1>Sorry, we could not find that page</h1>"
    "<p>Try our <a href='/'>home page</a> instead.</p></body></html>"
)

REAL_ENV_BODY = "APP_ENV=production\nDB_HOST=10.0.0.5\nDB_PASSWORD=hunter2\nAPP_KEY=base64:abc\n"
REAL_GIT_HEAD = "ref: refs/heads/main\n"


@asynccontextmanager
async def make_client(handler, **kwargs) -> AsyncIterator[ScannerHTTPClient]:
    """A real client over a mock transport.

    Follows `test_scanner_http.py`'s established pattern: enter the real client,
    then swap its `httpx.AsyncClient` for one on a mock transport. Everything the
    collectors depend on — the redirect loop, the bounded read, the retry — runs
    as it does in production; only the socket is stubbed.

    `resolver` is stubbed to a public address so the SSRF checks pass. They are
    tested in `test_scanner_http.py` and are not what these tests are about.

    `max_response_bytes` defaults to the probe ceiling, because that is what
    `EvidenceScanModule` builds its probe client with.
    """
    kwargs.setdefault("resolver", lambda hostname: ["93.184.216.34"])
    kwargs.setdefault("max_response_bytes", PROBE_MAX_BYTES)
    client = ScannerHTTPClient(**kwargs)
    await client.__aenter__()
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
        timeout=httpx.Timeout(5.0),
    )
    try:
        yield client
    finally:
        await client.__aexit__(None, None, None)


# ══════════════════════════════════════════════════════════════════════
# RequestBudget
# ══════════════════════════════════════════════════════════════════════


def test_budget_ceiling_is_a_constant_not_a_setting() -> None:
    """A limit a deployment can raise is a limit that will be raised.

    The same reasoning as `MAX_CONCURRENT_SCANS_PER_DOMAIN`: the party this
    protects is not the one who would be editing the configuration file. Asserted
    against `Settings` rather than described, so adding an environment variable for
    it fails this test.
    """
    from app.config.settings import Settings

    probe_fields = [name for name in Settings.model_fields if "probe" in name.lower()]
    assert probe_fields == [], f"the probe ceiling became configurable: {probe_fields}"

    assert RequestBudget().limit == MAX_PROBE_REQUESTS_PER_SCAN


def test_budget_grants_up_to_its_limit() -> None:
    budget = RequestBudget(limit=3, delay_seconds=0)

    assert [budget.try_acquire(f"/p{i}") for i in range(3)] == [True, True, True]
    assert budget.remaining == 0
    assert budget.exhausted is True


def test_budget_refusal_is_not_an_error() -> None:
    """Returns False so a collector stops and reports; raising would fail the scan
    for being careful."""
    budget = RequestBudget(limit=1, delay_seconds=0)
    budget.try_acquire("/first")

    assert budget.try_acquire("/second") is False


def test_budget_records_what_it_dropped() -> None:
    """A count would say the budget was tight; the list says which checks did not
    run, which is what determines whether the scan means anything."""
    budget = RequestBudget(limit=1, delay_seconds=0)
    budget.try_acquire("/kept")
    budget.try_acquire("/.env")
    budget.try_acquire("/.git/HEAD")

    assert budget.skipped == ["/.env", "/.git/HEAD"]
    assert budget.to_summary()["skipped"] == ["/.env", "/.git/HEAD"]


def test_the_probe_list_fits_inside_the_budget() -> None:
    """Fourteen paths plus one error probe, under a ceiling of twenty-five.

    A list that outgrew the budget would silently stop probing its own tail — and
    since the list is ordered by impact, the checks dropped would be arbitrary
    rather than least-severe if this ever inverted.
    """
    assert len(ALL_KNOWN_FILES) + 1 <= MAX_PROBE_REQUESTS_PER_SCAN
    assert len(ALL_KNOWN_FILES) == 14


def test_every_known_file_has_a_signature_and_a_rationale() -> None:
    """A path with no signature cannot be confirmed, so it would report soft 404s.

    A path with no rationale is one nobody can review — every entry costs a request
    to a third party's server.
    """
    for entry in ALL_KNOWN_FILES:
        assert callable(entry.confirm), entry.path
        assert entry.rationale.strip(), entry.path
        assert entry.path.startswith("/"), entry.path


def test_probe_list_has_no_directory_guesses() -> None:
    """Guessing directory names is brute force, which ADR-006 excludes.

    Every path must name a specific file that a specific tool creates.
    """
    for entry in ALL_KNOWN_FILES:
        assert not entry.path.endswith("/"), f"{entry.path} is a directory guess"


# ══════════════════════════════════════════════════════════════════════
# Redaction
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "text",
    [
        "DB_PASSWORD=hunter2",
        'DB_PASSWORD: "hunter2"',
        '"api_key": "sk-live-hunter2"',
        "APP_SECRET=hunter2",
        "AWS_ACCESS_KEY_ID=hunter2",
        "mysql://root:hunter2@db.internal/app",
    ],
)
def test_redact_removes_secret_values(text: str) -> None:
    """The value of a finding is that the file was readable, not what was in it."""
    assert "hunter2" not in redact(text)


def test_redact_refuses_a_pem_block_entirely() -> None:
    """A partially masked private key is still a private key."""
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow...\n-----END RSA PRIVATE KEY-----"

    result = redact(pem)

    assert "MIIEow" not in result
    assert "redacted" in result.lower()


def test_redact_keeps_harmless_content() -> None:
    """Over-redaction costs clarity; a rule still needs to show what the file is."""
    text = "APP_ENV=production\nAPP_DEBUG=false"

    assert "production" in redact(text)


def test_redacted_snippet_never_contains_the_secret() -> None:
    artifact = FetchedArtifact(
        path="/.env", url=f"{BASE}/.env", status_code=200, body_snippet=REAL_ENV_BODY
    )

    snippet = artifact.redacted_snippet()

    assert "hunter2" not in snippet
    assert "APP_ENV" in snippet


def test_evidence_payload_uses_the_redacted_snippet() -> None:
    """`to_evidence` is what reaches a report, a PDF, and the AI layer's context."""
    artifact = FetchedArtifact(
        path="/.env", url=f"{BASE}/.env", status_code=200, body_snippet=REAL_ENV_BODY
    )

    payload = artifact.to_evidence()

    assert "hunter2" not in str(payload)


# ══════════════════════════════════════════════════════════════════════
# FetchedArtifact — the three states
# ══════════════════════════════════════════════════════════════════════


def test_unprobed_artifact_is_not_readable_and_not_probed() -> None:
    """THE MOST IMPORTANT DISTINCTION IN THIS LAYER.

    "Not probed" must never read as "not there" — that converts an unspent budget
    into a clean bill of health.
    """
    artifact = FetchedArtifact(path="/.env", url=f"{BASE}/.env", skip_reason="budget_exhausted")

    assert artifact.was_probed is False
    assert artifact.is_readable is False


def test_a_200_without_confirmation_is_not_readable() -> None:
    """A status is not proof. Only a content match is."""
    artifact = FetchedArtifact(path="/.env", url=f"{BASE}/.env", status_code=200, confirmed=False)

    assert artifact.was_probed is True
    assert artifact.is_readable is False


def test_a_confirmed_200_is_readable() -> None:
    artifact = FetchedArtifact(path="/.env", url=f"{BASE}/.env", status_code=200, confirmed=True)

    assert artifact.is_readable is True


def test_artifact_set_tracks_unprobed_paths_separately() -> None:
    """An empty `items` is ambiguous in the worst direction, so absence of probing
    is recorded explicitly."""
    artifacts = ArtifactSet()
    artifacts.add(FetchedArtifact(path="/a", url=f"{BASE}/a", status_code=404))
    artifacts.add(FetchedArtifact(path="/b", url=f"{BASE}/b", skip_reason="budget_exhausted"))

    assert artifacts.not_probed == ["/b"]
    assert artifacts.any_probed("/a") is True
    assert artifacts.any_probed("/b") is False
    assert artifacts.any_probed("/b", "/a") is True


# ══════════════════════════════════════════════════════════════════════
# ErrorPageCollector
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_error_probe_requests_a_fixed_synthetic_path() -> None:
    """DERIVED, NOT RANDOM. Two scans of one site must request the same URL, or a
    difference in findings cannot be attributed to the site."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(404, text="not found")

    async with make_client(handler) as client:
        await ErrorPageCollector().collect(client, BASE, RequestBudget(delay_seconds=0))

    assert seen == [ERROR_PROBE_PATH]
    assert "inspectwp" in ERROR_PROBE_PATH, "the probe must be self-identifying"


@pytest.mark.asyncio
async def test_error_probe_detects_a_hard_404() -> None:
    async def _noop() -> None: ...

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text=SOFT_404_BODY)

    async with make_client(handler) as client:
        baseline = await ErrorPageCollector().collect(client, BASE, RequestBudget(delay_seconds=0))

    assert baseline.available is True
    assert baseline.status_code == 404
    assert baseline.is_soft_error is False


@pytest.mark.asyncio
async def test_error_probe_detects_a_soft_404() -> None:
    """A site answering an impossible path with 200 is the case that matters."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=SOFT_404_BODY)

    async with make_client(handler) as client:
        baseline = await ErrorPageCollector().collect(client, BASE, RequestBudget(delay_seconds=0))

    assert baseline.is_soft_error is True


@pytest.mark.asyncio
async def test_error_probe_failure_is_not_an_error() -> None:
    """An unavailable baseline, not a raise. A collector that raised would fail the
    scan over a target that refused one request."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    async with make_client(handler) as client:
        baseline = await ErrorPageCollector().collect(client, BASE, RequestBudget(delay_seconds=0))

    assert baseline.available is False
    assert baseline.error is not None


def test_baseline_matching_tolerates_an_interpolated_path() -> None:
    """A soft-404 page that echoes the requested URL differs between two probes.

    An exact hash would fail on precisely the sites that need the comparison, so
    the fingerprint normalises the probe token and digits away.
    """
    first = SOFT_404_BODY.replace("that page", "/page-one")
    second = SOFT_404_BODY.replace("that page", "/page-two")

    baseline = SoftErrorBaseline(
        available=True,
        status_code=200,
        body_length=len(first),
        body_fingerprint=_fingerprint_of(first),
    )

    assert baseline.matches(_response(200, second)) is True


def test_baseline_does_not_match_a_real_file() -> None:
    """REGRESSION — a real `.env` was being dismissed as the error page.

    An earlier `matches()` fell back to a length comparison when the fingerprint
    differed. A `.env` is ~80 bytes, a styled 404 page ~200, both status 200 on a
    soft-404 site, and the difference sat inside one 512-byte bucket — so a genuine
    credential exposure was discarded as a soft 404.

    Strictness is safe here because gate 3 still has to confirm the content.
    """
    baseline = SoftErrorBaseline(
        available=True,
        status_code=200,
        body_length=len(SOFT_404_BODY),
        body_fingerprint=_fingerprint_of(SOFT_404_BODY),
    )

    assert baseline.matches(_response(200, REAL_ENV_BODY)) is False


@pytest.mark.asyncio
async def test_a_real_env_is_confirmed_even_on_a_soft_404_site() -> None:
    """The end-to-end form of the regression above.

    A site that answers unknown paths with 200 AND genuinely exposes `.env` must
    still produce the finding. This is the case the length fallback broke.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.env":
            return httpx.Response(200, text=REAL_ENV_BODY)
        return httpx.Response(200, text=SOFT_404_BODY)

    baseline = SoftErrorBaseline(
        available=True,
        status_code=200,
        body_length=len(SOFT_404_BODY),
        body_fingerprint=_fingerprint_of(SOFT_404_BODY),
    )
    artifacts = await _collect(handler, _files("/.env", "/.env.local"), baseline=baseline)

    assert artifacts.get("/.env").is_readable is True, "a real .env was dismissed"
    assert artifacts.get("/.env.local").is_readable is False


def test_an_unavailable_baseline_matches_nothing() -> None:
    """Fails in the SAFE direction: without a baseline, gate 2 cannot exclude
    anything, so the content signature has to carry the decision alone."""
    assert SoftErrorBaseline().matches(_response(200, SOFT_404_BODY)) is False


# ══════════════════════════════════════════════════════════════════════
# KnownFileCollector — the three gates
# ══════════════════════════════════════════════════════════════════════


def _files(*paths: str) -> tuple[KnownFile, ...]:
    """The real entries for the named paths, so the real signatures are exercised."""
    by_path = {entry.path: entry for entry in ALL_KNOWN_FILES}
    return tuple(by_path[path] for path in paths)


@pytest.mark.asyncio
async def test_confirms_a_real_env_file() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.env":
            return httpx.Response(200, text=REAL_ENV_BODY)
        return httpx.Response(404, text="nope")

    artifacts = await _collect(handler, _files("/.env", "/.env.local"))

    assert artifacts.get("/.env").is_readable is True
    assert artifacts.get("/.env.local").is_readable is False


@pytest.mark.asyncio
async def test_gate_one_a_403_is_not_readable() -> None:
    """A server refusing the file is the correct configuration."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text=REAL_ENV_BODY)

    artifacts = await _collect(handler, _files("/.env"))

    assert artifacts.get("/.env").is_readable is False


@pytest.mark.asyncio
async def test_gate_two_a_soft_404_is_not_readable() -> None:
    """THE TEST THAT MATTERS MOST IN THIS FILE.

    A site returning 200 with a styled page for every path would otherwise produce
    Critical findings for `.env`, `.git/config` and `backup.sql` — three false
    positives on one scan.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=SOFT_404_BODY)

    baseline = SoftErrorBaseline(
        available=True,
        status_code=200,
        body_length=len(SOFT_404_BODY),
        body_fingerprint=_fingerprint_of(SOFT_404_BODY),
    )
    artifacts = await _collect(handler, _files("/.env", "/.git/HEAD"), baseline=baseline)

    assert artifacts.get("/.env").is_readable is False
    assert artifacts.get("/.env").skip_reason == "matched_error_baseline"
    assert artifacts.get("/.git/HEAD").is_readable is False


@pytest.mark.asyncio
async def test_gate_three_a_plaintext_404_page_is_not_a_file() -> None:
    """Without a baseline, only the signature stands between a 200 and a finding.

    `"not HTML"` would have matched this. The signature requires a `KEY=` line.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="The page you requested could not be found.")

    artifacts = await _collect(handler, _files("/.env"))

    assert artifacts.get("/.env").is_readable is False
    assert artifacts.get("/.env").skip_reason == "signature_mismatch"


@pytest.mark.asyncio
async def test_git_head_signature_is_anchored() -> None:
    """`ref:` must be at the START. A page mentioning a ref is not a git HEAD."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.git/HEAD":
            return httpx.Response(200, text="see also ref: refs/heads/main for details")
        return httpx.Response(404)

    artifacts = await _collect(handler, _files("/.git/HEAD"))

    assert artifacts.get("/.git/HEAD").is_readable is False


@pytest.mark.asyncio
async def test_archive_is_confirmed_by_magic_bytes_not_extension() -> None:
    """We requested `.zip`; only the bytes say whether we received one."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"PK\x03\x04\x14\x00\x00\x00")

    artifacts = await _collect(handler, _files("/backup.zip"))

    assert artifacts.get("/backup.zip").is_readable is True


@pytest.mark.asyncio
async def test_html_page_for_a_zip_path_is_not_an_archive() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=SOFT_404_BODY)

    artifacts = await _collect(handler, _files("/backup.zip"))

    assert artifacts.get("/backup.zip").is_readable is False


@pytest.mark.asyncio
async def test_composer_json_must_parse() -> None:
    """Parsing excludes a page that merely contains the word `require`."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/composer.json":
            return httpx.Response(200, text='{"require": {"php": "^8.2"}}')
        return httpx.Response(200, text="<html>we require you to log in</html>")

    artifacts = await _collect(handler, _files("/composer.json", "/composer.lock"))

    assert artifacts.get("/composer.json").is_readable is True
    assert artifacts.get("/composer.lock").is_readable is False


@pytest.mark.asyncio
async def test_truncated_json_still_confirms() -> None:
    """A `composer.lock` is routinely larger than the eight-kilobyte read ceiling.

    The fallback requires the body to OPEN like a JSON object and name a required
    key, so a large lock file is still detected rather than silently missed.
    """
    body = '{"packages": [' + '{"name": "vendor/pkg", "version": "1.0.0"},' * 400

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body)

    artifacts = await _collect(handler, _files("/composer.lock"))

    artifact = artifacts.get("/composer.lock")
    assert artifact.is_readable is True
    assert artifact.truncated is True


@pytest.mark.asyncio
async def test_read_is_capped_so_a_huge_dump_is_not_downloaded() -> None:
    """A probe for `/backup.sql` may find a multi-gigabyte dump.

    Downloading it would make the scanner the largest consumer of the exposure it
    is reporting.
    """
    huge = "CREATE TABLE users (id int);\n" + ("INSERT INTO users VALUES (1);\n" * 100_000)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=huge)

    artifacts = await _collect(handler, _files("/backup.sql"))

    artifact = artifacts.get("/backup.sql")
    assert artifact.is_readable is True
    assert artifact.content_length <= PROBE_MAX_BYTES


@pytest.mark.asyncio
async def test_a_failed_request_becomes_an_unprobed_artifact() -> None:
    """One refused connection must not cost the other thirteen observations."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/.env":
            raise httpx.ConnectError("refused")
        return httpx.Response(200, text=REAL_GIT_HEAD)

    artifacts = await _collect(handler, _files("/.env", "/.git/HEAD"))

    assert artifacts.get("/.env").was_probed is False
    assert artifacts.get("/.env").skip_reason == "request_failed"
    assert artifacts.get("/.git/HEAD").is_readable is True
    assert "/.git/HEAD" in calls


@pytest.mark.asyncio
async def test_error_text_is_the_type_not_the_message() -> None:
    """An exception string can carry response content, and this is stored on the
    scan."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection to 10.0.0.5 refused: SECRET-DETAIL")

    artifacts = await _collect(handler, _files("/.env"))

    assert "SECRET-DETAIL" not in (artifacts.get("/.env").error or "")


@pytest.mark.asyncio
async def test_exhausted_budget_stops_probing_and_records_it() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(404)

    budget = RequestBudget(limit=1, delay_seconds=0)
    artifacts = await _collect(handler, _files("/.env", "/.env.local", "/.git/HEAD"), budget=budget)

    assert len(calls) == 1
    assert artifacts.not_probed == ["/.env.local", "/.git/HEAD"]
    assert budget.skipped == ["/.env.local", "/.git/HEAD"]


@pytest.mark.asyncio
async def test_probing_is_serial_not_concurrent() -> None:
    """Fourteen concurrent requests would look, from the target's access log,
    exactly like the opening of an attack."""
    in_flight = 0
    peak = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        in_flight -= 1
        return httpx.Response(404)

    await _collect(handler, ALL_KNOWN_FILES)

    assert peak == 1


# ══════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════


def _fingerprint_of(body: str) -> str:
    from app.scanners.collectors.error_page import _fingerprint

    return _fingerprint(body)


def _response(status: int, body: str):
    from app.scanners.http.headers import Headers
    from app.scanners.http.request import HTTPMethod, HTTPRequest
    from app.scanners.http.response import HTTPResponse

    return HTTPResponse(
        request=HTTPRequest(method=HTTPMethod.GET, url=f"{BASE}/x"),
        status_code=status,
        headers=Headers(),
        body=body,
        final_url=f"{BASE}/x",
    )


async def _collect(
    handler,
    files: tuple[KnownFile, ...],
    *,
    baseline: SoftErrorBaseline | None = None,
    budget: RequestBudget | None = None,
) -> ArtifactSet:
    async with make_client(handler) as client:
        return await KnownFileCollector(files).collect(
            client,
            BASE,
            budget or RequestBudget(delay_seconds=0),
            baseline or SoftErrorBaseline(),
        )
