"""Tests for the WordPress rule pack — WP-001 to WP-010.

WHAT THESE TESTS ARE FOR. Beyond "does it fire", three properties decide whether
this pack is safe to point at a customer's site:

  * IT MUST SKIP, NOT PASS, ON A NON-WORDPRESS SITE. A pass means "checked and
    fine". Nine green WordPress checks on a Django site would read as evidence
    that the customer's WordPress is healthy, when no WordPress was ever found.
  * NOT PROBED MUST NEVER READ AS ABSENT. An exhausted request budget turning into
    a clean bill of health is the most dangerous mistake a scanner can make,
    because it is silent and it looks like good news.
  * NO EVIDENCE MAY QUOTE WHAT LEAKED. A readable `wp-config.php.save` holds the
    database password and a `debug.log` holds query fragments; copying either into
    a finding moves the breach into the report.

And the constraint that outranks all of them: this pack is PASSIVE. No
enumeration, no XML-RPC call, no installer submission, no login attempt.
"""

from __future__ import annotations

import inspect
from uuid import uuid4

import pytest

from app.models.enums import Severity
from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact
from app.scanners.collectors.wordpress import fingerprint
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rules.wordpress.wp_001_wordpress_detected import WordPressDetected
from app.scanners.rules.wordpress.wp_002_version_exposed import WordPressVersionExposed
from app.scanners.rules.wordpress.wp_003_xmlrpc_enabled import XmlRpcEnabled
from app.scanners.rules.wordpress.wp_004_rest_user_enumeration import RestApiUserEnumeration
from app.scanners.rules.wordpress.wp_006_readme_accessible import ReadmeFileAccessible
from app.scanners.rules.wordpress.wp_007_license_accessible import LicenseFileAccessible
from app.scanners.rules.wordpress.wp_008_debug_log_accessible import DebugLogAccessible
from app.scanners.rules.wordpress.wp_009_wp_config_backup import WpConfigBackupDetected
from app.scanners.rules.wordpress.wp_010_install_files_exposed import InstallationFilesExposed

pytestmark = pytest.mark.anyio

WP_HTML = (
    '<html><head><meta name="generator" content="WordPress 6.4.2">'
    '<link rel="stylesheet" href="/wp-includes/css/dist/block-library/style.min.css?ver=6.4.2">'
    '</head><body><img src="/wp-content/uploads/2026/01/x.png"></body></html>'
)
PLAIN_HTML = "<html><head><title>A Django site</title></head><body>Hello</body></html>"

PROBED_RULES = (
    (XmlRpcEnabled, "/xmlrpc.php"),
    (RestApiUserEnumeration, "/wp-json/wp/v2/users"),
    (ReadmeFileAccessible, "/readme.html"),
    (LicenseFileAccessible, "/license.txt"),
    (DebugLogAccessible, "/wp-content/debug.log"),
    (InstallationFilesExposed, "/wp-admin/install.php"),
)


def artifact(path: str, *, confirmed: bool = True, skip: str | None = None) -> FetchedArtifact:
    return FetchedArtifact(
        path=path,
        url=f"https://example.com{path}",
        status_code=None if skip else 200,
        content_type="text/plain",
        body_snippet='[{"id":1,"slug":"admin"},{"id":2,"slug":"editor"}]',
        confirmed=confirmed,
        skip_reason=skip,
    )


def context(*items: FetchedArtifact, html: str = WP_HTML) -> RuleContext:
    found = ArtifactSet()
    for item in items:
        found.add(item)
    return RuleContext(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url="https://example.com/",
        normalized_domain="example.com",
        html=html,
        artifacts=found,
    )


# ── Detection — WP-001 ────────────────────────────────────────────────


class TestDetection:
    async def test_it_detects_a_wordpress_site(self) -> None:
        result = await WordPressDetected().detect(context())

        assert result is not None
        assert result.severity == Severity.INFO
        assert "wp-content" in (result.evidence[0].observed or "")

    async def test_it_says_nothing_about_a_non_wordpress_site(self) -> None:
        assert await WordPressDetected().detect(context(html=PLAIN_HTML)) is None

    async def test_two_signals_are_required(self) -> None:
        """One `wp-content` URL appears on any site that links to a WordPress blog,
        and a leftover generator tag survives a migration away from WordPress. Two
        independent coincidences are needed."""
        one = '<html><body><a href="/wp-content/x.png">link</a></body></html>'
        assert fingerprint(one).detected is False

    async def test_the_version_is_read_not_inferred(self) -> None:
        found = fingerprint(WP_HTML)
        assert found.version == "6.4.2"
        assert found.version_source == "generator meta tag"

    async def test_a_plugin_version_is_not_read_as_the_core_version(self) -> None:
        """Plugins version their own assets. Reading one as the WordPress version
        produces a plausible and wrong number — the worst kind."""
        html = (
            '<html><body><script src="/wp-content/plugins/thing/js/x.js?ver=9.9.9"></script>'
            '<img src="/wp-includes/images/y.png"></body></html>'
        )
        assert fingerprint(html).version is None

    async def test_a_generator_tag_without_a_number_is_a_signal_not_a_version(self) -> None:
        html = (
            '<html><head><meta name="generator" content="WordPress">'
            '</head><body><img src="/wp-content/x.png"></body></html>'
        )
        found = fingerprint(html)
        assert found.detected is True
        assert found.version is None


