"""Information disclosure and file exposure rule pack — Step 17.

WHAT IS HERE
    Fifteen rules across TWO categories, because SCANNER_CATALOG.md §7 puts them
    in two sections with two rule-id prefixes:

      INFORMATION_DISCLOSURE   INF-001, 002, 003, 005, 006, 007, 008, 009, 010, 011
      FILES_AND_DIRECTORIES    FIL-003, 005, 006, 007, 008

    One package, two categories. The alternative — two packages — would split
    `patterns.py`, `base.py` and `known.py` across both or duplicate them, and the
    rules genuinely share their evidence shapes. Category is declared per rule, so
    §12's execution order and report grouping are unaffected by the packaging.

MAPPING FROM THE STEP 17 BRIEF
    The brief numbered fifteen checks `DISC-001` to `DISC-015`. Three of them
    already existed in the documented catalog under different ids in a different
    category, and the rest map onto `INF-*`. Documented ids keep documented
    meanings; new checks are numbered above the documented range.

      DISC-001 Server header          -> INF-001  (documented, Low)
      DISC-002 X-Powered-By           -> INF-003  (documented, Low)
      DISC-003 X-AspNet-Version       -> INF-006  (new)
      DISC-004 X-AspNetMvc-Version    -> INF-007  (new)
      DISC-005 PHP version            -> INF-002  (documented, Medium)
      DISC-006 Verbose error page     -> INF-008  (new)
      DISC-007 Stack trace            -> INF-009  (new)
      DISC-008 Git repository         -> FIL-005  (documented, Critical)
      DISC-009 Environment file       -> FIL-006  (documented, Critical)
      DISC-010 Composer files         -> FIL-007  (new)
      DISC-011 Package manifests      -> FIL-008  (new)
      DISC-012 Backup files           -> FIL-003  (documented, High)
      DISC-013 Configuration files    -> INF-005  (documented, High)
      DISC-014 Sensitive headers      -> INF-010  (new)
      DISC-015 Technology versions    -> INF-011  (new)

    Recorded in ROADMAP.md. The user confirmed both decisions.

TWO KINDS OF RULE, ONE DIVIDING LINE
    Ten rules read the response the scan already fetched. Five read artifacts a
    COLLECTOR fetched, because `.env` cannot be judged from the homepage.

    No rule fetches anything. `BaseRule` has no client and `RuleContext` carries
    none, so ADR-006's passive-only constraint holds structurally rather than by
    review — and `tests/test_rules_disclosure.py` asserts it against the source.

WHY ONE LEAK PRODUCES ONE FINDING
    The overlaps in this pack are the easiest place to accidentally report the same
    thing twice, so each boundary is deliberate:

      * INF-010 does not read `Server`, `X-Powered-By`, `X-AspNet*` or
        `X-Generator` — each has its own rule.
      * INF-011 reads only the platform headers and the generator tag that no
        other rule owns.
      * INF-008 defers to INF-009 when a full stack trace is present.
      * INF-002 reports the PHP version; INF-003 reports the header carrying it.
        Different remediations, so different findings.

    A customer who fixes one thing should see one finding resolve.

PERFORMANCE — SCANNER_CATALOG.md §14
    The ten header and body rules cost nothing beyond string inspection.

    The five file rules cost NO REQUESTS OF THEIR OWN. The collector probes
    fourteen paths once, under a shared budget of twenty-five, paced at 150 ms and
    capped at eight kilobytes per read. All five rules then read the same artifact
    set — which is what §14's "avoid duplicate network calls" and "reuse shared
    scan context" mean in practice.
"""

from app.scanners.rules.disclosure.fil_003_backup_files import PublicBackupFiles
from app.scanners.rules.disclosure.fil_005_git_exposure import (
    GitRepositoryExposure,
)
from app.scanners.rules.disclosure.fil_006_env_file import (
    EnvironmentFileExposure,
)
from app.scanners.rules.disclosure.fil_007_composer_files import (
    ComposerFilesAccessible,
)
from app.scanners.rules.disclosure.fil_008_package_files import (
    PackageManifestAccessible,
)
from app.scanners.rules.disclosure.inf_001_server_banner import (
    ServerBannerDisclosure,
)
from app.scanners.rules.disclosure.inf_002_php_version import (
    PHPVersionDisclosure,
)
from app.scanners.rules.disclosure.inf_003_x_powered_by import XPoweredByHeader
from app.scanners.rules.disclosure.inf_005_config_files import (
    SensitiveFileExposure,
)
from app.scanners.rules.disclosure.inf_006_aspnet_version import (
    AspNetVersionExposed,
)
from app.scanners.rules.disclosure.inf_007_aspnetmvc_version import (
    AspNetMvcVersionExposed,
)
from app.scanners.rules.disclosure.inf_008_verbose_error import VerboseErrorPage
from app.scanners.rules.disclosure.inf_009_stack_trace import StackTraceExposed
from app.scanners.rules.disclosure.inf_010_infrastructure_headers import (
    InfrastructureHeadersExposed,
)
from app.scanners.rules.disclosure.inf_011_technology_version import (
    TechnologyVersionLeakage,
)

__all__ = [
    "AspNetMvcVersionExposed",
    "AspNetVersionExposed",
    "ComposerFilesAccessible",
    "EnvironmentFileExposure",
    "GitRepositoryExposure",
    "InfrastructureHeadersExposed",
    "PHPVersionDisclosure",
    "PackageManifestAccessible",
    "PublicBackupFiles",
    "SensitiveFileExposure",
    "ServerBannerDisclosure",
    "StackTraceExposed",
    "TechnologyVersionLeakage",
    "VerboseErrorPage",
    "XPoweredByHeader",
]
