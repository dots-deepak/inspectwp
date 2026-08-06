"""Tests for `/security-checks` — docs/04_API/knowledge_base.md §5–§6.

WHAT THESE TESTS ARE FOR. Three things about this endpoint family can break in
ways that look like something else:

  * `/categories` is shadowed by `/{rule_id}` unless it is declared first, and the
    symptom is a 404 that reads as a missing endpoint.
  * These routes are PUBLIC. A dependency added later — a rate limiter, an audit
    hook, anything that pulls in `ActiveUser` — would make the catalog 401 for the
    prospective customers §60 says it exists for.
  * The response must never carry `internal_notes` (§192), and a schema change is
    exactly how that leaks.

Each of those gets a test that fails loudly rather than subtly.
"""

from __future__ import annotations

import pytest

from app.models.enums import RuleCategory
from app.scanners.rule_engine import registry
from app.scanners.rule_engine.base_rule import BaseRule
from app.services.catalog import CATEGORY_INFO, CatalogService

pytestmark = pytest.mark.requires_db


# ── Routing ───────────────────────────────────────────────────────────


class TestRouting:
    def test_categories_is_not_shadowed_by_the_rule_id_route(self, client) -> None:
        """The ordering trap. `/{rule_id}` matches the literal `categories`.

        Declared in the wrong order this returns 404 while looking for a rule
        named `CATEGORIES`, which reads as "the endpoint was never built".
        """
        response = client.get("/api/v1/security-checks/categories")

        assert response.status_code == 200, response.text
        assert "data" in response.json(), "matched /{rule_id} instead of /categories"

    def test_an_unknown_rule_id_is_a_404(self, client) -> None:
        assert client.get("/api/v1/security-checks/ZZZ-999").status_code == 404


# ── Public access — §58, §60 ──────────────────────────────────────────


class TestPublicAccess:
    @pytest.mark.parametrize(
        "path",
        ["/api/v1/security-checks", "/api/v1/security-checks/categories"],
    )
    def test_no_authentication_is_required(self, client, path) -> None:
        """§58 / `AUTHENTICATION.md` §14 — and the absence of a dependency is the
        only thing enforcing it, so this is the test that catches a future
        `ActiveUser` added for an unrelated reason."""
        response = client.get(path)
        assert response.status_code == 200, response.text

    def test_a_rule_is_readable_without_a_token(self, client) -> None:
        rule_id = client.get("/api/v1/security-checks").json()[0]["rule_id"]
        assert client.get(f"/api/v1/security-checks/{rule_id}").status_code == 200

    def test_the_response_is_shared_cacheable(self, client) -> None:
        """§6.5's own header. `public`, not `private` — safe only because §62
        guarantees the payload does not vary by caller."""
        response = client.get("/api/v1/security-checks/categories")
        assert response.headers["cache-control"] == "public, max-age=3600"


# ── What must never be exposed ────────────────────────────────────────


class TestDisclosure:
    def test_internal_notes_never_appears(self, client) -> None:
        """§192 — it "may contain detection tuning detail or false-positive
        analysis that would help someone evade a check"."""
        assert "internal_notes" not in client.get("/api/v1/security-checks").text

    def test_the_uuid_primary_key_is_not_published(self, client) -> None:
        """§180 — `rule_id` IS the identifier. Publishing both would create a
        second name for one concept."""
        first = client.get("/api/v1/security-checks").json()[0]
        assert "id" not in first
        assert first["rule_id"]

    def test_no_tenant_field_is_reachable(self, client) -> None:
        """§62 — "Neither resource contains a finding, a website, or a score.""" ""
        body = client.get("/api/v1/security-checks").text
        for leaked in ("website_id", "owner_id", "project_id", "finding_id", "scan_session_id"):
            assert leaked not in body, leaked


# ── The 22 documented fields — §5.1 ───────────────────────────────────


