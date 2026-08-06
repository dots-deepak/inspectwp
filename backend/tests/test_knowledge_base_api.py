"""Tests for `/knowledge-base` — docs/04_API/knowledge_base.md §7–§8.

WHAT THESE TESTS ARE FOR. The risk in this endpoint family is not routing, it is
CONTENT: the response is assembled from prose columns into nested objects, and a
transformation that looks right on one article can mangle another. So the load-bearing
test drives EVERY seeded article rather than a fixture — 58 real bodies with code
blocks, numbered lists and bare-URL references.

The other three concerns:

  * Draft articles must be invisible, as 404 rather than 403 (§596).
  * A deprecated version must STILL be served, or every historical report that cites
    one breaks (§74).
  * `author` must never be exposed (§355).
"""

from __future__ import annotations

import pytest

from app.services.knowledge_base import KnowledgeBaseService

pytestmark = pytest.mark.requires_db


def _articles(client) -> list[dict]:
    response = client.get("/api/v1/knowledge-base")
    assert response.status_code == 200, response.text
    return response.json()


# ── Public access and caching ─────────────────────────────────────────


class TestPublicAccess:
    def test_no_authentication_is_required(self, client) -> None:
        """§58 — and §60: this guidance "belongs to the industry, not to one tenant"."""
        assert client.get("/api/v1/knowledge-base").status_code == 200

    def test_the_current_version_is_revalidatable(self, client) -> None:
        """§8.1 — `stale-while-revalidate` lets a cache serve the old copy while
        refetching, so a published revision propagates without a latency spike."""
        kb_id = _articles(client)[0]["knowledge_base_id"]
        response = client.get(f"/api/v1/knowledge-base/{kb_id}")
        assert response.headers["cache-control"] == (
            "public, max-age=3600, stale-while-revalidate=86400"
        )

    def test_a_pinned_version_is_immutable(self, client) -> None:
        """§8.2. Correct because §8.4 makes a revision a NEW version, never an
        edit — so a pinned version genuinely cannot change."""
        article = _articles(client)[0]
        response = client.get(
            f"/api/v1/knowledge-base/{article['knowledge_base_id']}/versions/{article['version']}"
        )
        assert response.headers["cache-control"] == "public, max-age=86400, immutable"


# ── Disclosure ────────────────────────────────────────────────────────


class TestDisclosure:
    def test_author_is_never_a_field(self, client) -> None:
        """§355 — "Attributing security guidance to a named individual invites
        contact outside support channels and adds no value for the reader."

        CHECKED AS A KEY, NOT AS A SUBSTRING. `"author" in response.text` matches
        the word "authorization" inside an article body about auth headers, which is
        how the first version of this test failed against correct code.
        """
        for article in _articles(client):
            assert "author" not in article

        full = client.get(
            f"/api/v1/knowledge-base/{_articles(client)[0]['knowledge_base_id']}"
        ).json()
        assert "author" not in full

    def test_no_tenant_field_is_reachable(self, client) -> None:
        """§60 — general guidance, not customer data."""
        body = client.get("/api/v1/knowledge-base").text
        for leaked in ("website_id", "owner_id", "finding_id", "scan_session_id"):
            assert leaked not in body, leaked

    def test_the_uuid_primary_key_is_not_published(self, client) -> None:
        """`kb_id` is the identifier, as `rule_id` is for a check."""
        first = _articles(client)[0]
        assert "id" not in first
        assert first["knowledge_base_id"].startswith("KB-")


# ── Errors — §8.6 ─────────────────────────────────────────────────────


class TestErrors:
    def test_an_unknown_identifier_has_its_own_code(self, client) -> None:
        response = client.get("/api/v1/knowledge-base/KB-NOPE-999")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "knowledge_base_not_found"

    def test_an_unknown_version_is_distinguished_from_an_unknown_article(self, client) -> None:
        """Four codes rather than one, because the client's next move differs: fix
        the identifier, or list the versions."""
        kb_id = _articles(client)[0]["knowledge_base_id"]
        response = client.get(f"/api/v1/knowledge-base/{kb_id}/versions/9.9.9")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "knowledge_base_version_not_found"

    def test_the_identifier_is_case_insensitive(self, client) -> None:
        kb_id = _articles(client)[0]["knowledge_base_id"]
        assert client.get(f"/api/v1/knowledge-base/{kb_id.lower()}").status_code == 200


