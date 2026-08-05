"""Serializer — a comparison becomes the documented payload.

PURPOSE
    Render a `ComparisonResult` as `scans.md` §11.3's response, plus the Step 24 brief's
    additions.

RESPONSIBILITIES
    Shaping. It computes nothing and loads nothing.

ARCHITECTURE DECISIONS

    §11.3's SHAPE IS THE CONTRACT, AND IT IS RULE-KEYED.
    Its entries carry `rule_id`, `knowledge_base_id`, `title`, `severity` and the relevant
    finding ids — no location, no fingerprint. Matching is finer than that (see
    `matcher.py`), so entries are GROUPED BY RULE for the payload and `location` and
    `instances` are added beside the documented fields.

    A client written against §11.3 therefore reads exactly what it expects; a client that
    needs to know WHICH of three cookies was fixed can see it. Neither has to parse a
    shape the document does not describe.

    `title` COMES FROM THE PINNED ARTICLE, resolved by the caller.
    A finding stores no title — `findings.md` §3.4 resolves it from the article at read
    time — so the caller supplies a `rule_id -> title` map and the rule id stands in when
    it cannot. Inventing a title here would put article prose into a comparison, which
    `ADR-008` keeps out of detection records.

    `rules_no_longer_available` IS A SEPARATE ARRAY, NEVER FOLDED INTO `resolved`.
    §11.5: "Silently reporting a removed rule as a fix would tell the user they solved a
    problem they never touched." It is the most consequential line in this file, and the
    reason the array exists at all.

    EMPTY GROUPS ARE PRESENT AS EMPTY LISTS. §11.3's own example shows `"reappeared": []`.
    A client rendering four sections must not have to distinguish "nothing reappeared" from
    "the key is missing".
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.scanners.verification.comparator import ComparisonResult
from app.scanners.verification.matcher import group_by_rule


def comparison_payload(
    result: ComparisonResult,
    *,
    titles: dict[str, str] | None = None,
    computed_at: datetime | None = None,
    include_timeline: bool = True,
) -> dict[str, Any]:
    """§11.3's response body.

    Field order follows the document, so a reader comparing the two sees them in the same
    sequence.
    """
    names = titles or {}

    payload: dict[str, Any] = {
        "current_scan": _scan_summary(result.current),
        "baseline_scan": _scan_summary(result.baseline),
        "score": result.score.to_payload(),
        "severity_delta": result.severity,
        "resolved": _resolved(result, names),
        "introduced": _side(result.diff.introduced, names, key="current_finding_id"),
        "reappeared": _reappeared(result, names),
        "persisting": _persisting(result, names),
        "summary": result.summary,
        # §11.5's flags. Both say "part of this difference may not be the website".
        "rule_set_changed": result.rule_set_changed,
        "rules_no_longer_available": _unavailable(result, names),
        "partial_scan": result.partial_scan,
        # The Step 24 brief's additions.
        "verified": result.verified,
        "category_changes": [delta.to_payload() for delta in result.categories],
        "changed": _changed(result, names),
        "computed_at": computed_at,
    }
    if include_timeline:
        payload["timeline"] = result.timeline.to_payload()
    return payload


def _scan_summary(scan: Any) -> dict[str, Any]:
    """§11.3's `current_scan` and `baseline_scan` objects."""
    return {
        "scan_id": scan.id,
        "scan_number": scan.scan_number,
        "scan_type": str(getattr(scan.scan_type, "value", scan.scan_type)),
        "completed_at": scan.completed_at,
        "security_score": scan.security_score,
        "grade": scan.grade,
        "rule_set_version": getattr(scan, "rule_set_version", None),
        "score_algorithm_version": getattr(scan, "score_algorithm_version", None),
    }


