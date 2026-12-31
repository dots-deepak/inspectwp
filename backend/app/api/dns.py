"""HTTP route for bounded DNS observations of the normalized target host."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.audits.dns import DNSAuditResponse, analyze_dns
from app.core.dns_resolver import DNSResolver, SystemDNSResolver
from pydantic import Field, field_validator

from app.core.models import AuditRequest
from app.core.target import TargetError, normalize_target


router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


class DNSAuditRequest(AuditRequest):
    email_domain: str | None = Field(default=None, max_length=253)
    dkim_selector: str | None = Field(default=None, max_length=63)

    @field_validator("email_domain")
    @classmethod
    def validate_email_domain(cls, value: str | None) -> str | None:
        if value is not None and (
            not re.fullmatch(r"(?=.{1,253}$)[a-zA-Z0-9.-]+", value)
            or any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in value.rstrip(".").split("."))
            or len(value.rstrip(".").split(".")) < 2
        ):
            raise ValueError("invalid email domain")
        return value.lower().rstrip(".") if value else value

    @field_validator("dkim_selector")
    @classmethod
    def validate_dkim_selector(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", value):
            raise ValueError("invalid DKIM selector")
        return value


def get_dns_resolver() -> DNSResolver:
    return SystemDNSResolver()


@router.post(
    "/dns",
    response_model=DNSAuditResponse,
    responses={422: {"description": "Invalid request or target"}},
)
async def audit_dns(
    request: DNSAuditRequest,
    resolver: Annotated[DNSResolver, Depends(get_dns_resolver)],
) -> DNSAuditResponse | JSONResponse:
    try:
        target = normalize_target(request.url)
    except TargetError:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_target",
                    "message": "The URL is invalid or outside the allowed target policy.",
                }
            },
        )
    email_domain = request.email_domain or target.host
    if request.email_domain and not (
        target.host == email_domain or target.host.endswith("." + email_domain)
    ):
        return JSONResponse(status_code=422, content={"error": {"code": "invalid_email_domain", "message": "The email domain must be the target host or one of its parent domains."}})
    return await analyze_dns(
        hostname=target.host,
        resolver=resolver,
        requested_url=target.redacted_url,
        email_domain=email_domain,
        email_domain_source="caller_supplied" if request.email_domain else "exact_target_host",
        dkim_selector=request.dkim_selector,
    )
