"""The paths a scan probes, and how each one is confirmed.

PURPOSE
    Name every path the file collector requests, with the content signature that
    confirms the file is real and the reason the path is worth a request.

RESPONSIBILITIES
    Data. It fetches nothing and judges nothing — a rule decides severity, this
    decides only whether a response is the file it claims to be.

ARCHITECTURE DECISIONS
    EVERY PATH COSTS A REQUEST TO SOMEONE ELSE'S SERVER, SO EVERY PATH IS
    ARGUED FOR. `RequestBudget` caps a scan at twenty-five additional requests;
    this list spends fourteen, and one more goes on the soft-404 baseline. The
    remaining ten are for the packs that follow — a deliberate constraint, so the
    next pack argues for its paths instead of appending to a list.

    Paths dropped for that reason, recorded so the decision is visible rather
    than looking like an oversight: `/.env.backup`, `/database.sql`,
    `/wp-config.php.old` and `/config.yml`. Each is a real convention and each is
    a near-duplicate of a path already listed, so the marginal finding per
    request is low.

    That constraint is also why there is no `/backup/`, `/old/`, `/test/` or
    `/admin/` here. Those are directory guesses, and guessing directory names is
    brute force — which ADR-006 excludes and the Step 17 brief excludes
    explicitly. Each path below is a file with a KNOWN, FIXED name that a
    specific tool creates.

    A SIGNATURE IS REQUIRED, NOT OPTIONAL.
    Every entry carries a `confirm` predicate, and a path without one cannot be
    added. This is the soft-404 defence: a great many sites answer any unknown
    path with a styled HTML page and status 200, and a probe that trusted the
    status would report a readable `.env` on every one of them.

    The signatures are also deliberately strict. `.git/HEAD` must literally
    start with `ref: ` or be a 40-character hex SHA — not merely "not HTML",
    because "not HTML" matches a plaintext error page too.

    HEAD IS NEVER USED FOR THESE PROBES.
    A `HEAD` would be cheaper and it cannot confirm content, so it cannot
    distinguish a real file from a soft 404. Correctness wins: the request is
    a `GET` with an eight-kilobyte read ceiling, which transfers less than most
    pages while proving what the status alone cannot.

FUTURE INTEGRATION
    A WordPress pack adds its own list in its own module with the same shape and
    shares the same budget. It does not extend this one — a WordPress path in a
    file named `known_files` would make the generic collector WordPress-aware.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

# ══════════════════════════════════════════════════════════════════════
# Signature helpers
# ══════════════════════════════════════════════════════════════════════
#
# Each returns True only when the body is recognisably the file in question.
# All are total: malformed input returns False rather than raising, because a
# raise here would become an ERROR result and silently disable the check.

_HTML_MARKERS = ("<!doctype html", "<html", "<head", "<body", "<script")

#: `.git/HEAD` holds a symbolic ref or a raw commit SHA. Nothing else.
_GIT_HEAD = re.compile(r"^\s*(ref:\s*refs/|[0-9a-f]{40}\s*$)", re.IGNORECASE)

#: A `.git/config` INI section.
_GIT_CONFIG = re.compile(r"^\s*\[core\]|\[remote\s+\"", re.IGNORECASE | re.MULTILINE)

#: `KEY=value` on its own line, which is what a dotenv file is.
#:
#: Requires an uppercase-ish key and an `=`, and at least one such line. A
#: single `=` anywhere would match far too much.
_ENV_ASSIGNMENT = re.compile(r"^[A-Z][A-Z0-9_]{2,}\s*=", re.MULTILINE)

#: A SQL dump's opening statements.
_SQL_DUMP = re.compile(
    r"(?i)\b(CREATE\s+TABLE|INSERT\s+INTO|DROP\s+TABLE|--\s*MySQL dump|"
    r"PostgreSQL database dump|SET\s+SQL_MODE)\b"
)

#: PHP source that was served rather than executed.
_PHP_SOURCE = re.compile(r"<\?php|\bdefine\s*\(\s*['\"]DB_(NAME|USER|PASSWORD)")

#: Archive magic bytes, as they appear once decoded as latin-1 text.
_ARCHIVE_MAGIC = ("PK\x03\x04", "PK\x05\x06", "\x1f\x8b", "BZh", "Rar!", "7z\xbc\xaf")


def _looks_like_html(body: str) -> bool:
    """Whether the body is an HTML document.

    THE CORE SOFT-404 TEST. Every signature below rejects HTML first, because a
    styled error page is the single most common thing a probe actually receives.
    """
    head = body[:2048].lower()
    return any(marker in head for marker in _HTML_MARKERS)


def _is_git_head(body: str, content_type: str | None) -> bool:
    return not _looks_like_html(body) and bool(_GIT_HEAD.match(body))


def _is_git_config(body: str, content_type: str | None) -> bool:
    return not _looks_like_html(body) and bool(_GIT_CONFIG.search(body))


def _is_dotenv(body: str, content_type: str | None) -> bool:
    return not _looks_like_html(body) and bool(_ENV_ASSIGNMENT.search(body))


def _is_json_with(*required: str) -> Callable[[str, str | None], bool]:
    """A signature for a JSON document containing at least one of `required`.

    PARSES the body rather than substring-matching it. A soft-404 HTML page that
    happens to contain the word `dependencies` would satisfy a substring check;
    it will not parse as a JSON object.
    """

    def check(body: str, content_type: str | None) -> bool:
        if _looks_like_html(body):
            return False
        try:
            parsed = json.loads(body)
        except (ValueError, TypeError):
            # A truncated read cannot parse. Fall back to a strict structural
            # test: the document must at least OPEN like a JSON object and name
            # one of the required keys as a quoted key.
            head = body.lstrip()[:1]
            return head == "{" and any(f'"{key}"' in body for key in required)
        return isinstance(parsed, dict) and any(key in parsed for key in required)

    return check


def _is_lockfile(body: str, content_type: str | None) -> bool:
    """A `yarn.lock` or similar text lockfile."""
    if _looks_like_html(body):
        return False
    head = body[:512].lower()
    return "# yarn lockfile" in head or "__metadata" in head or "lockfileversion" in head


def _is_sql_dump(body: str, content_type: str | None) -> bool:
    return not _looks_like_html(body) and bool(_SQL_DUMP.search(body))


def _is_archive(body: str, content_type: str | None) -> bool:
    """An archive, identified by magic bytes rather than by extension.

    The extension is what we requested; the magic is what we received. A server
    that returns an HTML page for `/backup.zip` has no archive, and only the
    bytes can say so.
    """
    return body.startswith(_ARCHIVE_MAGIC)


def _is_php_source(body: str, content_type: str | None) -> bool:
    """PHP that was served as text instead of executed.

    This is the `wp-config.php.bak` case: the `.bak` extension means the server
    does not hand it to the PHP interpreter, so it serves the source — including
    the database credentials in it.
    """
    return not _looks_like_html(body) and bool(_PHP_SOURCE.search(body))


def _is_plain_config(body: str, content_type: str | None) -> bool:
    """A configuration file in any of the common text formats.

    Accepts INI sections, YAML mappings at the top level, and `KEY=value`. Still
    rejects HTML first.
    """
    if _looks_like_html(body):
        return False
    stripped = body.strip()
    if not stripped:
        return False
    return bool(
        re.search(r"^\s*\[[\w.\-]+\]\s*$", stripped, re.MULTILINE)
        or _ENV_ASSIGNMENT.search(stripped)
        or re.search(r"^[a-zA-Z][\w.\-]*\s*:\s*\S", stripped, re.MULTILINE)
    )


# ══════════════════════════════════════════════════════════════════════
# The probe list
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class KnownFile:
    """One path worth a request.

    `rationale` is not decoration. Every entry costs a request to a third
    party's server, and a reviewer deciding whether to keep, drop or add a path
    needs to see the argument that justified it.
    """

    path: str
    confirm: Callable[[str, str | None], bool]
    rationale: str


#: `.git` exposure — FIL-005.
#:
#: Two paths, not the whole tree. `HEAD` and `config` between them prove the
#: directory is served and reveal the remote URL; walking objects would be
#: repository reconstruction, which is exploitation rather than detection.
GIT_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/.git/HEAD",
        _is_git_head,
        "Present in every git repository and tiny. Proves the directory is served.",
    ),
    KnownFile(
        "/.git/config",
        _is_git_config,
        "Names the remote URL, which is what turns exposure into a private-source risk.",
    ),
)

#: Environment files — FIL-006.
#:
#: `.env` plus the two variants deployment tooling leaves behind. Not `.env.j2`,
#: `.env.sample` or `.env.example`: those are meant to be public and contain
#: placeholders, so probing them spends a request to find nothing.
ENV_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/.env",
        _is_dotenv,
        "The single highest-impact finding available passively: database and API credentials.",
    ),
    KnownFile(
        "/.env.local",
        _is_dotenv,
        "Left behind when a local deployment is promoted; same contents, same impact.",
    ),
)

#: Composer manifests — FIL-007.
COMPOSER_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/composer.json",
        _is_json_with("require", "require-dev", "name", "autoload"),
        "Lists PHP dependencies. Discloses the stack; the lock file discloses versions.",
    ),
    KnownFile(
        "/composer.lock",
        _is_json_with("packages", "content-hash", "_readme"),
        "Exact dependency VERSIONS, which is what makes a known-CVE lookup possible.",
    ),
)

#: JavaScript package manifests — FIL-008.
PACKAGE_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/package.json",
        _is_json_with("dependencies", "devDependencies", "name", "scripts"),
        "Dependency names, and often internal scripts and private registry URLs.",
    ),
    KnownFile(
        "/package-lock.json",
        _is_json_with("lockfileVersion", "packages", "dependencies"),
        "Exact versions of every transitive dependency.",
    ),
    KnownFile(
        "/yarn.lock",
        _is_lockfile,
        "The yarn equivalent; present instead of package-lock on many projects.",
    ),
)

#: Backup and dump files — FIL-003.
#:
#: Only names a deterministic tool or convention produces. `/backup.zip` and
#: `/database.sql` are conventions common enough to be worth one request each;
#: `/backup-2024-03-11.zip` is a guess, and guessing is brute force.
BACKUP_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/backup.zip",
        _is_archive,
        "The most common manual-backup filename. Confirmed by archive magic bytes.",
    ),
    KnownFile(
        "/backup.sql",
        _is_sql_dump,
        "A database dump readable over HTTP is a complete data breach.",
    ),
    KnownFile(
        "/wp-config.php.bak",
        _is_php_source,
        "A `.bak` suffix stops PHP executing it, so the server serves the DB credentials.",
    ),
)

#: Application configuration — INF-005.
CONFIG_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/config.php.bak",
        _is_php_source,
        "Non-WordPress equivalent of the wp-config backup case.",
    ),
    KnownFile(
        "/web.config",
        _is_plain_config,
        "IIS configuration, including connection strings. Should never be served.",
    ),
)

# ── WordPress ─────────────────────────────────────────────────────────
#
# SEVEN PATHS, SPENT FROM THE TEN THIS MODULE RESERVED. The header of this file
# set that reserve aside so "the next pack argues for its paths instead of
# appending to a list". This is that argument.
#
# THEY ARE PROBED ONLY WHEN THE HOMEPAGE SAYS WORDPRESS, which is why they are
# NOT in `ALL_KNOWN_FILES`. `modules/evidence.py` fingerprints the homepage first
# and extends the probe set only on a match. Requesting `/wp-json/wp/v2/users`
# against a Django site spends someone else's bandwidth to learn nothing, and
# doing it on every scan would burn the whole reserve on the majority of targets
# that are not WordPress.
#
# PATHS DELIBERATELY EXCLUDED, recorded so the decision is visible:
#   `/wp-admin/`      — a login page is not a finding, and fetching it adds a
#                       failed-login-adjacent request to someone's logs.
#   `/wp-login.php`   — same, and its absence proves nothing since it is commonly
#                       renamed by hardening plugins.
#   `/wp-content/plugins/<name>/` — enumerating plugin directories is guessing
#                       names, which is brute force and excluded by ADR-006.
#   `/wp-config.php`  — always returns empty (PHP executes it). A request that
#                       cannot produce evidence is a request not worth making.


def _is_wp_readme(body: str, content_type: str | None) -> bool:
    """WordPress ships a `readme.html` whose title names the product.

    Checked by CONTENT, not by status code. A soft-404 that returns the homepage
    is HTML with a 200, and every WordPress theme's homepage would otherwise
    confirm this path.
    """
    lowered = body.lower()
    return "wordpress" in lowered and ("<title>" in lowered or "semantic personal publishing" in lowered)


def _is_wp_license(body: str, content_type: str | None) -> bool:
    """The GPL text WordPress ships as `license.txt`."""
    lowered = body.lower()
    return "gnu general public license" in lowered and "wordpress" in lowered


def _is_xmlrpc(body: str, content_type: str | None) -> bool:
    """`xmlrpc.php` answers a GET with a fixed one-line refusal.

    That exact string is the confirmation: it proves the endpoint is present AND
    executing, which a 200 alone does not — a soft-404 page also returns 200.
    """
    return "XML-RPC server accepts POST requests only" in body


def _is_rest_user_list(body: str, content_type: str | None) -> bool:
    """A JSON array whose objects carry `slug` — the username.

    Confirmed on the FIELD, not on the status. The endpoint returns `[]` for a
    site with no public authors, which is not a finding; an array containing
    `"slug"` is the disclosure.
    """
    stripped = body.lstrip()
    return stripped.startswith("[") and '"slug"' in body and '"id"' in body


def _is_debug_log(body: str, content_type: str | None) -> bool:
    """A PHP error log. Confirmed by the stamp format PHP writes.

    Deliberately narrow: an empty or rotated log is not evidence, and matching on
    the path alone would report every soft-404.
    """
    return "PHP " in body and ("Notice:" in body or "Warning:" in body or "Fatal error:" in body or ("[" in body and "UTC]" in body))


def _is_install_page(body: str, content_type: str | None) -> bool:
    """`install.php` or `setup-config.php` still reachable.

    The phrase differs by state — a finished install says so, an unfinished one
    offers the form — so both are matched. Either is a finding: the first leaks
    the version, the second is a site anyone can claim.
    """
    lowered = body.lower()
    return "wordpress" in lowered and (
        "already installed" in lowered
        or "installation" in lowered
        or "setup configuration file" in lowered
        or "database connection" in lowered
    )


#: WordPress-specific paths — WP-003, WP-004, WP-006 to WP-010.
WORDPRESS_FILES: tuple[KnownFile, ...] = (
    KnownFile(
        "/wp-content/debug.log",
        _is_debug_log,
        "WP_DEBUG_LOG writes here. Logs routinely contain paths, queries and credentials.",
    ),
    KnownFile(
        "/wp-config.php.save",
        _is_php_source,
        "The editor-suffix sibling of `.bak`, which is already probed. Same DB credentials.",
    ),
    KnownFile(
        "/wp-admin/install.php",
        _is_install_page,
        "An unfinished install is a site anyone can claim; a finished one leaks the version.",
    ),
    KnownFile(
        "/xmlrpc.php",
        _is_xmlrpc,
        "Amplifies credential attacks via system.multicall and enables pingback abuse.",
    ),
    KnownFile(
        "/wp-json/wp/v2/users",
        _is_rest_user_list,
        "Returns real usernames, which turns password guessing from two unknowns into one.",
    ),
    KnownFile(
        "/readme.html",
        _is_wp_readme,
        "Names the WordPress version to anyone, with no authentication.",
    ),
    KnownFile(
        "/license.txt",
        _is_wp_license,
        "Confirms WordPress and, by its presence, that core files were never cleaned up.",
    ),
)


#: Everything the file collector probes, in the order it probes them.
#:
#: ORDERED BY IMPACT, and that ordering is what makes budget exhaustion safe:
#: if the budget runs out, the checks that were dropped are the least severe.
#: `.env` and `.git` are first because they are the findings a customer most
#: needs; a `package.json` disclosure dropped for lack of budget costs little.
ALL_KNOWN_FILES: tuple[KnownFile, ...] = (
    *ENV_FILES,
    *GIT_FILES,
    *BACKUP_FILES,
    *CONFIG_FILES,
    *COMPOSER_FILES,
    *PACKAGE_FILES,
)


def paths_of(files: tuple[KnownFile, ...]) -> tuple[str, ...]:
    """The paths in a group, for a rule to look up in the artifact set."""
    return tuple(entry.path for entry in files)


__all__ = [
    "ALL_KNOWN_FILES",
    "BACKUP_FILES",
    "COMPOSER_FILES",
    "CONFIG_FILES",
    "ENV_FILES",
    "GIT_FILES",
    "PACKAGE_FILES",
    "WORDPRESS_FILES",
    "KnownFile",
    "paths_of",
]
