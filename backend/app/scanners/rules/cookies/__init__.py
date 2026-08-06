"""Cookie security rules — COK-001 to COK-004.

`SCANNER_CATALOG.md`'s cookie pack. Every rule reads cookies already parsed from a
response the scanner fetched for other reasons: nothing here issues a request, sets
a cookie, or replays one, so ADR-006's passive-only guarantee holds structurally
rather than by convention.

WHY THE PACK IS EXACTLY FOUR. Four rules cover the four things a `Set-Cookie` line
can get wrong — two missing flags, one missing attribute, and a scope wider than it
needs to be. Splitting further would produce rules that cannot fire independently;
merging them would produce one finding a user cannot resolve a piece at a time,
which the Findings Engine's per-location fingerprinting is designed to avoid.

IMPORTS EXIST FOR THE SIDE EFFECT. `@register_rule` runs at import, so a rule not
imported here is a rule the registry never sees — and the drift guard in
`tests/test_rule_catalog_drift.py` is what turns that omission into a failure
rather than a silently shorter scan.
"""

from app.scanners.rules.cookies import (
    cok_001_missing_secure,
    cok_002_missing_httponly,
    cok_003_missing_samesite,
    cok_004_weak_configuration,
)

__all__ = [
    "cok_001_missing_secure",
    "cok_002_missing_httponly",
    "cok_003_missing_samesite",
    "cok_004_weak_configuration",
]
