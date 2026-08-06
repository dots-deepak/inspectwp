"""Knowledge Base article schemas — `docs/04_API/knowledge_base.md` §7–§8.

PURPOSE
    The wire contract for `/knowledge-base`: what an issue means and how to fix it.

RESPONSIBILITIES
    Shape only. `KnowledgeBaseService` builds the nested objects from the columns
    and decides which fields are derived.

ARCHITECTURE DECISIONS

    THREE NESTED OBJECTS WHERE THE COLUMNS ARE PROSE.
    §7.3 specifies `remediation` as an object with eight keys, `verification` as an
    object with two, and `references` as a list of `{title, url, source}`. The
    table stores `remediation`, `best_practices` and `verification_steps` as Text
    and `external_references` as a list of bare URL strings.

    The prose is NOT split into steps. `remediation.summary` carries the stored
    text whole and `steps` is empty until steps are authored as steps. Splitting on
    paragraph breaks would present a guess as the author's instruction list, and a
    remediation cut in the wrong place is worse than one left intact — a user can
    follow half a step and believe they finished it. `SECURITY_KNOWLEDGE_BASE.md`
    §4–§9 defines these as authored fields; the API's job is to publish them, not
    to infer them.

    `source` IS DERIVED FROM THE URL HOST, WHICH IS NOT A GUESS.
    §7.4 permits nine sources — OWASP, MITRE, IETF, MDN, W3C, WordPress.org, NIST,
    PCI SSC, vendor documentation — and the host of an authoritative URL IS its
    source. `owasp.org` is OWASP; there is no interpretation involved. `title`
    falls back to the URL when none is stored, because a reference the reader can
    click is worth more than one with a fabricated title.

    `severity` AND `cvss_vector` COME FROM THE SECURITY CHECK.
    §335 calls `severity` "Severity per this article" and no column holds it.
    `relationships.md` §11 makes the article and the check one-to-one, so the check
    is the only source — and it is the right one: a finding's severity comes from
    the rule, so an article claiming a different severity would contradict every
    finding that cites it.

SECURITY CONSIDERATIONS
    * `author` is never exposed. §355: "Attributing security guidance to a named
      individual invites contact outside support channels and adds no value for the
      reader." There is no field for it here.
    * Nothing tenant-specific appears. §60: the Knowledge Base "is general security
      guidance, not customer data".
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class Reference(BaseModel):
    """§7.4 — an authoritative source.

    `source` IS REQUIRED because §7.4 makes it the constraint that protects trust:
    "never rely on unofficial blogs when an official reference exists". A reference
    with no attributable source has not met the bar the document sets.
    """

    title: str
    url: str
    source: str


class HostingGuide(BaseModel):
    """§7.3's `hosting_guides` entry — Apache, Nginx, Cloudflare, WP Engine, …

    `example` IS OPTIONAL because not every environment has one. A Cloudflare fix is
    a toggle in a dashboard; there is no configuration line to paste, and inventing
    one would be worse than omitting it.
    """

    environment: str
    instructions: str
    example: str | None = None


class Remediation(BaseModel):
    """§7.3 — the object that carries `SECURITY_KNOWLEDGE_BASE.md` §4–§9.

    EVERY LIST DEFAULTS TO EMPTY RATHER THAN NULL. A client rendering "Common
    mistakes" iterates; an empty list renders nothing and a `null` throws. §7.3
    treats `common_mistakes` as important enough to justify its own paragraph —
    "a warning is more valuable than the instruction it accompanies" — so the field
    is always present even when unpopulated.
    """

    summary: str
    estimated_fix_time: str | None = None
    difficulty: str | None = None
    required_skills: list[str] = []
    steps: list[str] = []
    best_practice: str | None = None
    hosting_guides: list[HostingGuide] = []
    common_mistakes: list[str] = []


class Verification(BaseModel):
    """§7.2's `verification` object — how a reader confirms their own fix."""

    summary: str
    steps: list[str] = []


class KnowledgeBaseArticle(BaseModel):
    """§7.1's fields.

    `business_impact` AND `technical_impact` ARE TYPED NULLABLE THOUGH §7.1 MARKS
    THEM REQUIRED. The columns behind them (`business_risk`, `security_risk`) are
    nullable, and all 58 seeded articles populate both — but typing them required
    would turn a single unpopulated draft into a `500` on a public endpoint. The
    documented intent is honoured by the data, not by a schema that cannot fail
    gracefully.
    """

    model_config = ConfigDict(from_attributes=True)

    knowledge_base_id: str
    rule_id: str
    version: str
    slug: str
    status: str
    title: str
    short_description: str | None = None
    summary: str
    technical_explanation: str
    detection_logic_summary: str | None = None
    common_causes: list[str] = []
    business_impact: str | None = None
    technical_impact: str | None = None
    user_impact: str | None = None
    compliance_impact: str | None = None
    severity: str
    cvss_score: float | None = None
    cvss_vector: str | None = None
    owasp_category: str | None = None
    cwe_id: str | None = None
    compliance_mappings: list[str] = []
    remediation: Remediation
    verification: Verification
    references: list[Reference] = []
    related_checks: list[str] = []
    tags: list[str] = []
    is_current_version: bool
    current_version: str
    published_at: datetime | None = None
    deprecated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ArticleSummary(BaseModel):
    """A row of `GET /knowledge-base` — metadata, not the whole article.

    THE LIST DOES NOT CARRY REMEDIATION. An article's remediation object runs to
    hundreds of lines with hosting guides for eleven environments; fifty of them in
    one response is a payload nobody reads. This mirrors the decision
    `findings.md` §6 makes for evidence — the expensive part is its own request.
    """

    knowledge_base_id: str
    rule_id: str
    version: str
    slug: str
    status: str
    title: str
    short_description: str | None = None
    severity: str
    category: str
    owasp_category: str | None = None
    cwe_id: str | None = None
    is_current_version: bool
    published_at: datetime | None = None
    updated_at: datetime


class VersionSummary(BaseModel):
    """§8.3's `data` entry.

    `change_type` AND `change_summary` ARE NULL UNTIL AUTHORED. No column holds
    them. §559 explains why they matter — a reader on an old version needs to know
    "whether the newer version is a wording improvement or a substantive change to
    the remediation, which is the difference between ignoring it and acting on it"
    — so they are published as `null` rather than omitted, which states plainly
    that the information is missing rather than implying there was no change.

    `POST /admin/knowledge-base/{kb_id}/publish` is where they would be recorded,
    and that endpoint is not built.
    """

    version: str
    status: str
    change_type: str | None = None
    change_summary: str | None = None
    published_at: datetime | None = None
    is_current_version: bool


class VersionCollection(BaseModel):
    """§8.3's envelope. Unpaginated — an article has versions, not thousands."""

    knowledge_base_id: str
    rule_id: str
    current_version: str | None = None
    data: list[VersionSummary]


__all__ = [
    "ArticleSummary",
    "HostingGuide",
    "KnowledgeBaseArticle",
    "Reference",
    "Remediation",
    "Verification",
    "VersionCollection",
    "VersionSummary",
]
