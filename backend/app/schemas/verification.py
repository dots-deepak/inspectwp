"""Verification request and response schemas — docs/04_API/websites.md §8.

PURPOSE
    Define the wire contract for the verification sub-resource.

ARCHITECTURE
    `VerificationStateResponse` serves §8.3, §8.4, and the success branch of
    §8.5 — all three return the same state object, differing only in which
    fields are populated. One model rather than three keeps them from drifting.

SECURITY CONSIDERATIONS
    THE TOKEN IS RETURNED, deliberately and necessarily. The user must publish
    it, so they must be able to read it. What makes that safe is the ownership
    gate: §13.1 restricts every verification endpoint to the website's owner,
    and an unowned website returns 404 before any token is serialized.

    It is returned ONLY here — never in `WebsiteResponse` (§3.1 omits it), and
    never in a log line.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import VerificationMethod, VerificationStatus, WebsiteStatus


class IssueTokenRequest(BaseModel):
    """`POST /websites/{id}/verification` — §8.4.

    `extra="forbid"`, so a client cannot smuggle a token of its own choosing
    and have it silently ignored — which would otherwise look like a successful
    request that verified nothing.
    """

    model_config = ConfigDict(extra="forbid")

    verification_method: VerificationMethod = Field(
        description="`html_meta_tag` or `verification_file`. Phase 2 methods return 422."
    )


class VerificationStateResponse(BaseModel):
    """§8.3's response shape, shared by issue and read.

    `verification_token` and `instructions` are absent until a method is
    chosen — there is nothing to publish and nothing to instruct before then.
    """

    model_config = ConfigDict(extra="forbid")

    website_id: UUID
    verification_status: VerificationStatus
    verification_method: VerificationMethod | None
    verification_token: str | None
    issued_at: datetime | None
    expires_at: datetime | None
    last_check_at: datetime | None
    last_check_result: str | None
    attempts: int
    max_attempts: int
    available_methods: list[str]
    instructions: dict[str, Any]


class VerificationCheckResponse(BaseModel):
    """§8.5's success response.

    Carries `status` — the WEBSITE's lifecycle status — alongside
    `verification_status`, because §8.5's example shows both: the check moves
    the website from `pending_verification` to `verified`, and a client
    rendering the asset needs the new value without a second request.
    """

    model_config = ConfigDict(extra="forbid")

    website_id: UUID
    verification_status: VerificationStatus
    verification_method: VerificationMethod | None
    verification_date: datetime | None
    status: WebsiteStatus
    checked_at: datetime | None
    attempts: int


__all__ = [
    "IssueTokenRequest",
    "VerificationCheckResponse",
    "VerificationStateResponse",
]
