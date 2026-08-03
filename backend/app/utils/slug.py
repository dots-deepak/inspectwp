"""Slug generation — docs/04_API/projects.md §7.

PURPOSE
    Turn a human project name into a URL-safe identifier, following §7.1's
    pipeline exactly.

RESPONSIBILITIES
    String transformation and collision suffixing. It performs NO database
    access — the caller supplies the set of slugs already in use, which keeps
    this a pure function that can be tested without a database and reused for
    any future sluggable entity.

ARCHITECTURE DECISIONS
    * Derived server-side, never accepted from a client. §6.1: "Allowing a
      client to supply a slug would create a second uniqueness dimension to
      reconcile and would let a client construct slugs that collide with
      future reserved paths."
    * IMMUTABLE after creation (§7.3). Renaming changes `project_name` and not
      `slug`, because slugs appear in URLs that people bookmark and share.

SECURITY CONSIDERATIONS
    * Output is restricted to `[a-z0-9-]`. Nothing a user types can produce a
      path separator, a percent-encoding, a dot segment, or a NUL — so a slug
      cannot be used for path traversal or to forge a route.
    * Reserved words receive a numeric suffix (§7.2), so a project can never
      occupy a path segment a future route needs.
    * Length is bounded before the database sees it, so a very long name
      cannot produce an over-length insert.
"""

from __future__ import annotations

import re
import unicodedata

#: §7.1 truncates to 100 characters. The column is 200, so this is the
#: narrower of the two and the one that binds.
MAX_SLUG_LENGTH = 100

#: §7.2. "Reservation protects future path segments. If /projects/settings
#: ever becomes a route, a project whose slug is `settings` would make it
#: ambiguous."
#:
#: The list is verbatim from §7.2 — deliberately NOT extended with guesses,
#: since an unnecessary reservation silently renames a user's project.
RESERVED_SLUGS: frozenset[str] = frozenset(
    {
        "new",
        "edit",
        "delete",
        "archive",
        "restore",
        "summary",
        "statistics",
        "websites",
        "scans",
        "findings",
        "reports",
        "settings",
        "admin",
        "api",
    }
)

#: Everything outside this class becomes a hyphen.
_NON_SLUG_RUN = re.compile(r"[^a-z0-9]+")


def slugify(value: str, *, max_length: int = MAX_SLUG_LENGTH) -> str:
    """Apply §7.1's transformation pipeline.

        "Client A — Marketing & E-Commerce"  ->  "client-a-marketing-e-commerce"

    NFKD RATHER THAN NFKC, and the distinction matters here. NFKD DECOMPOSES
    `é` into `e` plus a combining accent, which the subsequent ASCII filter
    then drops — yielding `e`. NFKC would compose it back into a single
    non-ASCII character, which the filter would replace with a hyphen instead,
    turning `café` into `caf-` rather than `cafe`.

    §7.1 specifies "Unicode NFKD normalize, strip diacritics" for exactly that
    reason. (Note this is the opposite choice from password normalisation,
    which uses NFKC — there the goal is to preserve the character, here it is
    to reduce it to ASCII.)

    TRUNCATION HAPPENS AT A HYPHEN BOUNDARY where one is available, so a
    truncated slug ends on a whole word rather than mid-word. `client-a-market`
    reads better than `client-a-marketi` and is likelier to stay unique.
    """
    # Decompose, then drop everything non-ASCII — this is the diacritic strip.
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")

    lowered = ascii_only.lower()
    hyphenated = _NON_SLUG_RUN.sub("-", lowered).strip("-")

    if len(hyphenated) > max_length:
        hyphenated = hyphenated[:max_length]
        # Cut back to the last hyphen so the slug ends on a whole word, unless
        # that would discard most of it.
        last_hyphen = hyphenated.rfind("-")
        if last_hyphen > max_length // 2:
            hyphenated = hyphenated[:last_hyphen]
        hyphenated = hyphenated.strip("-")

    return hyphenated


def is_reserved(slug: str) -> bool:
    """Whether a slug collides with a reserved path segment — §7.2."""
    return slug in RESERVED_SLUGS


def unique_slug(
    value: str,
    taken: set[str] | frozenset[str],
    *,
    max_length: int = MAX_SLUG_LENGTH,
    fallback: str = "project",
) -> str:
    """Generate a slug unique within `taken`, suffixing on collision — §7.1.

        unique_slug("Client A", {"client-a"})   ->  "client-a-2"
        unique_slug("Settings", set())          ->  "settings-2"   (reserved)

    `taken` IS PASSED IN RATHER THAN QUERIED. That keeps this pure and
    testable, and lets the caller decide the scope of uniqueness — which for
    projects is per-owner (§6.3), not global.

    THE SUFFIX SEQUENCE STARTS AT 2, matching §7.1's "-2, -3, …". A first
    collision producing `client-a-2` reads as "the second Client A", which is
    what it is; starting at 1 would make the original implicitly zero.

    THE UNIQUENESS CHECK HERE IS ADVISORY, NOT AUTHORITATIVE. Two concurrent
    creates can both see the same `taken` set and derive the same slug; the
    partial unique index on `(owner_id, slug)` is what actually arbitrates, and
    the loser retries. This function's job is to make that collision rare, not
    to prevent it — no application-side check can.

    An empty result — a name consisting entirely of characters that do not
    survive the pipeline, such as `"日本語"` or `"!!!"` — falls back to a
    generic base, because a project must have a slug and an empty string is
    not one.
    """
    base = slugify(value, max_length=max_length) or fallback

    # A reserved word is treated exactly like a collision: it goes straight to
    # the suffix loop rather than being rejected. §7.2 says reserved slugs
    # "receive a numeric suffix", so a project named "Settings" is created
    # successfully as `settings-2` rather than failing validation for a rule
    # the user has no way to know about.
    if base not in taken and not is_reserved(base):
        return base

    # Reserve room for the suffix so the result never exceeds max_length.
    suffix = 2
    while True:
        tail = f"-{suffix}"
        trimmed = base[: max_length - len(tail)].rstrip("-")
        candidate = f"{trimmed}{tail}"
        if candidate not in taken and not is_reserved(candidate):
            return candidate
        suffix += 1


__all__ = ["MAX_SLUG_LENGTH", "RESERVED_SLUGS", "is_reserved", "slugify", "unique_slug"]
