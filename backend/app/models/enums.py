"""Controlled vocabularies, stored as native PostgreSQL ENUM types.

DATABASE_SCHEMA.md §14 requires PostgreSQL ENUMs for controlled values
rather than free-text columns with an application-side check. The database
then rejects an invalid value regardless of what wrote it — a migration, an
administrative query, or a future service — which is §13's requirement that
"business rules should never rely solely on application logic".

Every member's VALUE is the lowercase string persisted to the database. The
NAME is the Python identifier. `pg_enum()` below forces SQLAlchemy to persist
values rather than names, which is not the default and is the single most
common way an enum column ends up storing `CRITICAL` instead of `critical`.

Adding a member later requires an Alembic migration (`ALTER TYPE ... ADD
VALUE`), which is additive and therefore rollback-safe per
docs/10_DEPLOYMENT/DATABASE.md §5.4. REMOVING a member is destructive and
requires the two-phase sequence in §7.1.
"""

from __future__ import annotations

from enum import StrEnum

import sqlalchemy as sa


def pg_enum(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    """Build a native PostgreSQL ENUM that persists member VALUES.

    Without `values_callable`, SQLAlchemy persists member NAMES — so
    `Severity.CRITICAL` would be stored as `CRITICAL` while every document,
    API contract, and fixture uses `critical`.

    `create_type=False` is deliberately NOT set: Alembic creates the type as
    part of the migration that first uses it.
    """
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=True,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


# ─────────────────────────────────────────────────────────────────────
# Severity and risk
# ─────────────────────────────────────────────────────────────────────


class Severity(StrEnum):
    """Risk weight of a finding — DATABASE_SCHEMA.md §14, finding_instances.md §6.

    Copied onto each finding as a SNAPSHOT. finding_instances.md §6 is
    explicit: "Future rule updates must not change historical severity." A
    finding therefore stores its own severity rather than reading the current
    value from `security_checks`.
    """

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class RiskLevel(StrEnum):
    """Overall assessment band — scan_sessions.md §8, reports.md §4.

    `PASSED` exists because a check that found nothing wrong is a RESULT, not
    an absence. docs/00_OVERVIEW/01_PRD.md §9 includes it as a risk level so a
    report can say "HSTS: passed" rather than silently omitting the check.
    """

    PASSED = "passed"
    EXCELLENT = "excellent"
    GOOD = "good"
    NEEDS_IMPROVEMENT = "needs_improvement"
    HIGH_RISK = "high_risk"
    CRITICAL_RISK = "critical_risk"


class Confidence(StrEnum):
    """How certain the scanner is that the issue exists — finding_instances.md §7.

    Distinct from severity. A Critical finding at LOW confidence is a
    heuristic detection of a serious issue; the two must be reported
    separately or the product overstates what it knows
    (docs/00_OVERVIEW/00_PROJECT_VISION.md §4).
    """

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ─────────────────────────────────────────────────────────────────────
# Scanning
# ─────────────────────────────────────────────────────────────────────


class ScanStatus(StrEnum):
    """Scan lifecycle — DATABASE_SCHEMA.md §14, scan_sessions.md §6.

    §6 lists `Timed Out` as a failure state alongside Failed and Cancelled,
    which DATABASE_SCHEMA.md §14's shorter list omits. Both are included:
    distinguishing a timeout from a generic failure is what makes the
    hostile-target case in docs/09_TESTING/LOAD_TESTING.md §10.4 diagnosable.
    """

    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class ScanType(StrEnum):
    """scan_sessions.md §5. Phase 1 supports two."""

    FULL_SCAN = "full_scan"
    VERIFICATION_SCAN = "verification_scan"


class TriggerSource(StrEnum):
    """What initiated the scan — scan_sessions.md §10.

    Phase 1 is manual only. The remaining members are declared now so adding
    a scheduler does not require an `ALTER TYPE` migration on a hot table.
    """

    MANUAL = "manual"
    SCHEDULER = "scheduler"
    API = "api"
    WEBHOOK = "webhook"


class FindingStatus(StrEnum):
    """Remediation lifecycle — DATABASE_SCHEMA.md §14, finding_instances.md §4.

    `FALSE_POSITIVE` comes from finding_instances.md §4 and §8's alternative
    path; DATABASE_SCHEMA.md §14's list omits it.

    This is the ONLY mutable part of a finding. finding_instances.md §5:
    "Findings are immutable after scan completion except for lifecycle status
    fields." Evidence and severity never change.
    """

    DETECTED = "detected"
    ACKNOWLEDGED = "acknowledged"
    IN_PROGRESS = "in_progress"
    VERIFICATION = "verification"
    RESOLVED = "resolved"
    CLOSED = "closed"
    FALSE_POSITIVE = "false_positive"


# ─────────────────────────────────────────────────────────────────────
# Ownership entities
# ─────────────────────────────────────────────────────────────────────


class UserStatus(StrEnum):
    """users.md §7 lifecycle: Registered -> Active -> Suspended -> Archived."""

    PENDING_VERIFICATION = "pending_verification"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


class ProjectStatus(StrEnum):
    """projects.md §4. Soft deletion is tracked separately by SoftDeleteMixin."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class WebsiteStatus(StrEnum):
    """websites.md §4 Status.

    `PENDING_VERIFICATION` is a distinct state from `ACTIVE` because
    websites.md §5 forbids scanning an unverified website in production —
    ownership must be proven before InspectWP directs traffic at a third
    party (docs/08_SECURITY/RATE_LIMITING.md §7).

    `UNREACHABLE` is added: a site that cannot be reached is neither pending
    nor healthy, and without it a failed scan would leave the website
    indistinguishable from a working one.
    """

    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    ACTIVE = "active"
    UNREACHABLE = "unreachable"
    ARCHIVED = "archived"


class VerificationStatus(StrEnum):
    """websites.md §4 Verification."""

    PENDING = "pending"
    VERIFIED = "verified"
    FAILED = "failed"
    EXPIRED = "expired"


class VerificationMethod(StrEnum):
    """websites.md §7. Phase 1 supports the first two."""

    HTML_META_TAG = "html_meta_tag"
    VERIFICATION_FILE = "verification_file"
    DNS_TXT_RECORD = "dns_txt_record"


# ─────────────────────────────────────────────────────────────────────
# Rules and documentation
# ─────────────────────────────────────────────────────────────────────


class RuleCategory(StrEnum):
    """security_checks.md §5. Each rule belongs to exactly one primary category.

    Values align with the rule-ID prefixes in
    docs/02_SCANNER/SCANNER_CATALOG.md §7 (HDR, SSL, COK, WP, INF, DNS, SRV,
    FIL), so a category maps to a rule family without a lookup table.
    """

    HTTP_SECURITY_HEADERS = "http_security_headers"
    SSL_TLS = "ssl_tls"
    COOKIES = "cookies"
    WORDPRESS = "wordpress"
    INFORMATION_DISCLOSURE = "information_disclosure"
    DNS = "dns"
    SERVER_CONFIGURATION = "server_configuration"
    FILES_AND_DIRECTORIES = "files_and_directories"
    SECURITY_BEST_PRACTICES = "security_best_practices"


class Exploitability(StrEnum):
    """How practically exploitable a rule's finding is —
    docs/06_AI/RISK_PRIORITIZATION.md §6.

    NOT PERSISTED IN PHASE 1, and it is the only member of this module that is
    not. §6.1 says exploitability is "stored on the Security Check, alongside
    the severity and confidence strategy", but `security_checks.md` §4 does not
    list it and no column exists. It lives as a `BaseRule` class attribute
    instead — the same place every other piece of rule metadata lives — and is
    read from the registry when the priority ranking is computed.

    That keeps the classification beside the detection logic it describes, which
    §6.1's own sentence asks for: it is "assigned when a rule is authored, not
    derived per finding". A column and a seed row can arrive later without
    changing any rule.

    §6.4 explains why this is not derived from CVSS: InspectWP stores a single
    base score rather than a parsed vector, so the attack-complexity component
    is unavailable — and CVSS complexity does not always match practical
    exploitability. "A trivial file exposure and a conditional missing header
    can carry similar base scores while differing entirely in whether someone
    will actually exploit them today."
    """

    #: §6.2 — "Exploitable by requesting a URL in a browser."
    TRIVIAL = "trivial"
    #: "Requires common freely available tooling."
    LOW_EFFORT = "low_effort"
    #: "Requires a specific circumstance — a user on a hostile network, a
    #: targeted victim." THE DEFAULT, because it asserts least.
    CONDITIONAL = "conditional"
    #: "Requires conditions unlikely to occur in practice."
    THEORETICAL = "theoretical"


class RuleStatus(StrEnum):
    """security_checks.md §7. Only PRODUCTION rules execute during normal scans.

    Rules are never physically deleted (relationships.md §15) — a deprecated
    rule must remain because historical findings reference it.
    """

    DRAFT = "draft"
    TESTING = "testing"
    PRODUCTION = "production"
    DEPRECATED = "deprecated"
    DISABLED = "disabled"


class KnowledgeBaseStatus(StrEnum):
    """knowledge_base.md §8. Only PUBLISHED entries reach reports and dashboards.

    Deprecated and archived entries remain queryable because historical
    findings pin the version they were detected against (§7).
    """

    DRAFT = "draft"
    REVIEW = "review"
    PUBLISHED = "published"
    DEPRECATED = "deprecated"
    ARCHIVED = "archived"


# ─────────────────────────────────────────────────────────────────────
# Reporting
# ─────────────────────────────────────────────────────────────────────


class ReportStatus(StrEnum):
    """reports.md §4 Status and §8 lifecycle."""

    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"
    ARCHIVED = "archived"


class ReportType(StrEnum):
    """reports.md §5. Phase 1 supports three."""

    TECHNICAL = "technical"
    EXECUTIVE = "executive"
    VERIFICATION = "verification"


class ReportFormat(StrEnum):
    """reports.md §6. Phase 1 supports three."""

    HTML = "html"
    PDF = "pdf"
    JSON = "json"


# ─────────────────────────────────────────────────────────────────────
# Profile preferences
# ─────────────────────────────────────────────────────────────────────


class Theme(StrEnum):
    """profiles.md §6. Default is SYSTEM per §11."""

    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


class UserRole(StrEnum):
    """docs/04_API/AUTHENTICATION.md §12, from 01_PRD.md §6.

    THREE AUTHENTICATED ROLES. Guest is not a member here — §12 defines Guest
    as simply an unauthenticated request, so representing it as a role would
    create a fourth state that can never be stored and would invite code to
    check `role == GUEST` instead of checking whether a user exists at all.

    ROLES ARE NOT PLAN LIMITS. §12.1 is explicit: "Plan limits are enforced as
    quotas rather than roles, so pricing can change without a code change."
    A free user and a premium user differ in quota, not in capability, with two
    exceptions the capability matrix names (executive reports, priority queue).
    """

    FREE_USER = "free_user"
    PREMIUM_USER = "premium_user"
    ADMINISTRATOR = "administrator"


class ClientType(StrEnum):
    """How a client stores its refresh token — §3.4, §7.3.

    The distinction is REAL, not cosmetic. A browser receives its refresh token
    as an HttpOnly cookie so script cannot read it; a service client has no
    cookie jar and receives the token in the response body, storing it in its
    own secret store.

    Returning a refresh token in the body to a browser would defeat §3.4
    entirely, so the client declares its type and the response shape follows.
    """

    BROWSER = "browser"
    SERVICE = "service"


class RevocationReason(StrEnum):
    """Why a refresh token stopped being valid — §4.3 `revocation_reason`.

    Recorded because the reasons demand different responses. `REUSE_DETECTED`
    is a security event that notifies the account owner (§8.2); `LOGOUT` is
    routine. Collapsing them into a boolean would make the security event
    invisible in exactly the audit trail built to surface it.
    """

    LOGOUT = "logout"
    LOGOUT_ALL = "logout_all"
    ROTATED = "rotated"
    REUSE_DETECTED = "reuse_detected"
    PASSWORD_RESET = "password_reset"
    SESSION_REVOKED = "session_revoked"
    # `../04_API/users.md` §7.3. DISTINCT FROM `PASSWORD_RESET`: a change was made
    # by someone holding the current password and a live session, a reset by
    # someone holding an email inbox. When an account is later found compromised,
    # which of the two happened is the first question the audit trail is asked.
    PASSWORD_CHANGED = "password_changed"
    ACCOUNT_SUSPENDED = "account_suspended"


__all__ = [
    "ClientType",
    "Confidence",
    "FindingStatus",
    "KnowledgeBaseStatus",
    "ProjectStatus",
    "ReportFormat",
    "ReportStatus",
    "ReportType",
    "RevocationReason",
    "RiskLevel",
    "RuleCategory",
    "RuleStatus",
    "ScanStatus",
    "ScanType",
    "Severity",
    "Theme",
    "TriggerSource",
    "UserRole",
    "UserStatus",
    "VerificationMethod",
    "VerificationStatus",
    "WebsiteStatus",
    "pg_enum",
]
