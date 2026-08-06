"""Tests for the cookie rule pack — COK-001 to COK-004.

WHAT THESE TESTS ARE FOR. A detection rule has two ways to be useless, and both
look like working software:

  * IT NEVER FIRES, so every site passes and the check is decorative.
  * IT ALWAYS FIRES, so every site has a finding nobody acts on — which is worse,
    because it teaches users to ignore the whole category.

So each rule below is driven against a cookie that should trigger it AND a cookie
that should not, and the false-positive cases are named after the real
configuration that produces them.

THE ONE THAT MATTERS MOST is that no evidence ever contains a cookie's value. A
session cookie's value IS the credential; a finding quoting one would put a live
token into the database, into a report, and into whatever the customer forwards
that report to.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.models.enums import Confidence, Severity
from app.scanners.http.cookies import Cookie, SameSite
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rules.cookies.cok_001_missing_secure import MissingSecureFlag
from app.scanners.rules.cookies.cok_002_missing_httponly import MissingHttpOnlyFlag
from app.scanners.rules.cookies.cok_003_missing_samesite import MissingSameSiteAttribute
from app.scanners.rules.cookies.cok_004_weak_configuration import WeakCookieConfiguration

pytestmark = pytest.mark.anyio


def cookie(
    name: str = "prefs",
    *,
    value: str = "abc123",
    secure: bool = False,
    http_only: bool = False,
    same_site: SameSite = SameSite.ABSENT,
    domain: str | None = None,
    path: str | None = "/",
    max_age: int | None = None,
    expires: datetime | None = None,
) -> Cookie:
    return Cookie(
        name=name,
        value=value,
        domain=domain,
        path=path,
        secure=secure,
        http_only=http_only,
        same_site=same_site,
        expires=expires,
        max_age=max_age,
    )


def context(*cookies: Cookie, domain: str = "example.com") -> RuleContext:
    return RuleContext(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=f"https://{domain}/",
        normalized_domain=domain,
        cookies=tuple(cookies),
    )


#: A cookie configured correctly in every respect. Every rule must pass it.
SAFE = cookie("prefs", secure=True, http_only=True, same_site=SameSite.LAX, domain=None, path="/")


# ── COK-001 — Secure ──────────────────────────────────────────────────


class TestMissingSecureFlag:
    async def test_it_fires_on_a_cookie_without_secure(self) -> None:
        result = await MissingSecureFlag().detect(context(cookie("sess", secure=False)))

        assert result is not None
        assert result.detail_code == "secure_flag_missing"
        assert result.evidence[0].subject == "sess"
        assert result.evidence[0].expected == "Secure"

    async def test_it_passes_a_cookie_with_secure(self) -> None:
        assert await MissingSecureFlag().detect(context(cookie(secure=True))) is None

    async def test_an_expired_cookie_is_not_a_finding(self) -> None:
        """THE FALSE POSITIVE THAT WOULD DOMINATE THIS PACK.

        Clearing a cookie means re-sending it already expired. Such a cookie
        carries no flags because it carries nothing — reporting it would report
        every logout response on every site.
        """
        deletion = cookie("sess", secure=False, max_age=0)
        assert await MissingSecureFlag().detect(context(deletion)) is None

        dated = cookie("sess", secure=False, expires=datetime.now(UTC) - timedelta(days=1))
        assert await MissingSecureFlag().detect(context(dated)) is None

    async def test_no_cookies_is_a_pass(self) -> None:
        """The normal state of a static site, not an error."""
        assert await MissingSecureFlag().detect(context()) is None

    async def test_a_session_cookie_raises_the_severity(self) -> None:
        """A missing flag on a session cookie loses the session; on a language
        preference it loses the language. One severity for both makes the first
        invisible in a list sorted by severity."""
        session = await MissingSecureFlag().detect(context(cookie("PHPSESSID")))
        preference = await MissingSecureFlag().detect(context(cookie("language")))

        assert session is not None and preference is not None
        assert session.severity == Severity.HIGH
        assert preference.severity == Severity.MEDIUM

    async def test_one_evidence_item_per_offending_cookie(self) -> None:
        """The Findings Engine fingerprints on `location`, so eight bad cookies
        must stay eight separately-resolvable findings rather than collapsing into
        one that closes when any single cookie is fixed."""
        result = await MissingSecureFlag().detect(
            context(cookie("a"), cookie("b"), cookie("c", secure=True))
        )

        assert result is not None
        assert [e.location for e in result.evidence] == ["a", "b"]


# ── COK-002 — HttpOnly ────────────────────────────────────────────────


class TestMissingHttpOnlyFlag:
    async def test_it_fires_on_a_cookie_without_httponly(self) -> None:
        result = await MissingHttpOnlyFlag().detect(context(cookie("sess", http_only=False)))

        assert result is not None
        assert result.detail_code == "httponly_flag_missing"

    async def test_it_passes_a_cookie_with_httponly(self) -> None:
        assert await MissingHttpOnlyFlag().detect(context(cookie(http_only=True))) is None

    async def test_an_expired_cookie_is_not_a_finding(self) -> None:
        assert await MissingHttpOnlyFlag().detect(context(cookie(max_age=0))) is None

    async def test_a_cookie_script_should_read_is_still_reported_but_lower(self) -> None:
        """A consent banner legitimately needs `document.cookie`. The rule cannot
        know which is which — but reporting it as Medium lets a user accept it
        once, where staying silent would also silence the session cookie beside
        it."""
        result = await MissingHttpOnlyFlag().detect(context(cookie("cookie_consent")))

        assert result is not None
        assert result.severity == Severity.MEDIUM


# ── COK-003 — SameSite ────────────────────────────────────────────────


class TestMissingSameSite:
    async def test_it_fires_when_the_attribute_is_absent(self) -> None:
        result = await MissingSameSiteAttribute().detect(context(cookie(same_site=SameSite.ABSENT)))

        assert result is not None
        assert result.detail_code == "samesite_absent"

    @pytest.mark.parametrize("value", [SameSite.LAX, SameSite.STRICT])
    async def test_lax_and_strict_both_pass(self, value: SameSite) -> None:
        """Preferring `Strict` is a usability trade-off a scanner has no basis to
        make for a site it cannot log into."""
        assert await MissingSameSiteAttribute().detect(context(cookie(same_site=value))) is None

    async def test_none_with_secure_is_accepted(self) -> None:
        """A deliberate, correctly-configured choice — a payment iframe genuinely
        needs cross-site cookies. Flagging it would flag a requirement."""
        embedded = cookie(same_site=SameSite.NONE, secure=True)
        assert await MissingSameSiteAttribute().detect(context(embedded)) is None

    async def test_none_without_secure_is_the_more_serious_variant(self) -> None:
        """A browser rejects this cookie outright, so it is broken as well as
        unsafe — and a user reading "missing SameSite" would not learn that."""
        result = await MissingSameSiteAttribute().detect(
            context(cookie(same_site=SameSite.NONE, secure=False))
        )

        assert result is not None
        assert result.detail_code == "samesite_none_without_secure"
        assert "without Secure" in (result.evidence[0].observed or "")

    async def test_an_expired_cookie_is_not_a_finding(self) -> None:
        assert await MissingSameSiteAttribute().detect(context(cookie(max_age=0))) is None


# ── COK-004 — scope and lifetime ──────────────────────────────────────


class TestWeakConfiguration:
    async def test_a_domain_broader_than_the_host_is_reported(self) -> None:
        result = await WeakCookieConfiguration().detect(
            context(cookie("sess", domain="example.com"), domain="app.example.com")
        )

        assert result is not None
        assert result.detail_code == "weak_cookie_scope"
        assert "Domain=example.com" in (result.evidence[0].observed or "")

    async def test_a_leading_dot_is_not_the_test(self) -> None:
        """`Domain=example.com` and `.example.com` behave identically in current
        browsers, so testing for the dot would miss half of them."""
        result = await WeakCookieConfiguration().detect(
            context(cookie("sess", domain=".example.com"), domain="app.example.com")
        )
        assert result is not None

    async def test_a_domain_equal_to_the_host_is_not_broad(self) -> None:
        """Setting it explicitly is redundant, not insecure — and redundancy is
        not a security finding."""
        result = await WeakCookieConfiguration().detect(
            context(cookie("sess", domain="example.com"), domain="example.com")
        )
        assert result is None

    async def test_no_domain_attribute_is_the_safe_default(self) -> None:
        assert await WeakCookieConfiguration().detect(context(cookie("sess"))) is None

    async def test_a_long_lived_credential_cookie_is_reported(self) -> None:
        two_years = 2 * 365 * 24 * 60 * 60
        result = await WeakCookieConfiguration().detect(
            context(cookie("session_id", max_age=two_years))
        )

        assert result is not None
        assert "Max-Age=" in (result.evidence[0].observed or "")

    async def test_a_long_lived_preference_cookie_is_not_reported(self) -> None:
        """A year-long preference is normal and correct. Reporting every one would
        bury the year-long session cookie among dozens of them."""
        two_years = 2 * 365 * 24 * 60 * 60
        assert (
            await WeakCookieConfiguration().detect(context(cookie("language", max_age=two_years)))
            is None
        )

    async def test_a_short_lived_credential_cookie_is_not_reported(self) -> None:
        """Thirty days is an ordinary "remember me"."""
        thirty_days = 30 * 24 * 60 * 60
        assert (
            await WeakCookieConfiguration().detect(
                context(cookie("session_id", max_age=thirty_days))
            )
            is None
        )

    async def test_it_declares_medium_confidence(self) -> None:
        """`SCANNER_CATALOG.md` reserves High for what is directly observed and
        unambiguous. That the `Domain` is broad is observed; that it is WRONG is
        an inference, and the confidence has to say which is which."""
        assert WeakCookieConfiguration.confidence == Confidence.MEDIUM
        assert WeakCookieConfiguration.confidence_strategy == "heuristic"


# ── The property that outranks all of the above ───────────────────────


class TestEvidenceNeverLeaksTheValue:
    async def test_no_rule_puts_a_cookie_value_in_evidence(self) -> None:
        """THE MOST IMPORTANT TEST IN THIS FILE.

        A session cookie's value IS the credential. A finding quoting one would
        write a live token into the database, into every report generated from it,
        and into whatever the customer forwards that report to — a security
        product leaking the thing it exists to protect.
        """
        secret = "s%3AtotallySecretSessionToken.abc123XYZ"
        target = cookie("PHPSESSID", value=secret, domain="example.com", max_age=99_999_999)
        ctx = context(target, domain="app.example.com")

        for rule in (
            MissingSecureFlag(),
            MissingHttpOnlyFlag(),
            MissingSameSiteAttribute(),
            WeakCookieConfiguration(),
        ):
            result = await rule.detect(ctx)
            assert result is not None, rule.rule_id

            rendered = " ".join(
                str(part)
                for item in result.evidence
                for part in (item.subject, item.observed, item.expected, item.location, item.raw)
            )
            assert secret not in rendered, f"{rule.rule_id} leaked the cookie value"
            assert "totallySecret" not in rendered, rule.rule_id

    async def test_the_raw_attribute_line_redacts_the_value(self) -> None:
        """`raw` is meant to look like the `Set-Cookie` line a customer would
        recognise, so that it is comparable against their configuration — with
        `<redacted>` where the credential was, so it is not quotable as one."""
        result = await MissingSecureFlag().detect(
            context(cookie("PHPSESSID", value="live-token", http_only=True))
        )

        assert result is not None
        raw = result.evidence[0].raw or ""
        assert raw.startswith("PHPSESSID=<redacted>")
        assert "live-token" not in raw
        # The flags that ARE set stay visible — that is the point of quoting it.
        assert "HttpOnly" in raw


# ── Pack-level guarantees ─────────────────────────────────────────────


class TestPackContract:
    def test_every_rule_is_passive(self) -> None:
        """ADR-006. These rules read a jar parsed from a response fetched for
        other reasons; none may acquire an HTTP client."""
        import inspect

        from app.scanners.rules.cookies import base

        for module in (
            "cok_001_missing_secure",
            "cok_002_missing_httponly",
            "cok_003_missing_samesite",
            "cok_004_weak_configuration",
        ):
            source = inspect.getsource(
                __import__(f"app.scanners.rules.cookies.{module}", fromlist=["x"])
            )
            for forbidden in ("httpx", "requests", "aiohttp", "socket", "urlopen"):
                assert forbidden not in source, f"{module} reaches for {forbidden}"

        assert "httpx" not in inspect.getsource(base)

    def test_every_rule_names_its_knowledge_base_article(self) -> None:
        """A finding whose article does not resolve renders with a rule id and no
        guidance — which is the whole product missing from the screen."""
        for rule_class in (
            MissingSecureFlag,
            MissingHttpOnlyFlag,
            MissingSameSiteAttribute,
            WeakCookieConfiguration,
        ):
            assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"
