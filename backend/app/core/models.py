"""Stable typed API and scan result contracts for Phase 00."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    service: Literal["inspect-wp-backend"]
    api_version: Literal["1.0"]


class AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(min_length=1, max_length=2048)


class TargetResult(BaseModel):
    requested_url: str
    final_url: str | None = None
    scope: Literal["single_page"] = "single_page"


class ScanResult(BaseModel):
    mode: Literal["static"] = "static"
    started_at: datetime
    duration_ms: int = Field(ge=0)
    status: Literal["completed", "partial", "failed"]


class FindingResult(BaseModel):
    check_id: str
    title: str
    status: Literal["pass", "warning", "fail", "info", "unknown", "not_applicable", "not_run", "error"]
    severity: Literal["critical", "high", "medium", "low", "info", "none"]
    confidence: Literal["high", "medium", "low", "unknown"]
    value: dict[str, object] = Field(default_factory=dict)
    evidence: list[dict[str, str]] = Field(default_factory=list)
    recommendation: str | None = None
    limitations: list[str] = Field(default_factory=list)


class ModuleResult(BaseModel):
    id: str
    status: Literal["completed", "partial", "failed", "skipped"]
    duration_ms: int = Field(ge=0)
    findings: list[FindingResult] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class AuditResult(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    target: TargetResult
    scan: ScanResult
    modules: list[ModuleResult] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
