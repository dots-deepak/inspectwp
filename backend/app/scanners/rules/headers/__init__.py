"""HTTP Security Headers rule pack — HDR-001 to HDR-016.

PURPOSE
    Judge the security-relevant headers on a site's response.

WHAT IS HERE
    Sixteen rules, `constants.py` for every literal they compare against,
    `parsers.py` for turning header strings into structures, and `base.py` for the
    evidence shape they share. `README.md` documents each rule.

    HDR-001 to HDR-008 are SCANNER_CATALOG.md §7's documented rules, with the
    documented meanings and severities. HDR-009 to HDR-016 are new, numbered above
    the documented range so no existing id changes meaning — a stored
    `finding_instances.rule_id` from a previous release still means what it meant.
    Recorded in ROADMAP.md as a catalog amendment.

WHY IMPORTING THIS MODULE REGISTERS THE RULES
    Each rule module applies `@register_rule` at class definition, so the import
    below is the registration. RULE_ENGINE.md §8 makes discovery the registry's
    job; doing it by import rather than by walking the filesystem means a rule
    that fails to load fails LOUDLY at startup, instead of producing a scanner
    that quietly runs fifteen checks and reports success.

    The imports are unused by name, which is why each carries `# noqa: F401`. The
    side effect IS the purpose.

MISSING VERSUS WEAK
    The pack deliberately splits each header into two rules where a value can be
    present and inadequate — HDR-001/HDR-009 for HSTS, HDR-003/HDR-010 for
    X-Frame-Options, HDR-005/HDR-011 for Referrer-Policy, HDR-006/HDR-012 for
    Permissions-Policy.

    The alternative is one rule per header with a variable severity, and it is
    worse for a reason that only shows up later: a finding is immutable and its
    lifecycle is tracked per rule (ADR-010). A site that fixes a missing header by
    adding a weak value has RESOLVED one problem and INTRODUCED another, and with
    one rule that reads as a finding that never went away. Two rules record what
    actually happened.

ORDER
    `priority` puts each "missing" rule immediately before its "weak" counterpart,
    so a report reads in the order a customer would fix things. §12's category
    ordering places the whole pack after DNS and SSL.

PERFORMANCE — SCANNER_CATALOG.md §14
    No rule here issues a request. Every one reads the already-fetched response
    from `RuleContext`, so the pack's cost is sixteen string inspections — well
    inside the per-rule budget, and it adds nothing to the scan's HTTP load.
"""

from app.scanners.rules.headers.hdr_001_missing_hsts import MissingHSTS
from app.scanners.rules.headers.hdr_002_missing_csp import MissingCSP
from app.scanners.rules.headers.hdr_003_missing_x_frame_options import (
    MissingXFrameOptions,
)
from app.scanners.rules.headers.hdr_004_missing_x_content_type_options import (
    MissingXContentTypeOptions,
)
from app.scanners.rules.headers.hdr_005_missing_referrer_policy import (
    MissingReferrerPolicy,
)
from app.scanners.rules.headers.hdr_006_missing_permissions_policy import (
    MissingPermissionsPolicy,
)
from app.scanners.rules.headers.hdr_007_weak_csp import WeakCSP
from app.scanners.rules.headers.hdr_008_insecure_cors import InsecureCORS
from app.scanners.rules.headers.hdr_009_weak_hsts import WeakHSTS
from app.scanners.rules.headers.hdr_010_weak_x_frame_options import (
    WeakXFrameOptions,
)
from app.scanners.rules.headers.hdr_011_weak_referrer_policy import (
    WeakReferrerPolicy,
)
from app.scanners.rules.headers.hdr_012_weak_permissions_policy import (
    WeakPermissionsPolicy,
)
from app.scanners.rules.headers.hdr_013_missing_coop import MissingCOOP
from app.scanners.rules.headers.hdr_014_missing_coep import MissingCOEP
from app.scanners.rules.headers.hdr_015_missing_corp import MissingCORP
from app.scanners.rules.headers.hdr_016_deprecated_headers import (
    DeprecatedSecurityHeaders,
)

__all__ = [
    "DeprecatedSecurityHeaders",
    "InsecureCORS",
    "MissingCOEP",
    "MissingCOOP",
    "MissingCORP",
    "MissingCSP",
    "MissingHSTS",
    "MissingPermissionsPolicy",
    "MissingReferrerPolicy",
    "MissingXContentTypeOptions",
    "MissingXFrameOptions",
    "WeakCSP",
    "WeakHSTS",
    "WeakPermissionsPolicy",
    "WeakReferrerPolicy",
    "WeakXFrameOptions",
]
