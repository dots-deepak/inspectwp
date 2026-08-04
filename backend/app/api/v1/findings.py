"""`/api/v1/findings` endpoints — docs/04_API/findings.md.

PURPOSE
    Expose the evidence repository: retrieval, filtering, evidence, and the lifecycle
    transitions a user may request.

RESPONSIBILITIES
    HTTP translation, parameter validation and coercion. Every decision belongs to
    `FindingService` and `FindingLifecycle`.

ARCHITECTURE DECISIONS

    THERE IS NO `POST /findings` AND NO `DELETE`. §4: "Findings are created
    exclusively by the scanner. A client-created finding would be an assertion with no
    evidence." Their absence is the contract, not an omission — the same enforcement
    `ADR-010` uses for completed scans.

    `PATCH /findings/{id}` — DIVERGENCE, STATED.
    The Step 21 brief asks for it. §4 says "There is no `POST /findings`, no `PATCH
    /findings/{finding_id}`, and no `DELETE`", and §14 tests that `PATCH` returns 405,
    because "a generic PATCH would permit arbitrary writes to severity, evidence, or
    rule references".

    Both are honoured: the documented `POST /findings/{id}/status` is the canonical
    transition endpoint, and `PATCH` is registered as a hidden alias that accepts ONLY
    `status` and `note` and delegates to the same service call. `FindingPatchRequest`
    forbids extra fields, so the mutation §4 objects to is unreachable through it — the
    brief gets its verb and the document keeps its guarantee.

    This is the same resolution Step 8 used for `/verification/token` and Step 9 for
    `POST /scans/{id}/retry`, and it is recorded in `ROADMAP.md`.

    THE FILTER SURFACE IS AN ALLOW-LIST OF TYPED QUERY PARAMETERS, not a generic
    parser. `FILTERING_AND_SORTING.md` §3.2: "No client-supplied string ever reaches a
    query builder as a column name, an operator, or a direction." Declaring each
    operator as its own parameter also makes the supported set visible in the
    generated OpenAPI document (§4.3).

    `is_open` AND `status` ARE MUTUALLY EXCLUSIVE (§5.4.2), and an inverted range is
    rejected rather than returned empty (§4.4), "because an inverted range is almost
    always a client bug".

SECURITY CONSIDERATIONS
    * Every route requires the authenticated owner; an unowned finding returns 404.
    * `owner_id` is taken from the token, never from a parameter — §3.5: "`?user_id=`
      on a findings query is not a filter that reaches other tenants — it does not
      exist."
    * `Cache-Control` follows §6.3 and §7.3: evidence is `private, max-age=300`, a
      lifecycle change is `no-store`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.core.logging import get_logger
from app.dependencies.auth import ActiveUser, SessionDep
from app.exceptions.base import ValidationFailedError
from app.exceptions.project import UnsupportedFilterError
from app.models.enums import (
    Confidence,
    FindingStatus,
    RuleCategory,
    Severity,
)
from app.repositories.finding import FindingQuery
from app.schemas.common import Pagination
from app.schemas.finding import (
    EvidenceResponse,
    FalsePositiveRequest,
    FalsePositiveResponse,
    FindingListResponse,
    FindingPatchRequest,
    FindingResponse,
    FindingStatusRequest,
    FindingStatusResponse,
)
from app.services.finding import FindingService

logger = get_logger(__name__)

router = APIRouter(prefix="/findings", tags=["findings"])

#: Nested collections — §5.6. A separate router with its own prefix, registered after
#: the websites and scans routers so the more specific paths match their own routes.
#: Starlette matches in registration order and these do not overlap.
nested_router = APIRouter(tags=["findings"])

#: FILTERING_AND_SORTING.md §7.3 — wire names mapped to columns.
#:
#: Only indexed columns (§3.1). `severity` and `confidence` sort by RISK order without
#: a CASE expression because both are native PostgreSQL ENUMs and PostgreSQL orders an
#: ENUM by declaration order — §7.4: "The PostgreSQL ENUM declaration order defines
#: the ordinal, so this ordering is native to the database and index-backed."
SORTABLE_FIELDS: dict[str, str] = {
    "severity": "severity",
    "detected_at": "detected_at",
    "confidence": "confidence",
    "cvss_score": "cvss_score",
    "rule_id": "rule_id",
    "status": "status",
}

#: §6's error body enumerates the valid set "so a developer can correct the call
#: without opening documentation".
FILTERABLE_FIELDS: tuple[str, ...] = (
    "scan_session_id",
    "website_id",
    "project_id",
    "rule_id",
    "severity",
    "status",
    "confidence",
    "category",
    "knowledge_base_id",
    "cvss_score",
    "owasp_category",
    "cwe_id",
    "detected_at",
    "is_open",
)

#: §8.3 — a maximum of three sort fields, because "deeper multi-column sorts cannot be
#: index-backed".
MAX_SORT_FIELDS = 3

#: §4.2 — "A maximum of 50 values may be supplied to a single membership filter."
MAX_MEMBERSHIP_VALUES = 50

#: §8.3 — `q` is 2 to 128 characters.
MIN_SEARCH_LENGTH = 2
MAX_SEARCH_LENGTH = 128


def _resolve_sort(sort: str | None) -> str | None:
    """Translate a wire sort into column names, through the allow-list."""
    if not sort:
        return None
    tokens = [token.strip() for token in sort.split(",") if token.strip()]
    if len(tokens) > MAX_SORT_FIELDS:
        raise UnsupportedFilterError("sort", list(SORTABLE_FIELDS))
    resolved: list[str] = []
    for token in tokens:
        descending = token.startswith("-")
        field = token.lstrip("-+")
        if field not in SORTABLE_FIELDS:
            raise UnsupportedFilterError(field, list(SORTABLE_FIELDS))
        resolved.append(("-" if descending else "") + SORTABLE_FIELDS[field])
    return ",".join(resolved) if resolved else None


def _members(raw: str | None, enum: type, field: str) -> tuple[Any, ...]:
    """Parse a comma-separated membership filter into enum members — §4.2.

    An invalid member is REJECTED, not dropped. §3.4: "Silently ignoring an
    unrecognized filter is dangerous in a security product: a client that believes it
    requested `severity=critical` and receives every finding may report a filtered view
    that is not filtered."
    """
    if not raw:
        return ()
    values = [value.strip() for value in raw.split(",") if value.strip()]
    if len(values) > MAX_MEMBERSHIP_VALUES:
        raise UnsupportedFilterError(field, list(FILTERABLE_FIELDS))
    try:
        return tuple(enum(value) for value in values)
    except ValueError as exc:
        raise ValidationFailedError(
            f"{field} contains a value that is not valid for this field.",
            details={
                "fields": [
                    {
                        "field": field,
                        "code": "invalid_value",
                        "message": f"Allowed values: {', '.join(m.value for m in enum)}.",
                    }
                ]
            },
        ) from exc


def _strings(raw: str | None, field: str) -> tuple[str, ...]:
    if not raw:
        return ()
    values = tuple(value.strip() for value in raw.split(",") if value.strip())
    if len(values) > MAX_MEMBERSHIP_VALUES:
        raise UnsupportedFilterError(field, list(FILTERABLE_FIELDS))
    return values


def _inconsistent(field: str, message: str) -> ValidationFailedError:
    """§4.4 and §5.4.2's `inconsistent_fields`."""
    return ValidationFailedError(
        message,
        details={
            "fields": [{"field": field, "code": "inconsistent_fields", "message": message}]
        },
    )