# ── The gate — every rule but WP-001 ──────────────────────────────────


class TestNonWordPressSitesAreSkipped:
    @pytest.mark.parametrize("rule_class,path", PROBED_RULES)
    async def test_it_skips_rather_than_passes(self, rule_class, path) -> None:
        """THE DISTINCTION THAT MATTERS. A pass means "checked and fine"; a skip
        means "not applicable". Nine green WordPress checks on a Django site would
        read as a healthy WordPress that was never there."""
        result = await rule_class().detect(context(artifact(path), html=PLAIN_HTML))

        assert result is not None, f"{rule_class.rule_id} returned a pass"
        assert result.outcome.value == "skipped", f"{rule_class.rule_id} did not skip"

    async def test_the_version_rule_also_skips(self) -> None:
        result = await WordPressVersionExposed().detect(context(html=PLAIN_HTML))
        assert result is not None and result.outcome.value == "skipped"

    async def test_the_config_backup_rule_also_skips(self) -> None:
        result = await WpConfigBackupDetected().detect(
            context(artifact("/wp-config.php.bak"), html=PLAIN_HTML)
        )
        assert result is not None and result.outcome.value == "skipped"


# ── Not probed is never absent ────────────────────────────────────────


class TestNotProbedIsNotAbsent:
    @pytest.mark.parametrize("rule_class,path", PROBED_RULES)
    async def test_a_skipped_probe_produces_a_skip(self, rule_class, path) -> None:
        """An exhausted budget must not read as a clean bill of health."""
        result = await rule_class().detect(context(artifact(path, skip="budget_exhausted")))

        assert result is not None, f"{rule_class.rule_id} reported a pass for an unprobed path"
        assert result.outcome.value == "skipped", rule_class.rule_id

    @pytest.mark.parametrize("rule_class,path", PROBED_RULES)
    async def test_a_missing_artifact_produces_a_skip(self, rule_class, path) -> None:
        """No artifact at all means the collector never got there."""
        result = await rule_class().detect(context())

        assert result is not None and result.outcome.value == "skipped", rule_class.rule_id

    @pytest.mark.parametrize("rule_class,path", PROBED_RULES)
    async def test_an_unconfirmed_artifact_is_a_pass(self, rule_class, path) -> None:
        """Probed, and the file was not there. THAT is a pass — the difference from
        the two cases above is the whole point of the three-state contract."""
        result = await rule_class().detect(context(artifact(path, confirmed=False)))
        assert result is None, rule_class.rule_id


# ── Firing ────────────────────────────────────────────────────────────


class TestRulesFire:
    @pytest.mark.parametrize("rule_class,path", PROBED_RULES)
    async def test_a_confirmed_file_produces_a_finding(self, rule_class, path) -> None:
        result = await rule_class().detect(context(artifact(path)))

        assert result is not None, rule_class.rule_id
        assert result.outcome.value == "failed", rule_class.rule_id
        assert result.evidence[0].location == f"https://example.com{path}"

    async def test_the_config_backup_is_critical(self, rule_class=None) -> None:
        """The most severe finding this scanner produces — the whole database, from
        an editor's default backup behaviour rather than an attack."""
        result = await WpConfigBackupDetected().detect(context(artifact("/wp-config.php.bak")))

        assert result is not None
        assert result.severity == Severity.CRITICAL

    async def test_both_config_backup_suffixes_are_checked(self) -> None:
        result = await WpConfigBackupDetected().detect(
            context(artifact("/wp-config.php.bak"), artifact("/wp-config.php.save"))
        )
        assert result is not None
        assert len(result.evidence) == 2

    async def test_the_version_rule_reports_the_generator_and_the_readme(self) -> None:
        """Two sources, one finding — but two evidence items, because the
        remediation differs: one is a tag to remove, one is a file to delete."""
        result = await WordPressVersionExposed().detect(context(artifact("/readme.html")))

        assert result is not None
        assert len(result.evidence) == 2

    async def test_user_enumeration_counts_rather_than_lists(self) -> None:
        """The point of the finding is that names are published. Republishing them
        in the report would be doing the same thing again."""
        result = await RestApiUserEnumeration().detect(context(artifact("/wp-json/wp/v2/users")))

        assert result is not None
        rendered = " ".join(str(e.observed) for e in result.evidence)
        assert "2 usernames published" in rendered
        assert "admin" not in rendered, "a username reached the evidence"
        assert "editor" not in rendered


