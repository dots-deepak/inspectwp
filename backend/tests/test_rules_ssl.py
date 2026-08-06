"""Tests for SSL-001 — HTTPS not enabled.

WHY THIS RULE NEEDS CAREFUL TESTS DESPITE BEING SIMPLE. It is Critical, and the
wrong answer is the most alarming one this product can give: telling a customer
their site has no HTTPS when it does. Three states produce that mistake, and each
is tested below —

  * the HTTPS probe never ran (budget exhausted), so the scanner does not know;
  * plain HTTP redirects to HTTPS, which is HTTPS working rather than missing;
  * HTTPS answers but the registered URL is plaintext, which is SRV-009's finding.

The rule must fire on exactly one case: HTTPS was attempted and is not there.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rules.ssl.ssl_001_https_not_enabled import HttpsNotEnabled

pytestmark = pytest.mark.anyio


class _Chain:
    def __init__(self, upgraded: bool = False) -> None:
        self.upgraded_to_https = upgraded


class _Response:
    def __init__(self, url: str, *, success: bool = True, upgraded: bool = False) -> None:
        self.final_url = url
        self.is_success = success
        self.redirect_chain = _Chain(upgraded)


class _Probe:
    def __init__(
        self,
        *,
        opposite: _Response | None = None,
        url: str | None = None,
        error: str | None = None,
    ) -> None:
        self.opposite_response = opposite
        self.opposite_scheme_url = url
        self.opposite_error = error

    @property
    def opposite_probed(self) -> bool:
        return self.opposite_response is not None or self.opposite_error is not None


def context(response: _Response | None, probe: _Probe | None = None) -> RuleContext:
    return RuleContext(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url="http://example.com/",
        normalized_domain="example.com",
        response=response,  # type: ignore[arg-type]
        server_probe=probe,
    )


class TestHttpsNotEnabled:
    async def test_it_fires_when_https_is_genuinely_absent(self) -> None:
        result = await HttpsNotEnabled().detect(
            context(
                _Response("http://example.com/"),
                _Probe(url="https://example.com/", error="connection refused"),
            )
        )

        assert result is not None
        assert result.outcome.value == "failed"
        assert result.severity == Severity.CRITICAL
        assert result.detail_code == "https_unavailable"
        assert "connection refused" in (result.evidence[0].observed or "")

    async def test_a_site_reached_over_https_passes(self) -> None:
        assert await HttpsNotEnabled().detect(context(_Response("https://example.com/"))) is None

    async def test_a_redirect_to_https_is_a_pass(self) -> None:
        """The plaintext URL climbing to HTTPS on its own is a correctly configured
        redirect, not a missing listener."""
        result = await HttpsNotEnabled().detect(
            context(_Response("http://example.com/", upgraded=True))
        )
        assert result is None

    async def test_https_present_without_a_redirect_is_not_this_rule(self) -> None:
        """HTTPS works and plain HTTP does not redirect to it. That is SRV-009's
        finding — reporting it here would tell a customer to configure a redirect
        to a listener they already have, and to build one they already built."""
        result = await HttpsNotEnabled().detect(
            context(
                _Response("http://example.com/"),
                _Probe(opposite=_Response("https://example.com/", success=True)),
            )
        )
        assert result is None

    async def test_an_unprobed_opposite_scheme_is_a_skip(self) -> None:
        """THE MOST IMPORTANT CASE. Without the HTTPS attempt the scanner cannot
        tell "no HTTPS" from "did not look" — and asserting the first on the
        evidence of the second is the most alarming way this product could be
        wrong."""
        result = await HttpsNotEnabled().detect(context(_Response("http://example.com/"), _Probe()))

        assert result is not None
        assert result.outcome.value == "skipped"

    async def test_no_server_probe_at_all_is_a_skip(self) -> None:
        result = await HttpsNotEnabled().detect(context(_Response("http://example.com/"), None))

        assert result is not None
        assert result.outcome.value == "skipped"

    async def test_an_unreachable_site_is_a_skip(self) -> None:
        """A host that answered neither scheme was unreachable, which is a scan
        problem rather than a TLS one."""
        result = await HttpsNotEnabled().detect(context(None))

        assert result is not None
        assert result.outcome.value == "skipped"

    async def test_a_failed_https_probe_response_still_fires(self) -> None:
        """The probe connected and got a non-success answer — HTTPS is not serving
        the site, which is the finding."""
        result = await HttpsNotEnabled().detect(
            context(
                _Response("http://example.com/"),
                _Probe(opposite=_Response("https://example.com/", success=False)),
            )
        )
        assert result is not None and result.outcome.value == "failed"


class TestPackContract:
    def test_it_adds_no_requests(self) -> None:
        """Passive. It reads the registered response and the scheme probe, both of
        which the scan made for other reasons."""
        import ast
        import inspect

        from app.scanners.rules.ssl import ssl_001_https_not_enabled as module

        tree = ast.parse(inspect.getsource(module))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])

        assert not imported & {"httpx", "requests", "ssl", "socket", "urllib"}

    def test_it_names_its_knowledge_base_article(self) -> None:
        assert HttpsNotEnabled.knowledge_base_id == "KB-SSL-001"

    def test_it_runs_early(self) -> None:
        """A site with no HTTPS makes several other findings moot, and a report read
        top-down should say so before it discusses cookie flags."""
        assert HttpsNotEnabled.priority <= 5
