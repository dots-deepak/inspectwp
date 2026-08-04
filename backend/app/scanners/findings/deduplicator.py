"""The finding fingerprint, and deduplication within one scan.

PURPOSE
    Give a finding a stable identity that survives a re-scan, so the same issue
    seen twice is recognised as one issue seen twice.

RESPONSIBILITIES
    Computing the fingerprint and collapsing duplicates inside a single scan. It
    writes nothing and reads no database.

WHY A FINGERPRINT IS NEEDED AT ALL
    A `FindingInstance` is immutable and belongs to one scan (`relationships.md`
    §8), so scan 26 of a website produces a new row for an issue that has been
    present since scan 1. Without a stable identity those 26 rows are 26 unrelated
    findings — and `findings.md` §3.1's `occurrence_count`, `first_detected_at` and
    `is_first_occurrence`, and §9's "Still Exists / Resolved / Reappeared", all
    become uncomputable.

    The fingerprint is what makes them one series.

WHAT GOES INTO IT, AND — MORE IMPORTANTLY — WHAT DOES NOT

    IN:   website id, rule id, detail code, location,
          and the (subject, location) pair of every evidence item

    OUT:  every observed VALUE, every expected value, every raw line,
          every timestamp, the severity, and the confidence

    THE EXCLUSION IS THE DESIGN DECISION. The Step 21 brief lists "Same Evidence"
    as a dedup criterion, and the obvious reading — hash the evidence — is wrong
    in a way that only shows up weeks later.

    Consider `INF-001`, which reports the `Server` header. On Monday it observes
    `nginx/1.24.0`; on Tuesday the host patches to `nginx/1.24.1`. Nothing about
    the finding has changed: the same header on the same site still discloses the
    same software. But a value-sensitive fingerprint changes, so Monday's finding
    is marked RESOLVED and Tuesday's is reported as NEW.

    The customer then sees a fix they did not make and a problem they did not
    introduce, `occurrence_count` resets to 1, and the trend line the fingerprint
    exists to draw is destroyed by a patch-level version bump. Every rule that
    reports an observed value — and most do — has this failure mode.

    So the fingerprint covers what the finding is ABOUT and not what it SAYS.
    `subject` and `location` name the thing observed (which header, which path,
    which DNS name); `observed` and `raw` are the proof, and proof is allowed to
    change while the problem stays the same.

    `detail_code` IS INCLUDED, and it carries the discrimination that dropping the
    values loses. A rule that can fail several ways sets it: `header_absent` and
    `max_age_too_short` are genuinely different findings about the same header, and
    fixing one while the other remains should read as one resolved and one still
    present.

WHAT THIS TRADE-OFF COSTS, STATED PLAINLY
    An evidence `subject` is a string in a rule's source. Rewording one — `"HSTS"`
    to `"Strict-Transport-Security"` — changes the fingerprint, so the next scan
    resolves the old series and starts a new one.

    That is the correct behaviour for a rule whose SCOPE changed and merely noisy
    for a cosmetic rename, and there is no way to tell the two apart from outside
    the rule. It is recorded as a carry-forward: an evidence subject is part of a
    rule's contract, and changing one warrants a `rule_version` bump.

WHY IT IS NOT A COLUMN
    `finding_instances.md` §4 does not list a fingerprint among the entity's
    business attributes, and the Step 21 brief says not to redesign the schema.
    It does not need to be one: every input is either a column (`website_id`,
    `rule_id`, `affected_url`) or already inside the evidence JSONB
    (`detail_code`, and each item's `subject` and `location`). So the fingerprint
    of a stored row is RECOMPUTED, by the same function, from the row itself.

    That is stronger than storing it. A stored value can disagree with the
    algorithm that produced it — after an upgrade, half a website's history hashes
    one way and half the other, and the mismatch presents as every finding
    resolving and reappearing at once. Recomputation cannot drift, because both
    sides of every comparison are computed by the same code at the same moment.

    A copy IS recorded in the payload under `fingerprint`, for export and support.
    It is a record, never an authority: nothing reads it back.

PERFORMANCE
    Matching is per (website, rule) and runs against
    `idx_finding_instances_website_rule`, the composite `finding_instances.md` §15
    documents. A scan compares its ~20 candidates against the previous scan's rows
    for the same website — tens of rows, one indexed query, hashing in Python.

    A stored, indexed fingerprint column would let PostgreSQL do the matching
    instead. That becomes worth its correctness cost if a website ever accumulates
    enough history that loading one rule's series is expensive; it is recorded as a
    carry-forward rather than built speculatively.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any
from uuid import UUID

import structlog

if TYPE_CHECKING:
    from app.models.finding_instance import FindingInstance
    from app.scanners.findings.builder import CandidateFinding

logger = structlog.get_logger(__name__)

#: Prefixed into every digest, so a change to WHAT is hashed is visible.
#:
#: Two fingerprints computed under different versions must never compare equal by
#: accident. Bumping this is a deliberate act with a known consequence — every
#: open finding resolves once and reappears once — and the version in the digest
#: is what makes that consequence a decision rather than a surprise.
FINGERPRINT_VERSION = "iwp-fp-v1"

#: Field separator. A control character, so no subject, path or DNS name can
#: contain it and shift a value into the next field. `a|b` and `a` + `|b` would
#: otherwise hash identically.
_SEPARATOR = "\x1f"


def fingerprint_for(
    *,
    website_id: UUID | str,
    rule_id: str,
    detail_code: str | None,
    location: str | None,
    identity_items: Iterable[tuple[str, str]] = (),
) -> str:
    """The stable identity of one finding. See the module docstring for the inputs.

    SHA-256, hex, full length. Not truncated: this is not a security boundary, but
    a collision would silently merge two distinct findings into one series and
    report one of them as resolved. Sixty-four characters cost nothing here because
    nothing is indexed on it.

    Every component is normalised — lowercased and stripped — so that a rule
    emitting `"Server"` and another emitting `"server"` about the same header
    produce one series rather than two.
    """
    parts: list[str] = [
        FINGERPRINT_VERSION,
        str(website_id),
        rule_id.strip().upper(),
        (detail_code or "").strip().lower(),
        _normalise_location(location),
    ]
    # Sorted, so evidence order cannot change the identity. A rule that reorders
    # its evidence items for readability must not resolve and re-raise its own
    # findings.
    parts.extend(
        f"{subject.strip().lower()}@{_normalise_location(item_location)}"
        for subject, item_location in sorted(identity_items)
    )
    digest = hashlib.sha256(_SEPARATOR.join(parts).encode("utf-8")).hexdigest()
    return digest


def _normalise_location(location: str | None) -> str:
    """Lowercase and strip a URL, path or DNS name.

    A trailing dot is removed because a DNS name is the same name with or without
    it, and `DNSLookup.name` carries it inconsistently depending on how the name
    was constructed. A trailing slash on a URL is NOT removed: `/admin` and
    `/admin/` can be genuinely different resources, and guessing costs more than
    it saves.
    """
    if not location:
        return ""
    return location.strip().lower().rstrip(".")


def fingerprint_of_row(finding: FindingInstance) -> str:
    """Recompute the fingerprint of a PERSISTED finding.

    THE COUNTERPART TO `fingerprint_for`, AND THE REASON NO COLUMN IS NEEDED. It
    reads the same five inputs back out of the row: three columns and two keys
    inside the evidence JSONB.

    A row whose `evidence` is null — permitted by `finding_instances.md` §14 for
    findings a rule explicitly allows to carry none — still fingerprints, on the
    columns alone. That is correct: such a finding is identified entirely by its
    rule and its location.
    """
    evidence = finding.evidence if isinstance(finding.evidence, dict) else {}
    return fingerprint_for(
        website_id=finding.website_id,
        rule_id=finding.rule_id,
        detail_code=evidence.get("detail_code"),
        location=finding.affected_url,
        identity_items=_identity_from_payload(evidence),
    )


def _identity_from_payload(evidence: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    """`(subject, location)` pairs out of a stored payload.

    Must produce the same set `EvidenceBundle.identity_items` produced when the row
    was written, which is why both read the same two keys out of the same `items`
    list rather than each having its own notion of identity.
    """
    items = evidence.get("items")
    if not isinstance(items, list):
        return ()
    pairs = {
        (str(entry.get("subject") or ""), str(entry.get("location") or ""))
        for entry in items
        if isinstance(entry, dict)
    }
    return tuple(sorted(pairs))


class Deduplicator:
    """Collapses candidates that share a fingerprint within ONE scan.

    WHY THIS IS NEEDED WHEN A RULE RUNS ONCE PER SCAN. Today it almost never
    fires: `RuleRegistry` refuses duplicate ids and the executor runs each rule
    once, so one scan produces at most one candidate per rule.

    It exists for the shape the next packs have. A cookie pack reports per cookie
    and a WordPress pack per endpoint — several findings from one rule, told apart
    by location. The moment a rule emits two results for the same object, this is
    what keeps one row from becoming two.

    MERGING KEEPS THE FIRST AND ADDS NOTHING. The second candidate's evidence is
    NOT appended: `finding_instances.md` §5 requires captured evidence never to be
    modified, and a merged payload would be a payload no single observation
    produced. The duplicate is counted and logged so a rule emitting them is
    visible rather than silently absorbed.
    """

    def __init__(self) -> None:
        self._seen: dict[str, CandidateFinding] = {}
        self._duplicates: list[str] = []

    def add(self, candidate: CandidateFinding) -> bool:
        """Record a candidate. Returns False when it duplicates one already held."""
        existing = self._seen.get(candidate.fingerprint)
        if existing is not None:
            self._duplicates.append(candidate.rule_id)
            logger.info(
                "findings.duplicate_collapsed",
                rule_id=candidate.rule_id,
                kept_rule_id=existing.rule_id,
                fingerprint=candidate.fingerprint[:12],
            )
            return False
        self._seen[candidate.fingerprint] = candidate
        return True

    def extend(self, candidates: Iterable[CandidateFinding]) -> None:
        for candidate in candidates:
            self.add(candidate)

    @property
    def unique(self) -> list[CandidateFinding]:
        """The surviving candidates, in the order they were offered.

        Insertion order, not fingerprint order. The rule executor already ordered
        its results by `RULE_ENGINE.md` §12's category sequence, and re-sorting by
        a hash would discard that for no gain.
        """
        return list(self._seen.values())

    @property
    def duplicates_collapsed(self) -> int:
        return len(self._duplicates)

    def fingerprints(self) -> frozenset[str]:
        return frozenset(self._seen)


__all__ = [
    "FINGERPRINT_VERSION",
    "Deduplicator",
    "fingerprint_for",
    "fingerprint_of_row",
]