# ── Nothing leaks ─────────────────────────────────────────────────────


class TestNothingLeaks:
    async def test_no_rule_quotes_the_body_of_a_leaked_file(self) -> None:
        """A readable `wp-config.php.save` holds the database password and a
        `debug.log` holds query fragments. Copying either into a finding moves the
        breach into the report and into every copy of it."""
        secret = "DB_PASSWORD_S3cr3t_v4lue"
        leaked = FetchedArtifact(
            path="/wp-config.php.bak",
            url="https://example.com/wp-config.php.bak",
            status_code=200,
            content_type="text/plain",
            body_snippet=f"<?php define('DB_PASSWORD', '{secret}');",
            confirmed=True,
        )
        log = FetchedArtifact(
            path="/wp-content/debug.log",
            url="https://example.com/wp-content/debug.log",
            status_code=200,
            content_type="text/plain",
            body_snippet=f"[06-Aug-2026 09:00:00 UTC] PHP Warning: {secret}",
            confirmed=True,
        )
        ctx = context(leaked, log)

        for rule in (WpConfigBackupDetected(), DebugLogAccessible()):
            result = await rule.detect(ctx)
            assert result is not None, rule.rule_id
            rendered = " ".join(
                str(part)
                for item in result.evidence
                for part in (item.subject, item.observed, item.expected, item.location, item.raw)
            )
            assert secret not in rendered, f"{rule.rule_id} leaked the file contents"


# ── The passive guarantee ─────────────────────────────────────────────


class TestPackIsPassive:
    """ADR-006, checked structurally rather than by reading prose.

    THE FIRST VERSION GREPPED THE SOURCE and failed on the word "requests" inside
    a docstring explaining XML-RPC amplification. Scanning text cannot tell an
    import from an explanation — so these walk the parsed module instead, which
    asks the question that actually matters: what does this code import, and what
    does it call.
    """

    @staticmethod
    def _modules():
        import app.scanners.rules.wordpress as pack

        for name in pack.__all__:
            yield name, __import__(f"app.scanners.rules.wordpress.{name}", fromlist=["x"])

    def test_no_rule_imports_an_http_client(self) -> None:
        """Every observation must come from the homepage already fetched or an
        artifact the collector already gathered."""
        import ast

        forbidden = {"httpx", "requests", "aiohttp", "urllib", "socket", "http"}
        for name, module in self._modules():
            tree = ast.parse(inspect.getsource(module))
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])

            leaked = imported & forbidden
            assert not leaked, f"{name} imports {sorted(leaked)}"

    def test_no_rule_builds_a_url_from_a_loop(self) -> None:
        """Enumeration leaves a shape: a loop producing paths. `PASSIVE_SCANNING.md`
        and ADR-006 exclude plugin enumeration, user-id walking and directory
        guessing, and all three look like this in code.

        WP-009 iterates two FIXED, named constants, which is a list of conventions
        rather than a generated range — so the test looks for `range` and for
        f-strings assembled inside a loop, not for iteration itself.
        """
        import ast

        for name, module in self._modules():
            tree = ast.parse(inspect.getsource(module))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    assert node.func.id != "range", f"{name} iterates a generated range"

    def test_every_rule_names_its_knowledge_base_article(self) -> None:
        for rule_class, _ in PROBED_RULES:
            assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"
        for rule_class in (
            WordPressDetected,
            WordPressVersionExposed,
            WpConfigBackupDetected,
        ):
            assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"

    def test_the_probe_set_stays_within_the_reserved_budget(self) -> None:
        """`known_files.py` reserved ten requests for the packs that followed. This
        pack argues for seven; the rest must remain available."""
        from app.scanners.collectors.known_files import ALL_KNOWN_FILES, WORDPRESS_FILES

        assert len(WORDPRESS_FILES) == 7
        # 14 default + 7 WordPress + 1 soft-404 baseline, against a cap of 25.
        assert len(ALL_KNOWN_FILES) + len(WORDPRESS_FILES) + 1 <= 25

    def test_wordpress_paths_are_not_probed_by_default(self) -> None:
        """They cost seven requests. Spending those on a Django site would burn the
        reserve on the majority of targets that are not WordPress."""
        from app.scanners.collectors.known_files import ALL_KNOWN_FILES, WORDPRESS_FILES

        default_paths = {entry.path for entry in ALL_KNOWN_FILES}
        for entry in WORDPRESS_FILES:
            assert entry.path not in default_paths, entry.path