def _build_query(
    *,
    owner_id: UUID,
    scan_session_id: UUID | None,
    website_id: UUID | None,
    project_id: UUID | None,
    rule_id: str | None,
    severity: str | None,
    severity_gte: Severity | None,
    severity_lte: Severity | None,
    status_filter: str | None,
    confidence: str | None,
    confidence_gte: Confidence | None,
    category: str | None,
    owasp_category: str | None,
    cwe_id: str | None,
    cvss_gte: float | None,
    cvss_lte: float | None,
    detected_from: datetime | None,
    detected_to: datetime | None,
    is_open: bool | None,
    q: str | None,
    include_history: bool,
) -> FindingQuery:
    """Validate and coerce the filter surface into a `FindingQuery`.

    Every cross-field rule §4 and §5 define is checked HERE, before any SQL is built,
    so a rejected request costs nothing and the error names the field.
    """
    statuses = _members(status_filter, FindingStatus, "status")

    if is_open is not None and statuses:
        # §5.4.2 — "`is_open` and `status` are mutually exclusive."
        raise _inconsistent(
            "is_open",
            "is_open and status cannot be combined. Use one or the other.",
        )

    # An inverted range on an ORDERED ENUM. Risk order runs opposite to ordinal order —
    # see `FindingRepository._apply_criteria` — so "at least high" combined with "at
    # most critical" is inverted precisely when the ordinals say gte > lte.
    if (
        severity_gte is not None
        and severity_lte is not None
        and severity_gte > severity_lte
    ):
        raise _inconsistent(
            "severity",
            "severity[gte] is less serious than severity[lte], so the range is empty.",
        )

    if cvss_gte is not None and cvss_lte is not None and cvss_gte > cvss_lte:
        raise _inconsistent("cvss_score", "cvss_score[gte] exceeds cvss_score[lte].")

    if detected_from is not None and detected_to is not None and detected_from > detected_to:
        raise _inconsistent("detected_at", "detected_at[gte] is later than detected_at[lt].")

    term = (q or "").strip() or None
    if term is not None and not (MIN_SEARCH_LENGTH <= len(term) <= MAX_SEARCH_LENGTH):
        raise ValidationFailedError(
            "The search term must be between 2 and 128 characters.",
            details={
                "fields": [
                    {"field": "q", "code": "too_short", "message": "2 to 128 characters."}
                ]
            },
        )

    return FindingQuery(
        owner_id=owner_id,
        scan_session_id=scan_session_id,
        website_id=website_id,
        project_id=project_id,
        rule_ids=_strings(rule_id, "rule_id"),
        statuses=statuses,
        severities=_members(severity, Severity, "severity"),
        confidences=_members(confidence, Confidence, "confidence"),
        categories=_members(category, RuleCategory, "category"),
        owasp_categories=_strings(owasp_category, "owasp_category"),
        cwe_ids=_strings(cwe_id, "cwe_id"),
        severity_gte=severity_gte,
        severity_lte=severity_lte,
        confidence_gte=confidence_gte,
        cvss_gte=cvss_gte,
        cvss_lte=cvss_lte,
        detected_from=detected_from,
        detected_to=detected_to,
        is_open=is_open,
        search=term,
        include_history=include_history,
    )


