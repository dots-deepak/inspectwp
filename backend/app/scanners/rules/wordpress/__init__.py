"""WordPress security rules — WP-001 to WP-010.

`SCANNER_CATALOG.md`'s WordPress pack, and the one the product's name promises.

EVERY RULE IS GATED ON DETECTION AND SKIPS OTHERWISE. A pass means "checked and
fine"; a skip means "not applicable". Reporting nine green WordPress checks on a
Django site would let a customer read them as evidence their WordPress is healthy
when the scanner never found any WordPress at all.

SEVEN PROBED PATHS, SPENT FROM A RESERVE AND ONLY ON WORDPRESS SITES.
`known_files.py` set ten requests aside for the packs that followed; this pack
argues for seven of them in `WORDPRESS_FILES`, and `modules/evidence.py` adds them
to the probe set only after the homepage fingerprint matches.

WHAT THIS PACK DELIBERATELY DOES NOT DO, because ADR-006 and `PASSIVE_SCANNING.md`
exclude all of it:

  * no plugin or theme enumeration — that is guessing directory names;
  * no user enumeration by id — `/wp-json/wp/v2/users` is read once, never walked;
  * no XML-RPC call — the endpoint's presence is observed, its abuse is not tried;
  * no installer submission — on an unfinished site that would take it over;
  * no login attempt, ever.

IMPORTS EXIST FOR THE SIDE EFFECT. `@register_rule` runs at import, so a rule not
imported here is one the registry never sees — and `tests/test_rule_catalog_drift.py`
turns that omission into a failure rather than a silently shorter scan.
"""

from app.scanners.rules.wordpress import (
    wp_001_wordpress_detected,
    wp_002_version_exposed,
    wp_003_xmlrpc_enabled,
    wp_004_rest_user_enumeration,
    wp_005_directory_listing,
    wp_006_readme_accessible,
    wp_007_license_accessible,
    wp_008_debug_log_accessible,
    wp_009_wp_config_backup,
    wp_010_install_files_exposed,
    wp_011_plugin_inventory,
    wp_012_theme_inventory,
)

__all__ = [
    "wp_001_wordpress_detected",
    "wp_002_version_exposed",
    "wp_003_xmlrpc_enabled",
    "wp_004_rest_user_enumeration",
    "wp_005_directory_listing",
    "wp_006_readme_accessible",
    "wp_007_license_accessible",
    "wp_008_debug_log_accessible",
    "wp_009_wp_config_backup",
    "wp_010_install_files_exposed",
    "wp_011_plugin_inventory",
    "wp_012_theme_inventory",
]
