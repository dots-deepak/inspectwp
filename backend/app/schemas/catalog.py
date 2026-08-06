"""Security Check catalog schemas — `docs/04_API/knowledge_base.md` §5–§6.

PURPOSE
    The wire contract for `/security-checks`: the published answer to "what can
    InspectWP detect?"

RESPONSIBILITIES
    Shape only. `CatalogService` decides which fields are stored, which are
    derived from the rule class, and which come from the related article.

ARCHITECTURE DECISIONS

    THIS IS A PUBLIC RESOURCE, SO WHAT IS ABSENT MATTERS MORE THAN USUAL.
    §192: `internal_notes` "is never exposed. It exists for rule maintainers and
    may contain detection tuning detail or false-positive analysis that would help
    someone evade a check." There is deliberately no field for it here, and no
    `description` either — the human-facing explanation is the Knowledge Base
    article, not the rule row.

    `rule_id` IS THE IDENTIFIER, NOT A UUID. §180 makes this an explicit exception
    to `ADR-005`: "UUIDs exist to prevent enumeration of tenant data; a rule
    catalog is published documentation that is meant to be enumerable." So `id`
    does not appear in the response at all — publishing both would create a second
    identifier for the same concept.

    THREE FIELDS DESCRIBE BEHAVIOUR AND COME FROM THE RULE CLASS.
    `confidence_strategy`, `supports_verification` and `evidence_type` are
    `BaseRule` class attributes, not columns. §5.4's reasoning applies: a stored
    `supports_verification` that disagrees with the rule is a Verify button that
    404s.

SECURITY CONSIDERATIONS
    * No tenant data is reachable through this schema. §62: "Neither resource
      contains a finding, a website, or a score. Public access is safe because
      these resources have no ownership dimension at all."
    * `internal_notes` and the numeric primary key are both omitted, as above.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SecurityCheckResponse(BaseModel):
    """§5.1's 22 fields, in §5.2's order.

    NULLABILITY FOLLOWS §5.1 WITH ONE STATED EXCEPTION: `introduced_in_version` is
    marked required there and is optional here, because the 65 rules already in
    the catalog were introduced by releases nobody recorded. A fabricated version
    would be indistinguishable from a real one and therefore uncorrectable; `null`
    says "unknown", which is true. See migration `c5e2a7b93f18`.
    """

    model_config = ConfigDict(from_attributes=True)

    rule_id: str
    slug: str
    rule_name: str
    rule_version: str
    category: str
    scanner_module: str
    severity: str
    confidence_strategy: str
    status: str
    enabled: bool
    cvss_base_score: float | None = None
    cvss_vector: str | None = None
    owasp_category: str | None = None
    cwe_id: str | None = None
    cwe_name: str | None = None
    knowledge_base_id: str | None = None
    supports_verification: bool
    evidence_type: str | None = None
    documentation_url: str | None = None
    introduced_in_version: str | None = None
    deprecated_in_version: str | None = None
    created_at: datetime
    updated_at: datetime


class SeverityBreakdown(BaseModel):
    """§6.5's per-category counts.

    EVERY SEVERITY IS PRESENT AND ZERO IS A REAL ANSWER. A category with no
    Critical rules reports `"critical": 0` rather than omitting the key — a client
    rendering a breakdown needs the same five keys every time, and an omitted key
    reads as "unknown" when the truth is "none".
    """

    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    info: int = 0


class CategorySummary(BaseModel):
    """§6.5. What lets an onboarding screen state what the product checks.

    §313: "generated from the catalog rather than maintained by hand" — which is
    why `rule_count` is counted rather than written down. A hand-maintained figure
    is wrong the first time a rule ships and nobody notices for a release.
    """

    category: str
    display_name: str
    description: str
    scanner_module: str
    rule_count: int
    enabled_rule_count: int
    severity_breakdown: SeverityBreakdown


class CategoryCollection(BaseModel):
    """§6.5 returns a bare `data` array — no pagination.

    There are seven categories and there will not be seventy. Paginating a
    closed set of seven would add a cursor a client has to loop on for no
    possible benefit; `PAGINATION.md` §3 scopes cursors to collections that grow.
    """

    data: list[CategorySummary]


__all__ = [
    "CategoryCollection",
    "CategorySummary",
    "SecurityCheckResponse",
    "SeverityBreakdown",
]