# ── List ──────────────────────────────────────────────────────────────


@router.get("", response_model=FindingListResponse, summary="List findings")
async def list_findings(
    user: ActiveUser,
    session: SessionDep,
    scan_session_id: Annotated[UUID | None, Query()] = None,
    website_id: Annotated[UUID | None, Query()] = None,
    project_id: Annotated[UUID | None, Query()] = None,
    rule_id: Annotated[str | None, Query(description="Comma-separated — §4.2")] = None,
    severity: Annotated[str | None, Query(description="Comma-separated")] = None,
    severity_gte: Annotated[
        Severity | None, Query(alias="severity[gte]", description="At least this serious")
    ] = None,
    severity_lte: Annotated[Severity | None, Query(alias="severity[lte]")] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    confidence: Annotated[str | None, Query()] = None,
    confidence_gte: Annotated[Confidence | None, Query(alias="confidence[gte]")] = None,
    category: Annotated[str | None, Query()] = None,
    owasp_category: Annotated[str | None, Query()] = None,
    cwe_id: Annotated[str | None, Query()] = None,
    cvss_gte: Annotated[float | None, Query(alias="cvss_score[gte]", ge=0, le=10)] = None,
    cvss_lte: Annotated[float | None, Query(alias="cvss_score[lte]", ge=0, le=10)] = None,
    detected_from: Annotated[datetime | None, Query(alias="detected_at[gte]")] = None,
    detected_to: Annotated[datetime | None, Query(alias="detected_at[lt]")] = None,
    is_open: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query(description="Prefix over rule_id — §8.2")] = None,
    include_history: Annotated[bool, Query(description="§5.6 — widen past the latest scan")] = False,
    sort: Annotated[str | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    include_total: Annotated[bool, Query()] = False,
) -> FindingListResponse:
    """List findings — §5.

    THE DEFAULT SCOPE FOR A WEBSITE OR PROJECT QUERY IS THE LATEST COMPLETED SCAN
    (§5.6). Returning a website's whole history by default "would present long-fixed
    problems as current — the single most misleading thing this API could do".

    The default sort is `severity,-detected_at` (§5.5): "the order the user should act
    on them". Sorting by recency alone "would bury a critical exposure beneath five
    informational notes detected a second later".
    """
    query = _build_query(
        owner_id=user.id,
        scan_session_id=scan_session_id,
        website_id=website_id,
        project_id=project_id,
        rule_id=rule_id,
        severity=severity,
        severity_gte=severity_gte,
        severity_lte=severity_lte,
        status_filter=status_filter,
        confidence=confidence,
        confidence_gte=confidence_gte,
        category=category,
        owasp_category=owasp_category,
        cwe_id=cwe_id,
        cvss_gte=cvss_gte,
        cvss_lte=cvss_lte,
        detected_from=detected_from,
        detected_to=detected_to,
        is_open=is_open,
        q=q,
        include_history=include_history,
    )

    payloads, page = await FindingService(session).list_payloads(
        query,
        sort=_resolve_sort(sort),
        cursor=cursor,
        limit=limit,
        include_total=include_total,
    )

    return FindingListResponse(
        data=[FindingResponse.model_validate(payload) for payload in payloads],
        pagination=Pagination(
            limit=page.limit,
            has_more=page.has_more,
            next_cursor=page.next_cursor,
            prev_cursor=page.prev_cursor,
            total_count=page.total_count,
        ),
    )


