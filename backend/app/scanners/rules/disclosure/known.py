"""The probe paths each rule judges.

PURPOSE
    Give every file rule the exact tuple of paths it owns, derived from the
    collector's list rather than retyped.

WHY IT EXISTS
    A rule needs to look its paths up in `context.artifacts`, so it needs the same
    strings the collector requested. Retyping them in each rule is the obvious
    approach and it fails silently: a rule that looks up `/.env.backup` when the
    collector probes `/.env.local` finds nothing, reports a pass, and nothing in
    the codebase objects.

    That is a check which appears to work and does not — the worst failure mode a
    security scanner has. Deriving the tuples from `known_files.py` means a path
    renamed in one place cannot be missed in the other, and
    `test_rules_disclosure.py` asserts every rule's paths are ones the collector
    actually probes.

WHY THE RULES DO NOT IMPORT `known_files` DIRECTLY
    They could, and this module would disappear. It exists so a rule imports a
    NAMED GROUP — `GIT_PATHS` — rather than reaching into the collector's data
    structures and calling `paths_of` on the right constant. The grouping is a
    rule-side concern: FIL-003 owns the backup paths, and that ownership is
    expressed here rather than being rediscovered at each call site.
"""

from __future__ import annotations

from app.scanners.collectors.known_files import (
    BACKUP_FILES,
    COMPOSER_FILES,
    CONFIG_FILES,
    ENV_FILES,
    GIT_FILES,
    PACKAGE_FILES,
    paths_of,
)

#: FIL-005 — Git Repository Exposure.
GIT_PATHS = paths_of(GIT_FILES)

#: FIL-006 — Environment File Exposure.
ENV_PATHS = paths_of(ENV_FILES)

#: FIL-003 — Public Backup Files.
BACKUP_PATHS = paths_of(BACKUP_FILES)

#: FIL-007 — Composer Files Accessible.
COMPOSER_PATHS = paths_of(COMPOSER_FILES)

#: FIL-008 — Package Manifest Accessible.
PACKAGE_PATHS = paths_of(PACKAGE_FILES)

#: INF-005 — Sensitive File Exposure.
CONFIG_PATHS = paths_of(CONFIG_FILES)


__all__ = [
    "BACKUP_PATHS",
    "COMPOSER_PATHS",
    "CONFIG_PATHS",
    "ENV_PATHS",
    "GIT_PATHS",
    "PACKAGE_PATHS",
]