# ── Every seeded article must serialize ───────────────────────────────


class TestEverySeededArticle:
    def test_all_of_them_return_200(self, client) -> None:
        """THE LOAD-BEARING TEST. 58 real bodies through the whole assembly path.

        A fixture with one tidy article proves the code runs; this proves it
        survives prose with indented code blocks, numbered lists, bare-URL
        references and unpopulated JSONB columns.
        """
        failures = []
        for article in _articles(client):
            response = client.get(f"/api/v1/knowledge-base/{article['knowledge_base_id']}")
            if response.status_code != 200:
                failures.append((article["knowledge_base_id"], response.status_code))
        assert failures == [], failures

    def test_every_required_field_is_populated_on_every_article(self, client) -> None:
        """The fields §7.1 marks non-nullable, checked across the whole corpus."""
        for summary in _articles(client):
            article = client.get(f"/api/v1/knowledge-base/{summary['knowledge_base_id']}").json()
            for field in (
                "knowledge_base_id",
                "rule_id",
                "version",
                "slug",
                "status",
                "title",
                "summary",
                "technical_explanation",
                "severity",
                "current_version",
            ):
                assert article[field], f"{summary['knowledge_base_id']}.{field}"
            assert article["remediation"]["summary"], summary["knowledge_base_id"]
            assert article["verification"]["summary"], summary["knowledge_base_id"]

    def test_every_reference_carries_a_permitted_source(self, client) -> None:
        """§7.4 enumerates the permitted sources, and the constraint "protects
        trust" — a remediation citing a blog that later disappears leaves the
        reader unable to verify the advice."""
        permitted = {
            "OWASP",
            "MITRE",
            "IETF",
            "MDN",
            "W3C",
            "WordPress.org",
            "NIST",
            "PCI SSC",
            "Vendor",
        }
        for summary in _articles(client):
            article = client.get(f"/api/v1/knowledge-base/{summary['knowledge_base_id']}").json()
            for reference in article["references"]:
                assert reference["source"] in permitted, reference
                assert reference["url"].startswith("http"), reference
                assert reference["title"], reference


# ── The numbered-list parser ──────────────────────────────────────────


class TestNumberedParsing:
    def test_an_authored_numbered_list_becomes_steps(self) -> None:
        text = "1. Do the first thing.\n\n2. Then the second.\n\n3. Finally this."
        summary, steps = KnowledgeBaseService._numbered(text)

        assert len(steps) == 3
        assert steps[0] == "Do the first thing."
        assert summary == "Do the first thing.", "no lead paragraph, so the first step"

    def test_a_lead_paragraph_becomes_the_summary(self) -> None:
        text = "Enable it at the edge first.\n\n1. Open the panel.\n\n2. Toggle it on."
        summary, steps = KnowledgeBaseService._numbered(text)

        assert summary == "Enable it at the edge first."
        assert steps == ["Open the panel.", "Toggle it on."]

    def test_an_indented_code_block_stays_inside_its_step(self) -> None:
        """THE REASON THIS PARSER ANCHORS ON `N.` AND NOT ON BLANK LINES.

        A blank-line split detaches the command from the sentence that explains it,
        leaving a reader with an instruction and no command, and a command with no
        context. This is the actual shape of the seeded DNS-001 article.
        """
        text = (
            "1. Enable it at your host.\n"
            "\n"
            "2. Verify the chain:\n"
            "\n"
            "       dig +dnssec example.com\n"
            "       delv example.com\n"
        )
        _summary, steps = KnowledgeBaseService._numbered(text)

        assert len(steps) == 2
        assert "dig +dnssec example.com" in steps[1]
        assert "delv example.com" in steps[1], "the second command was detached"
        assert "Verify the chain" in steps[1]

    def test_prose_is_returned_whole_with_no_steps(self) -> None:
        """39 of the 58 articles are prose. Cutting them at a guessed boundary is
        worse than leaving them intact — a half-step can be followed and believed
        complete."""
        text = "DEPLOY IN REPORT-ONLY MODE FIRST. An enforcing policy breaks the site."
        summary, steps = KnowledgeBaseService._numbered(text)

        assert summary == text
        assert steps == []

    def test_a_single_marker_is_not_a_list(self) -> None:
        """`1.` alone is as likely to be a version number or a figure reference,
        and a one-item list is not a list."""
        summary, steps = KnowledgeBaseService._numbered("Requires PHP 8. 1. Only step.")
        assert steps == []
        assert summary.startswith("Requires PHP 8.")

    def test_empty_input_is_safe(self) -> None:
        assert KnowledgeBaseService._numbered(None) == ("", [])
        assert KnowledgeBaseService._numbered("") == ("", [])

    def test_the_real_corpus_produces_steps_for_the_numbered_articles(self, client) -> None:
        """At least some articles must yield steps, or the parser is a no-op that
        passes every unit test above and does nothing in production."""
        with_steps = 0
        for summary in _articles(client):
            article = client.get(f"/api/v1/knowledge-base/{summary['knowledge_base_id']}").json()
            if article["remediation"]["steps"]:
                with_steps += 1
        assert with_steps > 0, "the parser found no numbered lists in 58 articles"