@nested_router.get(
    "/websites/{website_id}/findings",
    response_model=FindingListResponse,
    summary="List a website's findings",
)
async def list_website_findings(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    severity_gte: Annotated[Severity | None, Query(alias="severity[gte]")] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    is_open: Annotated[bool | None, Query()] = None,
    include_history: Annotated[bool, Query()] = False,
    sort: Annotated[str | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> FindingListResponse:
    """§5.6's nested collection — the latest completed scan unless `include_history`.

    A NARROWER FILTER SURFACE THAN `/findings`, deliberately. The path already fixes
    the website, and the remaining parameters are the ones the website findings view
    actually uses. A client needing the full surface has `/findings?website_id=`, which
    is the same query — so duplicating twenty parameters here would be twenty more
    places for the two to disagree.
    """
    return await list_findings(
        user=user,
        session=session,
        website_id=website_id,
        severity_gte=severity_gte,
        status_filter=status_filter,
        is_open=is_open,
        include_history=include_history,
        sort=sort,
        cursor=cursor,
        limit=limit,
    )


@nested_router.get(
    "/scans/{scan_id}/findings",
    response_model=FindingListResponse,
    summary="List a scan's findings",
)
async def list_scan_findings(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    severity_gte: Annotated[Severity | None, Query(alias="severity[gte]")] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    sort: Annotated[str | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    include_total: Annotated[bool, Query()] = False,
) -> FindingListResponse:
    """Findings from one scan — §5.6.

    NO SCAN-SCOPE PARAMETER AND NO `include_history`. §5.6: "Scan-scoped queries need
    no such parameter: a scan is one immutable point in time."
    """
    return await list_findings(
        user=user,
        session=session,
        scan_session_id=scan_id,
        severity_gte=severity_gte,
        status_filter=status_filter,
        sort=sort,
        cursor=cursor,
        limit=limit,
        include_total=include_total,
    )


# ── Retrieve ──────────────────────────────────────────────────────────


@router.get("/{finding_id}", response_model=FindingResponse, summary="Retrieve a finding")
async def get_finding(
    finding_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    expand: Annotated[str | None, Query(description="`evidence` — §3.5")] = None,
) -> FindingResponse:
    """One finding, WITH its derived history — §3.1.

    A finding's detection data is immutable, so it is cacheable; its lifecycle is not,
    which is why the window is short and revalidated rather than long.
    """
    expansions = {value.strip() for value in (expand or "").split(",") if value.strip()}
    payload = await FindingService(session).get_payload(
        finding_id, user.id, include_evidence="evidence" in expansions
    )
    response.headers["Cache-Control"] = "private, max-age=60, must-revalidate"
    return FindingResponse.model_validate(payload)


@router.get(
    "/{finding_id}/evidence",
    response_model=EvidenceResponse,
    summary="Full evidence object",
)
async def get_finding_evidence(
    finding_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> EvidenceResponse:
    """§6 — the evidence that makes a finding trustworthy rather than an assertion.

    Secret-shaped values were redacted at capture and again at storage; key names
    survive, because `DB_PASSWORD=[REDACTED]` proves what was exposed without
    InspectWP retaining a third party's credential (§6.5).
    """
    payload = await FindingService(session).evidence_payload(finding_id, user.id)
    # §6.3's documented header.
    response.headers["Cache-Control"] = "private, max-age=300, must-revalidate"
    return EvidenceResponse.model_validate(payload)


# ── Lifecycle ─────────────────────────────────────────────────────────


def _next_actions(finding_id: UUID, current: FindingStatus) -> list[dict[str, str]]:
    """§8.4's `next_actions`, which turns a status field into a workflow."""
    if current is FindingStatus.IN_PROGRESS:
        return [
            {
                "action": "verify",
                "endpoint": f"/api/v1/findings/{finding_id}/verify",
                "description": "Run a verification scan once the fix is deployed.",
            }
        ]
    if current is FindingStatus.DETECTED:
        return [
            {
                "action": "acknowledge",
                "endpoint": f"/api/v1/findings/{finding_id}/status",
                "description": "Acknowledge the finding to begin triage.",
            }
        ]
    return []


@router.post(
    "/{finding_id}/status",
    response_model=FindingStatusResponse,
    summary="Transition lifecycle status",
)
async def transition_finding(
    finding_id: UUID,
    payload: FindingStatusRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> FindingStatusResponse:
    """§8 — the canonical lifecycle transition.

    `status: resolved` IS REFUSED with `409 invalid_finding_transition`, and the error
    names `/verify`. §8.5: "a security product that lets users self-declare fixes
    reports claims rather than observations — and the score, the dashboard, and every
    report would inherit that."
    """
    finding, outcome = await FindingService(session).transition(
        finding_id, user.id, status=payload.status, note=payload.note
    )
    response.headers["Cache-Control"] = "no-store"
    return FindingStatusResponse(
        finding_id=finding.id,
        status=finding.status,
        previous_status=outcome.previous_status,
        status_note=finding.verification_notes,
        resolved_at=finding.resolved_at,
        verified_at=finding.verified_at,
        updated_at=finding.updated_at,
        transitioned_by=user.id,
        next_actions=_next_actions(finding.id, FindingStatus(finding.status)),
    )


@router.patch(
    "/{finding_id}",
    response_model=FindingStatusResponse,
    summary="Update lifecycle status (alias of POST /status)",
    include_in_schema=False,
)
async def patch_finding(
    finding_id: UUID,
    payload: FindingPatchRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> FindingStatusResponse:
    """The Step 21 brief's `PATCH`. LIFECYCLE ONLY — see the module docstring.

    Hidden from OpenAPI because §4's endpoint list is the published contract. A
    request with no `status` is rejected rather than treated as a no-op: a client that
    sent `{"severity": "low"}` and received 200 would believe the write succeeded.
    """
    if payload.status is None:
        raise ValidationFailedError(
            "status is required. Only the lifecycle status and its note can be changed.",
            details={
                "fields": [
                    {
                        "field": "status",
                        "code": "required",
                        "message": "Findings are immutable except for status and note.",
                    }
                ],
                "mutable_fields": ["status", "note"],
                "canonical_endpoint": f"/api/v1/findings/{finding_id}/status",
            },
        )
    return await transition_finding(
        finding_id,
        FindingStatusRequest(status=payload.status, note=payload.note),
        user,
        session,
        response,
    )


@router.post(
    "/{finding_id}/false-positive",
    response_model=FalsePositiveResponse,
    summary="Mark as a false positive",
)
async def mark_false_positive(
    finding_id: UUID,
    payload: FalsePositiveRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> FalsePositiveResponse:
    """§9 — record a disputed detection.

    THE ORIGINATING SCAN'S SCORE IS NOT RECALCULATED (§9.5), and `score_impact` says
    so, because "a user who marks a false positive and sees no score change will
    otherwise assume the feature is broken".
    """
    service = FindingService(session)
    finding, outcome, false_positive = await service.mark_false_positive(
        finding_id,
        user.id,
        reason=payload.reason,
        note=payload.note,
        apply_to_future_scans=payload.apply_to_future_scans,
    )
    response.headers["Cache-Control"] = "no-store"
    return FalsePositiveResponse(
        finding_id=finding.id,
        status=finding.status,
        previous_status=outcome.previous_status,
        false_positive=false_positive,
        score_impact=service.score_impact(),
        updated_at=finding.updated_at,
    )


# ── Methods that deliberately do not exist ────────────────────────────
#
# §14 requires `POST /findings`, `DELETE /findings/{id}` and a generic write to be
# refused. FastAPI answers an undeclared method on a declared path with 405 by
# itself, so nothing needs to be written here — and that is the point: the guarantee
# holds because the routes do not exist, not because a handler refuses them.
#
# `PATCH` is the single exception, narrowed to the two mutable fields — see the module
# docstring.


@router.post("", include_in_schema=False, status_code=status.HTTP_405_METHOD_NOT_ALLOWED)
async def create_finding_not_allowed() -> Response:
    """Declared ONLY so the 405 carries the error envelope and an explanation.

    Without it FastAPI returns a bare `{"detail": "Method Not Allowed"}` for
    `POST /findings`, which is a different shape from every other error this API
    produces (`ERROR_HANDLING.md` §4.2). This route makes the refusal explicit and
    says why.
    """
    from app.exceptions.base import MethodNotAllowedError

    raise MethodNotAllowedError(
        "Findings are created only by the scanner. Start a scan with POST /api/v1/scans."
    )


__all__ = ["nested_router", "router"]