def _entry(
    finding: Any, names: dict[str, str], *, key: str, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One §11.3 entry, keyed by rule with the finding id under `key`."""
    rule_id = str(getattr(finding, "rule_id", ""))
    entry: dict[str, Any] = {
        "rule_id": rule_id,
        "knowledge_base_id": f"KB-{rule_id}",
        "title": names.get(rule_id, rule_id),
        "severity": str(getattr(finding.severity, "value", finding.severity)),
        key: finding.id,
        # Beyond §11.3, and the reason matching is by fingerprint: which instance.
        "location": getattr(finding, "affected_url", None),
        "evidence_summary": getattr(finding, "evidence_summary", None),
    }
    if extra:
        entry.update(extra)
    return entry


def _side(findings: list[Any], names: dict[str, str], *, key: str) -> list[dict[str, Any]]:
    """A one-sided group, grouped by rule with instance counts.

    GROUPED SO ONE RULE IS ONE ROW. A cookie rule that fired on eight cookies is one issue
    to fix, and eight rows would bury the other seven findings in a summary —
    `RISK_PRIORITIZATION.md` §7.2 applies the same reasoning to recommendations.
    """
    rows: list[dict[str, Any]] = []
    for rule_id, group in group_by_rule(findings).items():
        first = group[0]
        rows.append(
            _entry(
                first,
                names,
                key=key,
                extra={
                    "instances": len(group),
                    "locations": [
                        getattr(item, "affected_url", None)
                        for item in group
                        if getattr(item, "affected_url", None)
                    ],
                },
            )
        )
        del rule_id
    return rows


def _resolved(result: ComparisonResult, names: dict[str, str]) -> list[dict[str, Any]]:
    return _side(result.diff.resolved, names, key="baseline_finding_id")


def _reappeared(result: ComparisonResult, names: dict[str, str]) -> list[dict[str, Any]]:
    """Reappearances, with when the issue was first ever seen.

    `first_detected_at` is what makes a reappearance legible: an issue first seen four
    months ago, fixed, and back today is a process problem, and the date is what says so.
    """
    rows: list[dict[str, Any]] = []
    for rule_id, group in group_by_rule(result.diff.reappeared).items():
        first = group[0]
        from app.scanners.findings.deduplicator import fingerprint_of_row

        fingerprint = fingerprint_of_row(first)
        rows.append(
            _entry(
                first,
                names,
                key="current_finding_id",
                extra={
                    "instances": len(group),
                    "first_detected_at": result.history.first_seen(fingerprint),
                    "previous_occurrences": result.history.occurrence_count(fingerprint),
                },
            )
        )
        del rule_id
    return rows


def _persisting(result: ComparisonResult, names: dict[str, str]) -> list[dict[str, Any]]:
    """§11.3's `persisting`, with `first_detected_at` and `occurrences`.

    §11.4: "`persisting` entries carry `first_detected_at` and `occurrences`, so an issue
    open across four scans is visibly stale rather than looking newly reported."

    `occurrences` COUNTS THE PRIOR SERIES PLUS THIS SCAN. The history index excludes the
    two compared scans, so a finding present in scans 24, 25, 26 and 27 has two prior
    occurrences recorded plus the two here — and reporting only the two the index holds
    would understate how long the customer has had the problem.
    """
    rows: list[dict[str, Any]] = []
    for item in result.diff.persisting:
        pair = item.pair
        prior = result.history.occurrence_count(pair.fingerprint)
        first_seen = result.history.first_seen(pair.fingerprint)
        rows.append(
            {
                "rule_id": pair.rule_id,
                "knowledge_base_id": f"KB-{pair.rule_id}",
                "title": names.get(pair.rule_id, pair.rule_id),
                "severity": str(
                    getattr(pair.current.severity, "value", pair.current.severity)
                ),
                "baseline_finding_id": pair.baseline.id,
                "current_finding_id": pair.current.id,
                # The baseline and current occurrences are always two of them.
                "occurrences": prior + 2,
                "first_detected_at": first_seen or pair.baseline.detected_at,
                "location": getattr(pair.current, "affected_url", None),
                "changed": item.changed,
                "changes": [
                    {"kind": change.kind, "before": change.before, "after": change.after}
                    for change in item.changes
                ],
            }
        )
    return rows


def _changed(result: ComparisonResult, names: dict[str, str]) -> list[dict[str, Any]]:
    """Persisting findings that changed — the brief's severity, evidence and KB signals.

    A SEPARATE VIEW OF `persisting`, not a fifth category. The finding is still present, so
    reclassifying it would take it out of the count of what remains — and a customer whose
    finding merely got more severe must not see it disappear from "remaining issues".
    """
    return [
        {
            "rule_id": item.pair.rule_id,
            "title": names.get(item.pair.rule_id, item.pair.rule_id),
            "current_finding_id": item.pair.current.id,
            "kinds": list(item.change_kinds()),
            "changes": [
                {"kind": change.kind, "before": change.before, "after": change.after}
                for change in item.changes
            ],
        }
        for item in result.diff.changed_persisting()
    ]


def _unavailable(result: ComparisonResult, names: dict[str, str]) -> list[dict[str, Any]]:
    """§11.5's `rules_no_longer_available`.

    Baseline findings whose rule did not run in the current scan. Reported so their absence
    is never read as a fix — see the module docstring.
    """
    rows: list[dict[str, Any]] = []
    for rule_id, group in group_by_rule(result.diff.unavailable).items():
        rows.append(
            {
                "rule_id": rule_id,
                "title": names.get(rule_id, rule_id),
                "severity": str(
                    getattr(group[0].severity, "value", group[0].severity)
                ),
                "instances": len(group),
                "reason": (
                    "verification_scan"
                    if result.partial_scan
                    else "rule_not_executed"
                ),
                "baseline_finding_id": group[0].id,
            }
        )
    return rows


__all__ = ["comparison_payload"]