class TestFields:
    def test_every_documented_field_is_present(self, client) -> None:
        """§5.1's field reference, in full.

        Written out rather than derived from the schema, so a field REMOVED from
        the schema fails here instead of silently disappearing from the contract.
        """
        expected = {
            "rule_id",
            "slug",
            "rule_name",
            "rule_version",
            "category",
            "scanner_module",
            "severity",
            "confidence_strategy",
            "status",
            "enabled",
            "cvss_base_score",
            "cvss_vector",
            "owasp_category",
            "cwe_id",
            "cwe_name",
            "knowledge_base_id",
            "supports_verification",
            "evidence_type",
            "documentation_url",
            "introduced_in_version",
            "deprecated_in_version",
            "created_at",
            "updated_at",
        }
        first = client.get("/api/v1/security-checks").json()[0]
        assert expected <= set(first), expected - set(first)

    def test_rule_id_lookup_is_case_insensitive(self, client) -> None:
        """`hdr-001` is a typo, not a different resource."""
        rule_id = client.get("/api/v1/security-checks").json()[0]["rule_id"]
        response = client.get(f"/api/v1/security-checks/{rule_id.lower()}")
        assert response.status_code == 200, response.text
        assert response.json()["rule_id"] == rule_id

    def test_owasp_and_cwe_are_single_values_not_lists(self, client) -> None:
        """§130–131 type both as `string` where the columns hold arrays.

        §5.1's type matters: a client links `CWE-693` to a CWE page, and it cannot
        link `CWE-693, CWE-16`.
        """
        for check in client.get("/api/v1/security-checks").json():
            for field in ("owasp_category", "cwe_id"):
                assert check[field] is None or isinstance(check[field], str), check["rule_id"]


# ── Derived fields ────────────────────────────────────────────────────


class TestDerivedFields:
    def test_enabled_requires_production_and_is_enabled(self) -> None:
        """§127 — "whether the rule executes in normal scans".

        BOTH CONDITIONS, matching `list_executable()` and the partial index behind
        it. Deriving from `status` alone reports a disabled production rule as
        enabled, which on a public capability page claims a check the scanner does
        not run.
        """
        from types import SimpleNamespace

        from app.models.enums import RuleStatus

        production_on = SimpleNamespace(status=RuleStatus.PRODUCTION, is_enabled=True)
        production_off = SimpleNamespace(status=RuleStatus.PRODUCTION, is_enabled=False)
        draft_on = SimpleNamespace(status=RuleStatus.DRAFT, is_enabled=True)

        assert CatalogService._enabled(production_on) is True
        assert CatalogService._enabled(production_off) is False
        assert CatalogService._enabled(draft_on) is False

    def test_the_behavioural_fields_come_from_the_rule_class(self, client) -> None:
        """§5.4 — `supports_verification` and `evidence_type` describe what the
        rule DOES, so they are read from the class, not a column.

        Checked against the registry rather than a literal: the point is that the
        two agree, which is the property a column cannot guarantee.
        """
        for check in client.get("/api/v1/security-checks").json():
            rule = registry.get(check["rule_id"])
            if rule is None:
                continue
            assert check["supports_verification"] == rule.supports_verification, check["rule_id"]
            assert check["confidence_strategy"] == rule.confidence_strategy, check["rule_id"]

    def test_every_current_rule_is_deterministic(self) -> None:
        """The default's justification, pinned.

        `BaseRule.confidence_strategy` defaults to `deterministic` on the argument
        that every rule in the catalog inspects a value actually observed in a
        response — which is what `PASSIVE_SCANNING.md` requires and what makes
        "Confidence: High only when directly observed, never infer" achievable.

        THIS TEST IS EXPECTED TO BE EDITED, NOT DELETED. The first heuristic rule
        should set `confidence_strategy = "heuristic"` and add itself to the
        exceptions below — which forces the author to notice that the field exists.
        """
        #: Rules that legitimately infer rather than observe. Each one is here
        #: because the JUDGEMENT is inferred, not because the observation is
        #: uncertain — COK-004 sees the `Domain` attribute perfectly well; what it
        #: cannot know is whether the breadth was intended.
        declared_heuristic = {
            # The `Domain` attribute is observed; that its breadth is WRONG is not.
            "COK-004",
            # The plugin slug is observed exactly; that the asset's `?ver=` is the
            # plugin's release is an inference — WordPress defaults it that way and
            # a plugin may pass anything.
            "WP-011",
            # The theme slugs are observed; that one is a CHILD of the other is
            # inferred from which stylesheet was enqueued.
            "WP-012",
        }

        heuristic = {
            rule.rule_id
            for rule in registry.all_rules()
            if rule.confidence_strategy != "deterministic"
        }
        undeclared = sorted(heuristic - declared_heuristic)
        assert undeclared == [], f"declare these in the test's exception list: {undeclared}"

        # And the reverse: a rule declared heuristic here that has since become
        # deterministic should lose the exception, or the list rots into a
        # permission slip nobody rereads.
        stale = sorted(declared_heuristic - heuristic)
        assert stale == [], f"no longer heuristic, remove from the list: {stale}"

    def test_a_catalogued_rule_with_no_class_falls_back_to_defaults(self, client) -> None:
        """A rule row whose pack is not loaded must not 500.

        The catalog table and the registry are populated independently, so this is
        a deployment shape rather than a data error — and a public documentation
        endpoint that 500s because a pack is missing is the worse failure.
        """
        for check in client.get("/api/v1/security-checks").json():
            if registry.get(check["rule_id"]) is None:
                assert check["confidence_strategy"] == BaseRule.confidence_strategy
                assert check["supports_verification"] == BaseRule.supports_verification


