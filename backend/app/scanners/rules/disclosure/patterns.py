"""Version and error-page patterns, shared by the disclosure pack.

PURPOSE
    Recognise a version string in a header, and recognise a framework error page
    in a body.

RESPONSIBILITIES
    Pattern matching. Nothing here decides severity.

ARCHITECTURE DECISIONS
    A VERSION IS ONLY REPORTED WHEN IT IS A VERSION.
    `Server: nginx` discloses a product. `Server: nginx/1.18.0` discloses a
    product AND a patch level, and only the second lets an attacker check the
    target against a CVE list without touching it. The two are different findings
    at different severities, so the distinction has to be made in one place
    rather than in seven rules.

    That is why `extract_version` requires digits and a separator. `Server:
    Microsoft-IIS` must not be reported as a version leak, and `Apache/2` must —
    it is a major version, which narrows the field considerably.

    ERROR-PAGE DETECTION IS SIGNATURE-BASED, NEVER HEURISTIC.
    A rule that reported "verbose error" because a page contained the word
    "error" would fire on every 404 page with the word in its title. Each pattern
    below matches text that ONLY a framework's debug output produces: a PHP
    fatal-error prefix, a Python traceback header, a Java exception class with a
    package path.

    THE PATTERNS ARE ANCHORED TO WHAT THEY DISCLOSE, NOT TO WHAT LOOKS SCARY.
    `Warning: mysqli_connect()` matters because the message that follows it
    contains a database host and username. That is the reason it is in this list,
    and a reviewer adding a pattern should be able to state the equivalent.

SECURITY CONSIDERATIONS
    `snippet_around` returns text from a third party's response into a finding, a
    report, and the AI layer's context. A stack trace can contain a connection
    string, so the excerpt is passed through the collector's `redact` before it
    leaves a rule. That is the rule's job, not this module's, and every rule that
    excerpts a body does it — `test_rules_disclosure.py` asserts so.
"""

from __future__ import annotations

import re

# ══════════════════════════════════════════════════════════════════════
# Version extraction
# ══════════════════════════════════════════════════════════════════════

#: A product token followed by a version: `nginx/1.18.0`, `PHP/8.2.10`,
#: `Apache/2.4.41 (Ubuntu)`.
#:
#: Requires a separator and at least one digit group. See ARCHITECTURE DECISIONS
#: for why `nginx` alone must not match.
_PRODUCT_VERSION = re.compile(
    r"""(?ix)
    \b
    ( [A-Za-z][A-Za-z0-9_\-\.\+]{1,40} )   # product
    [ /\-]v?                                # separator, optional `v`
    ( \d+ (?: \.\d+ ){0,4} )                # version
    """
)

#: A bare version with no product, as `X-AspNet-Version: 4.0.30319` sends it.
_BARE_VERSION = re.compile(r"^\s*v?(\d+(?:\.\d+){1,4})\s*$")


def extract_version(value: str | None) -> tuple[str | None, str | None]:
    """`("nginx", "1.18.0")` from `nginx/1.18.0`.

    Returns `(product, version)`; either may be None.

    A BARE VERSION YIELDS `(None, version)`, which is the `X-AspNet-Version`
    case — the header name is the product, so the value carries only the number.
    A rule supplies the product itself there.
    """
    if not value:
        return None, None

    bare = _BARE_VERSION.match(value)
    if bare:
        return None, bare.group(1)

    match = _PRODUCT_VERSION.search(value)
    if match:
        return match.group(1), match.group(2)

    # A product with no version — `Server: nginx`, `Server: cloudflare`.
    token = value.strip().split()[0] if value.strip() else ""
    return (token or None), None


def has_version(value: str | None) -> bool:
    """Whether the value discloses a version number, not merely a product."""
    return extract_version(value)[1] is not None


# ══════════════════════════════════════════════════════════════════════
# Error page and stack trace signatures
# ══════════════════════════════════════════════════════════════════════


