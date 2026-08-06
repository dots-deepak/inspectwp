"""Error categories and the Step 2 error code registry.

Categories come from docs/01_ARCHITECTURE/ARCHITECTURE.md §14 and are
reproduced in docs/04_API/ERROR_HANDLING.md §5. They are a CLOSED set:
a new category is an architecture change, not a convenience.

Codes are the API contract; messages are not
(docs/04_API/ERROR_HANDLING.md §3.2). A client matches on `code` and
displays `message`, so a message may be reworded in any release while a
code may not.

Only codes reachable in Step 2 are registered here. The full registry is
docs/04_API/ERROR_HANDLING.md §8; entries arrive with their features.
"""

from __future__ import annotations

from enum import StrEnum


class ErrorCategory(StrEnum):
    """Architectural cause of a failure — docs/04_API/ERROR_HANDLING.md §5.

    Categories exist alongside HTTP status codes because status codes
    serve intermediaries while categories serve monitoring and clients.
    A spike in `VALIDATION` means a client shipped a bug; a spike in
    `INFRASTRUCTURE` means we are on fire. Both present as an elevated
    error rate, and only the category distinguishes them — which is what
    makes alert routing possible (§5.1).
    """

    VALIDATION = "validation"
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    BUSINESS = "business"
    SCANNER = "scanner"
    AI = "ai"
    DATABASE = "database"
    INFRASTRUCTURE = "infrastructure"
    EXTERNAL_SERVICE = "external_service"