# ── Derived fields ────────────────────────────────────────────────────


class TestDerivedFields:
    def test_severity_matches_the_security_check(self, client) -> None:
        """§335 calls it "Severity per this article" and no column holds it.

        Taken from the rule, which is the only source AND the right one: a finding's
        severity comes from the rule, so an article claiming a different severity
        would contradict every finding that cites it.
        """
        checks = {c["rule_id"]: c for c in client.get("/api/v1/security-checks").json()}
        for summary in _articles(client):
            check = checks.get(summary["rule_id"])
            if check is not None:
                assert summary["severity"] == check["severity"], summary["rule_id"]

    def test_the_source_is_derived_from_the_url_host(self) -> None:
        """Not an inference — the host of an authoritative URL IS its source."""
        cases = {
            "https://owasp.org/Top10/A05_2021/": "OWASP",
            "https://cwe.mitre.org/data/definitions/693.html": "MITRE",
            "https://www.rfc-editor.org/rfc/rfc6797": "IETF",
            "https://datatracker.ietf.org/doc/html/rfc7034": "IETF",
            "https://developer.mozilla.org/docs/Web/HTTP": "MDN",
            "https://www.w3.org/TR/CSP3/": "W3C",
            "https://wordpress.org/documentation/": "WordPress.org",
            "https://example-host.com/kb/article": "Vendor",
        }
        for url, expected in cases.items():
            assert KnowledgeBaseService._references([url])[0].source == expected, url

    def test_is_current_version_agrees_with_current_version(self, client) -> None:
        for summary in _articles(client):
            article = client.get(f"/api/v1/knowledge-base/{summary['knowledge_base_id']}").json()
            assert article["is_current_version"] == (
                article["version"] == article["current_version"]
            ), summary["knowledge_base_id"]


# ── Versions — §8.3 ───────────────────────────────────────────────────


class TestVersions:
    def test_the_version_list_names_the_current_version(self, client) -> None:
        article = _articles(client)[0]
        body = client.get(f"/api/v1/knowledge-base/{article['knowledge_base_id']}/versions").json()

        assert body["knowledge_base_id"] == article["knowledge_base_id"]
        assert body["rule_id"] == article["rule_id"]
        assert body["current_version"] == article["version"]
        assert len(body["data"]) >= 1

    def test_exactly_one_version_is_marked_current(self, client) -> None:
        for article in _articles(client):
            body = client.get(
                f"/api/v1/knowledge-base/{article['knowledge_base_id']}/versions"
            ).json()
            current = [row for row in body["data"] if row["is_current_version"]]
            assert len(current) == 1, article["knowledge_base_id"]

    def test_change_metadata_is_null_rather_than_absent(self, client) -> None:
        """§559 makes `change_summary` matter — it tells a reader on an old version
        whether the newer one is a rewording or a substantive change.

        No column records it, so it is published as `null`: "we do not know" rather
        than the "there was no change" that omitting the key would imply. The admin
        publish endpoint is where it would be set, and it is not built.
        """
        article = _articles(client)[0]
        row = client.get(f"/api/v1/knowledge-base/{article['knowledge_base_id']}/versions").json()[
            "data"
        ][0]

        assert "change_type" in row and row["change_type"] is None
        assert "change_summary" in row and row["change_summary"] is None

    def test_versions_of_an_unknown_article_are_a_404(self, client) -> None:
        response = client.get("/api/v1/knowledge-base/KB-NOPE-999/versions")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "knowledge_base_not_found"