#: Framework debug output. Each entry is `(label, pattern, what it discloses)`.
#:
#: The third element is not decoration — it is what the finding's evidence says
#: the customer is leaking, and a pattern nobody can write it for does not belong
#: in the list.
#: An optional closing HTML tag between a PHP error label and its colon.
#:
#: PHP's `html_errors` directive is ON BY DEFAULT, so the most common real form of
#: a warning is `<br /><b>Warning</b>:  mysqli_connect(): ...` — with `</b>`
#: sitting between the word and the colon.
#:
#: A pattern of `Warning\s*:` misses exactly that, which means it misses the
#: default configuration and matches only the rarer plaintext form. This fragment
#: is why the patterns below are not simply `\bWarning\s*:`.
_TAG = r"(?:</[a-z]+>|\s)*"

ERROR_SIGNATURES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "php_fatal",
        re.compile(rf"(?i)\b(?:PHP\s+)?Fatal error{_TAG}:", re.MULTILINE),
        "the file path and line number where execution stopped",
    ),
    (
        "php_warning",
        re.compile(rf"(?i)\bWarning{_TAG}:\s*\w+\(\)", re.MULTILINE),
        "an absolute server file path, and for database calls the host and user",
    ),
    (
        "php_notice",
        re.compile(rf"(?i)\b(?:Notice|Deprecated){_TAG}:\s*\w+", re.MULTILINE),
        "absolute file paths and the PHP version's deprecation surface",
    ),
    (
        "wp_db_error",
        re.compile(r"(?i)WordPress database error", re.MULTILINE),
        "the failing SQL statement, including table prefixes and column names",
    ),
    (
        "python_traceback",
        re.compile(r"Traceback \(most recent call last\)"),
        "the full call stack with absolute file paths and installed package paths",
    ),
    (
        "django_debug",
        re.compile(r"(?i)(?:DisallowedHost|You're seeing this error because|django\.core)"),
        "settings, installed apps, and often environment variables",
    ),
    (
        "dotnet_trace",
        re.compile(r"(?i)(?:System\.\w+Exception|\[HttpException|Server Error in '/' Application)"),
        "the exception type, the stack, and the framework version",
    ),
    (
        "java_trace",
        re.compile(r"(?:^|\s)at [a-z]+(?:\.[a-z0-9_]+){2,}\.[A-Z]\w+\.\w+\(", re.MULTILINE),
        "the class hierarchy and the libraries in use",
    ),
    (
        "rails_trace",
        re.compile(r"(?i)(?:ActionController::|ActiveRecord::|/app/controllers/)"),
        "the controller, the model, and the application's source layout",
    ),
    (
        "node_trace",
        re.compile(r"(?i)at\s+(?:Object\.)?\w+\s+\([^)]*node_modules[^)]*\)"),
        "the module tree and absolute paths on the server",
    ),
    (
        "sql_error",
        re.compile(
            r"(?i)\b(?:SQLSTATE\[|You have an error in your SQL syntax|"
            r"ORA-\d{5}|PG::\w+Error|psycopg2\.)"
        ),
        "the database engine, and usually the query that failed",
    ),
)

#: Absolute filesystem paths in a response body.
#:
#: A path disclosure is the substance of most verbose-error findings: it reveals
#: the username, the deployment layout, and often the hosting panel in use.
FILESYSTEM_PATH = re.compile(
    r"(?:/(?:home|var|usr|srv|opt|www)/[\w./\-]{4,80}|[A-Z]:\\(?:inetpub|xampp|wamp)[\w\\.\-]{2,80})"
)


def matched_signatures(body: str) -> list[tuple[str, str]]:
    """Every error signature present, as `(label, what it discloses)`.

    Returns ALL matches rather than the first, because a debug page usually trips
    several and a finding listing three signatures is more convincing than one
    listing one.
    """
    if not body:
        return []
    return [
        (label, discloses) for label, pattern, discloses in ERROR_SIGNATURES if pattern.search(body)
    ]


def snippet_around(body: str, pattern: re.Pattern[str], width: int = 160) -> str:
    """A short excerpt centred on the first match.

    MUST BE REDACTED BY THE CALLER before it reaches evidence — a stack trace can
    contain a connection string. See SECURITY CONSIDERATIONS.
    """
    match = pattern.search(body)
    if match is None:
        return ""
    start = max(0, match.start() - width // 4)
    end = min(len(body), match.start() + width)
    return " ".join(body[start:end].split())


__all__ = [
    "ERROR_SIGNATURES",
    "FILESYSTEM_PATH",
    "extract_version",
    "has_version",
    "matched_signatures",
    "snippet_around",
]