class ErrorCode(StrEnum):
    """Stable, lowercase snake_case identifiers — the contract clients match on."""

    # Validation — docs/04_API/ERROR_HANDLING.md §8.1
    VALIDATION_FAILED = "validation_failed"
    MALFORMED_JSON = "malformed_json"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    RESOURCE_NOT_FOUND = "resource_not_found"
    # docs/04_API/knowledge_base.md §8.6. Four distinct 404 codes rather than one,
    # because each tells a client something different to do: retry with a known
    # identifier, retry with a known version, or stop asking because the article
    # is unpublished and will not become available by retrying.
    #
    # `knowledge_base_not_published` IS A 404 AND NOT A 403. §596: "A draft
    # article's existence is not information a public caller should receive —
    # publishing state is internal editorial workflow."
    KNOWLEDGE_BASE_NOT_FOUND = "knowledge_base_not_found"
    KNOWLEDGE_BASE_VERSION_NOT_FOUND = "knowledge_base_version_not_found"
    KNOWLEDGE_BASE_NOT_PUBLISHED = "knowledge_base_not_published"
    SECURITY_CHECK_NOT_FOUND = "security_check_not_found"

    # Authentication and authorization — docs/04_API/AUTHENTICATION.md §16.
    #
    # THE DISTINCTIONS ARE LOAD-BEARING, not cosmetic. §16.1 defines exactly
    # one correct client reaction per code, and two of them differ sharply:
    # `token_expired` means "refresh silently and retry once", while every
    # other 401 means "clear the session and redirect to login". Collapsing
    # them would log every user out every fifteen minutes.
    UNAUTHENTICATED = "unauthenticated"
    INVALID_TOKEN = "invalid_token"
    TOKEN_EXPIRED = "token_expired"
    TOKEN_REVOKED = "token_revoked"
    TOKEN_REUSE_DETECTED = "token_reuse_detected"
    SESSION_EXPIRED = "session_expired"
    INVALID_CREDENTIALS = "invalid_credentials"
    ACCOUNT_SUSPENDED = "account_suspended"
    ACCOUNT_INACTIVE = "account_inactive"
    # docs/04_API/RATE_LIMITING.md §10.2. DISTINCT FROM `too_many_attempts`, which
    # §6.3 reserves for a credential lockout: one says "you are sending requests too
    # fast", the other says "this account is locked". A client retries the first and
    # must not retry the second.
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    TOO_MANY_ATTEMPTS = "too_many_attempts"
    EMAIL_ALREADY_REGISTERED = "email_already_registered"
    EMAIL_NOT_VERIFIED = "email_not_verified"
    PERMISSION_DENIED = "permission_denied"
    WEAK_PASSWORD = "weak_password"

    # Projects — docs/04_API/projects.md §6.4, §8.4, §12.5.
    PROJECT_NAME_TAKEN = "project_name_taken"
    RESOURCE_ARCHIVED = "resource_archived"
    INVALID_STATE_TRANSITION = "invalid_state_transition"
    PLAN_LIMIT_EXCEEDED = "plan_limit_exceeded"
    PRECONDITION_FAILED = "precondition_failed"

    # Websites — docs/04_API/websites.md §5.3, §9.5, §10.4.
    WEBSITE_URL_TAKEN = "website_url_taken"
    PROJECT_ARCHIVED = "project_archived"
    WEBSITE_LIMIT_REACHED = "website_limit_reached"

    # Verification — docs/04_API/websites.md §8.2, §8.5, §8.6.
    VERIFICATION_FAILED = "verification_failed"
    VERIFICATION_METHOD_UNSUPPORTED = "verification_method_unsupported"
    VERIFICATION_TOKEN_EXPIRED = "verification_token_expired"

    # Scans — docs/04_API/scans.md §5.5, §9.3.
    #
    # §5.4's six creation gates each return a DISTINCT code, and the
    # distinctions drive different client behaviour: verification routes the
    # user to the verification endpoint, quota shows an upgrade prompt,
    # already-running links to the in-flight scan.
    WEBSITE_NOT_VERIFIED = "website_not_verified"
    WEBSITE_ARCHIVED = "website_archived"
    SCAN_ALREADY_RUNNING = "scan_already_running"
    SCAN_NOT_CANCELLABLE = "scan_not_cancellable"
    SOURCE_SCAN_REQUIRED = "source_scan_required"
    SOURCE_SCAN_INVALID = "source_scan_invalid"
    NO_FINDINGS_TO_VERIFY = "no_findings_to_verify"
    #: docs/04_API/scans.md §11.5 and ERROR_HANDLING.md §8: "Operation requires a
    #: completed scan." Comparison and report generation both need one — a running
    #: scan has no findings to compare and a failed one observed only part of the site.
    SCAN_NOT_COMPLETED = "scan_not_completed"
    SCAN_QUOTA_EXCEEDED = "scan_quota_exceeded"
    SCAN_CONCURRENCY_EXCEEDED = "scan_concurrency_exceeded"
    SCAN_QUEUE_UNAVAILABLE = "scan_queue_unavailable"

    # Findings — docs/04_API/findings.md §8.7, §9.7.
    #
    # `invalid_finding_transition` and `finding_already_resolved` are separate
    # because the client's remedy differs: the first is corrected by requesting a
    # permitted status, the second by accepting that the work is done. §8.7's own
    # example body distinguishes them.
    INVALID_FINDING_TRANSITION = "invalid_finding_transition"
    FINDING_ALREADY_RESOLVED = "finding_already_resolved"

    # Filtering — docs/04_API/FILTERING_AND_SORTING.md §6.
    UNSUPPORTED_FILTER = "unsupported_filter"

    # Pagination — docs/04_API/PAGINATION.md §4.4, §5
    INVALID_CURSOR = "invalid_cursor"
    LIMIT_EXCEEDED = "limit_exceeded"
    UNSUPPORTED_SORT_FIELD = "unsupported_sort_field"

    # Infrastructure / database — §8.9, §8.10
    INTERNAL_ERROR = "internal_error"
    SERVICE_TEMPORARILY_UNAVAILABLE = "service_temporarily_unavailable"
    DATABASE_UNAVAILABLE = "database_unavailable"

    # Database integrity — Step 4 Part 9.
    #
    # These are deliberately COARSE. A unique-violation and a
    # foreign-key-violation are distinguishable to the API because a client can
    # act on the difference ("that email is taken" vs "that project does not
    # exist"), whereas a deadlock and a serialization failure are both simply
    # "retry" and share one code.
    #
    # No code carries the constraint name. A constraint name leaks the schema —
    # `uq_users_email` tells an attacker the table and column, which is exactly
    # the internal detail docs/08_SECURITY/API_SECURITY.md §10.2 keeps out of
    # responses. The name is logged, never returned.
    RESOURCE_CONFLICT = "resource_conflict"
    REFERENCED_RESOURCE_MISSING = "referenced_resource_missing"
    CONSTRAINT_VIOLATION = "constraint_violation"
    CONCURRENT_UPDATE_CONFLICT = "concurrent_update_conflict"


#: Fields whose value is masked in `details.fields[].value`.
#: docs/04_API/ERROR_HANDLING.md §4.4
REDACTED_FIELDS: frozenset[str] = frozenset(
    {
        "password",
        "new_password",
        "current_password",
        "token",
        "refresh_token",
        "access_token",
        "api_key",
        "signing_secret",
        "secret_key",
        "jwt_secret_key",
    }
)

#: §4.4 — values longer than this are truncated with an ellipsis.
MAX_ECHOED_VALUE_LENGTH = 200