# ── Categories — §6.5 ─────────────────────────────────────────────────


class TestCategories:
    def test_every_category_is_listed_even_with_no_rules(self, client) -> None:
        """Four rule packs are specified and unbuilt.

        A client receiving five categories cannot know two are missing. `0` says
        so — the same choice the Score Engine makes in reporting an unassessed
        category rather than omitting it.
        """
        data = client.get("/api/v1/security-checks/categories").json()["data"]
        returned = {row["category"] for row in data}
        assert returned == {str(category) for category in RuleCategory}
        assert len(data) == len(CATEGORY_INFO)

    def test_counts_are_computed_from_the_catalog(self, client) -> None:
        """§313 — "generated from the catalog rather than maintained by hand"."""
        data = client.get("/api/v1/security-checks/categories").json()["data"]
        checks = client.get("/api/v1/security-checks").json()

        for row in data:
            actual = [c for c in checks if c["category"] == row["category"]]
            assert row["rule_count"] == len(actual), row["category"]
            assert row["enabled_rule_count"] == sum(1 for c in actual if c["enabled"])

    def test_the_severity_breakdown_sums_to_the_rule_count(self, client) -> None:
        for row in client.get("/api/v1/security-checks/categories").json()["data"]:
            assert sum(row["severity_breakdown"].values()) == row["rule_count"], row["category"]

    def test_all_five_severities_are_always_present(self, client) -> None:
        """Zero is a real answer; an omitted key reads as unknown."""
        for row in client.get("/api/v1/security-checks/categories").json()["data"]:
            assert set(row["severity_breakdown"]) == {
                "critical",
                "high",
                "medium",
                "low",
                "info",
            }

    def test_every_category_carries_copy_a_user_can_read(self, client) -> None:
        for row in client.get("/api/v1/security-checks/categories").json()["data"]:
            assert row["display_name"] and row["display_name"] != row["category"]
            assert row["description"].endswith("."), row["category"]


# ── Consistency with what the scanner actually runs ───────────────────


class TestCatalogMatchesTheScanner:
    def test_the_catalog_covers_every_registered_rule(self, client) -> None:
        """A rule that runs and is not in the catalog is a check the product
        performs and does not document."""
        published = {c["rule_id"] for c in client.get("/api/v1/security-checks").json()}
        registered = {rule.rule_id for rule in registry.all_rules()}
        assert registered - published == set(), registered - published
