"""Finding lifecycle — the state machine, and who may move it.

PURPOSE
    Own every transition of `finding_instances.status`, the only mutable part of a
    finding, and emit the audit events `docs/04_API/findings.md` §12 requires.

RESPONSIBILITIES
    Deciding whether a transition is permitted and applying it. It does not decide
    whether an issue still exists — the scanner does — and it never touches
    evidence, severity, or a knowledge base reference.

ARCHITECTURE DECISIONS

    THERE ARE TWO TRANSITION TABLES, NOT ONE. This is the central decision in the
    file, and `findings.md` §8.5 is why:

        "resolved is reachable only through a Verification Scan. This is the most
        consequential rule in this document... If a user could self-declare
        resolution, the security score, the dashboard, and every report would
        reflect claims rather than observations."

    A single table with a permission check beside it would put the guarantee in a
    conditional, where a later refactor can lose it. Two tables put it in the data:
    `USER_TRANSITIONS` has no edge to `RESOLVED` from any state, so there is no
    argument a caller can pass to reach it. `SCANNER_TRANSITIONS` is reachable only
    from `FindingsEngine`, which runs in a worker with no request behind it.

    A USER WHO DISPUTES A FINDING HAS AN HONEST ALTERNATIVE. §9 records a false
    positive as a disputed detection rather than as a fix — which is why
    `FALSE_POSITIVE` is reachable from every open state and `RESOLVED` is not.

    ONLY A RULE THAT ACTUALLY RAN MAY RESOLVE ANYTHING.
    A verification scan runs one rule (`RULE_ENGINE.md` §18). If absence were read
    as resolution without checking WHICH rules observed the site, verifying
    `FIL-006` would resolve every other finding on the website — silently, and
    reported to the customer as forty fixes they did not make.

    So `resolvable_rule_ids` carries only the rules whose verdict this scan was
    `PASSED`. A rule that SKIPPED observed nothing; a rule that ERRORED observed
    nothing; and a rule that FAILED found the issue still present. All three are
    excluded, and the first two are excluded for the same reason the DNS pack
    refuses to read `SERVFAIL` as absence.

    A HISTORICAL ROW IS NEVER FLIPPED BACK TO `DETECTED`.
    §8.2 lists `resolved -> detected` as how reappearance is recorded. This
    implements the reappearance without that edit, and deliberately: scan 12's row
    records that the issue was ABSENT at scan 12, which was true. Flipping it would
    make an immutable record assert something the scan did not observe, and
    `finding_instances.md` §20 exists to prevent exactly that.

    The reappearance is instead the new scan's row — `detected`, as a live finding —
    plus the `finding.reappeared` audit event §12 requires, plus
    `FindingHistory.reappeared`, which reads the series and can see both facts. The
    customer-visible outcome is identical; the history stays true.

    THE STEP 21 BRIEF'S EIGHT LIFECYCLE NAMES ALL EXIST — see `LIFECYCLE_ALIASES`.
    None of them needed a new enum member, and adding one would have contradicted
    §8.2's state machine, §5.4.2's definition of `is_open`, and §13, which places
    risk acceptance in Phase 3.

SECURITY CONSIDERATIONS
    * A transition is applied only after ownership has been resolved by the service.
      Nothing here loads a finding, so nothing here can load someone else's.
    * `verified_by_id` is not a foreign key to `users`, per `DATABASE_SCHEMA.md`
      §18: the attribution must survive the user being archived.
    * Every transition is logged with the previous and new status and the actor, as
      `finding_instances.md` §16 requires.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

import structlog

from app.models.enums import FindingStatus
from app.models.finding_instance import FindingInstance

logger = structlog.get_logger(__name__)

#: The four unresolved states — `findings.md` §5.4.2's `is_open=true`.
#:
#: DEFINED ONCE, SERVER-SIDE, for the reason §5.4 gives: "A client hardcoding four
#: status values would silently break the day a fifth open state is added."
OPEN_STATUSES: frozenset[FindingStatus] = frozenset(
    {
        FindingStatus.DETECTED,
        FindingStatus.ACKNOWLEDGED,
        FindingStatus.IN_PROGRESS,
        FindingStatus.VERIFICATION,
    }
)

#: §5.4.2's `is_open=false`.
CLOSED_STATUSES: frozenset[FindingStatus] = frozenset(
    {
        FindingStatus.RESOLVED,
        FindingStatus.CLOSED,
        FindingStatus.FALSE_POSITIVE,
    }
)


class FalsePositiveReason(StrEnum):
    """`findings.md` §9.3's reason codes.

    `ACCEPTED_RISK` is what the Step 21 brief calls "Risk Accepted". §13 Phase 3
    plans a dedicated lifecycle state for it; until then this reason records the
    same decision without a migration that would pre-empt §13's design.

    `INCORRECT_DETECTION` is the one that matters to engineering. §9.3: it "is a
    signal that should reach rule maintenance rather than disappearing into a
    status field" — the same code across many websites is a rule defect.
    """

    NOT_APPLICABLE = "not_applicable"
    COMPENSATING_CONTROL = "compensating_control"
    ACCEPTED_RISK = "accepted_risk"
    INCORRECT_DETECTION = "incorrect_detection"
    TEST_ENVIRONMENT = "test_environment"
    OTHER = "other"


#: Transitions A USER may request — `findings.md` §8.2, user-triggered rows only.
#:
#: THERE IS NO EDGE TO `RESOLVED`. See ARCHITECTURE DECISIONS. `VERIFICATION` is
#: reachable from `IN_PROGRESS` because §8.2's trigger for it is "verification scan
#: requested", which a user does — what they cannot do is declare its outcome.
USER_TRANSITIONS: dict[FindingStatus, frozenset[FindingStatus]] = {
    FindingStatus.DETECTED: frozenset(
        {
            FindingStatus.ACKNOWLEDGED,
            FindingStatus.IN_PROGRESS,
            FindingStatus.FALSE_POSITIVE,
        }
    ),
    FindingStatus.ACKNOWLEDGED: frozenset(
        {
            FindingStatus.IN_PROGRESS,
            FindingStatus.FALSE_POSITIVE,
        }
    ),
    FindingStatus.IN_PROGRESS: frozenset(
        {
            FindingStatus.VERIFICATION,
            FindingStatus.ACKNOWLEDGED,
            FindingStatus.FALSE_POSITIVE,
        }
    ),
    # A verification scan is in flight. The user may abandon the attempt; they may
    # not announce its result.
    FindingStatus.VERIFICATION: frozenset({FindingStatus.IN_PROGRESS}),
    # §8.2: `resolved -> closed`, "User, or automatically after a subsequent clean
    # scan". The brief calls `closed` "Archived".
    FindingStatus.RESOLVED: frozenset({FindingStatus.CLOSED}),
    # Terminal for a user. Nothing reopens a closed finding; a later detection
    # produces a NEW finding in a NEW scan.
    FindingStatus.CLOSED: frozenset(),
    # §8.2: `false_positive -> detected`, "User reverts".
    FindingStatus.FALSE_POSITIVE: frozenset({FindingStatus.DETECTED}),
}

#: Transitions AN OBSERVATION may cause. Reachable only from `FindingsEngine`.
#:
#: §8.2 lists only `verification -> resolved`. The other three open states are added
#: here, for the SCANNER ONLY, and the divergence is deliberate: §8.5's guarantee is
#: that a USER cannot self-declare a fix, and a scan that no longer observes the
#: issue is precisely the evidence §8.5 demands. §8.2's own `resolved -> closed` row
#: already contemplates a full scan acting on a lifecycle ("automatically after a
#: subsequent clean scan").
#:
#: Refusing to resolve from `detected` would mean a customer who never acknowledged
#: a finding, fixed it, and re-scanned still sees it as outstanding — which reports
#: risk that no longer exists, the mirror of the failure §8.5 guards against.
#:
#: `FALSE_POSITIVE` IS ABSENT, and that is not an oversight. A disputed detection
#: that stops being observed must stay disputed: resolving it would overwrite the
#: customer's assessment with ours and destroy the false-positive signal §9.3 exists
#: to collect.
SCANNER_TRANSITIONS: dict[FindingStatus, frozenset[FindingStatus]] = {
    FindingStatus.DETECTED: frozenset({FindingStatus.RESOLVED}),
    FindingStatus.ACKNOWLEDGED: frozenset({FindingStatus.RESOLVED}),
    FindingStatus.IN_PROGRESS: frozenset({FindingStatus.RESOLVED}),
    FindingStatus.VERIFICATION: frozenset({FindingStatus.RESOLVED}),
}

#: The Step 21 brief's eight lifecycle names, mapped onto what already exists.
#:
#: EVERY ONE IS REPRESENTABLE, which is why no enum member was added. Recorded here
#: rather than in prose because the mapping is the answer to "where did Reopened
#: go", and that question will be asked by someone reading this package, not
#: someone reading the roadmap.
LIFECYCLE_ALIASES: dict[str, str] = {
    "New": "status=detected with is_first_occurrence=true — the fingerprint has no "
    "earlier occurrence on this website",
    "Open": "any of OPEN_STATUSES — findings.md §5.4.2's is_open=true",
    "Verified": "status=verification while a verification scan re-checks the rule; "
    "verified_at and verified_by_id record a human review",
    "Resolved": "status=resolved, set only by the scanner observing absence",
    "Reopened": "a new detected row whose series has an earlier resolved occurrence; "
    "emits finding.reappeared. The historical row is not edited",
    "Ignored": "status=false_positive with reason not_applicable or "
    "incorrect_detection — findings.md §9.3",
    "Risk Accepted": "status=false_positive with reason accepted_risk. §13 Phase 3 "
    "plans a dedicated state",
    "Archived": "status=closed — findings.md §8.2's terminal state",
}


@dataclass(frozen=True, slots=True)
class TransitionOutcome:
    """What a transition did, for the caller's response and the audit event."""

    finding_id: UUID
    previous_status: FindingStatus
    status: FindingStatus
    changed: bool


def allowed_user_transitions(current: FindingStatus) -> list[str]:
    """The statuses a user may move to. Returned in `409` details — §8.7.

    The error "enumerates the permitted transitions and names the endpoint that
    achieves the intended outcome, so a developer can correct the call without
    reading this document."
    """
    return sorted(status.value for status in USER_TRANSITIONS.get(current, frozenset()))


def is_open(status: FindingStatus) -> bool:
    return status in OPEN_STATUSES


class FindingLifecycle:
    """Applies transitions. Stateless; every method takes the finding it acts on.

    It does not flush. The caller owns the transaction, because a scan's resolutions
    and its new findings must commit together — a scan that recorded resolutions and
    lost its findings would understate risk while looking entirely successful.
    """

    # ── The user path ─────────────────────────────────────────────────

    def user_transition(
        self,
        finding: FindingInstance,
        target: FindingStatus,
        *,
        actor_id: UUID,
        note: str | None = None,
    ) -> TransitionOutcome:
        """Move a finding at a user's request. Raises for a forbidden transition.

        The exceptions are API-facing and live in `app/exceptions/finding.py`;
        imported inside the method so this module stays importable by the scanner
        without pulling the HTTP error hierarchy into a Celery worker.
        """
        from app.exceptions.finding import (
            FindingAlreadyResolvedError,
            InvalidFindingTransitionError,
        )

        current = FindingStatus(finding.status)
        if current is target:
            # IDEMPOTENT, NOT AN ERROR. A double-clicked button, or a retried
            # request after a timeout, must not produce a 409 the user cannot act
            # on. Nothing is written and nothing is logged as a change.
            return TransitionOutcome(finding.id, current, current, changed=False)

        if current in (FindingStatus.RESOLVED, FindingStatus.CLOSED) and (
            target not in USER_TRANSITIONS.get(current, frozenset())
        ):
            # §8.7's distinct code, because the client's remedy differs: a resolved
            # finding is not awaiting action.
            raise FindingAlreadyResolvedError(finding.id, current.value)

        if target not in USER_TRANSITIONS.get(current, frozenset()):
            raise InvalidFindingTransitionError(
                finding.id,
                current=current.value,
                requested=target.value,
                allowed=allowed_user_transitions(current),
            )

        return self._apply(finding, target, actor_id=actor_id, note=note, by_scanner=False)

    def mark_false_positive(
        self,
        finding: FindingInstance,
        *,
        actor_id: UUID,
        reason: FalsePositiveReason,
        note: str,
    ) -> TransitionOutcome:
        """§9 — record a disputed detection.

        The NOTE IS MANDATORY at the schema level (§9.2 requires 10–1000
        characters). §9.3: "A false positive without an explanation is
        unreviewable."

        THE ORIGINATING SCAN'S SCORE IS NOT RECALCULATED. §9.5: `ADR-010` makes a
        completed scan immutable, and "recalculating a historical score would break
        every report already generated from that scan". Nothing here touches the
        scan session — which is what makes that true rather than promised.
        """
        from app.exceptions.finding import FindingAlreadyResolvedError

        current = FindingStatus(finding.status)
        if current in (FindingStatus.RESOLVED, FindingStatus.CLOSED):
            # §9.7 — a fixed finding cannot be disputed after the fact.
            raise FindingAlreadyResolvedError(finding.id, current.value)

        outcome = self._apply(
            finding,
            FindingStatus.FALSE_POSITIVE,
            actor_id=actor_id,
            # The reason is recorded WITH the note, in the one free-text column the
            # entity has. §9.3's structured reason has no column of its own, so
            # prefixing it keeps it machine-readable in an export without a
            # migration that would pre-empt §13's suppression design.
            note=f"[{reason.value}] {note}",
            by_scanner=False,
        )
        logger.info(
            # §12 — `finding.false_positive_marked`, with the reason. Aggregated
            # across the platform these records are the primary input to the false
            # positive rate `01_PRD.md` §18 tracks.
            "finding.false_positive_marked",
            finding_id=str(finding.id),
            rule_id=finding.rule_id,
            website_id=str(finding.website_id),
            reason=reason.value,
            actor_id=str(actor_id),
        )
        return outcome

    # ── The scanner path ──────────────────────────────────────────────

    def resolve_absent(
        self, finding: FindingInstance, *, scan_session_id: UUID
    ) -> TransitionOutcome | None:
        """A scan observed the site and did NOT find this issue.

        Returns None when the current status does not permit it — a false positive,
        or an already terminal finding. Silent rather than raising, because the
        reconciler walks a whole website's open findings and a status it may not
        move is an ordinary outcome, not an error.

        `verified_at` and `verified_by_scan_id` ARE NOT SET HERE. `verified_at`
        records a HUMAN review (`finding_instances.md` §4 Verification), while
        `resolved_at` records the scanner's conclusion. The model comment on
        `resolved_at` is explicit that the two are distinct, and collapsing them
        would let a report claim a person reviewed something no person saw.
        """
        current = FindingStatus(finding.status)
        if FindingStatus.RESOLVED not in SCANNER_TRANSITIONS.get(current, frozenset()):
            return None

        finding.status = FindingStatus.RESOLVED
        finding.resolved_at = datetime.now(UTC)
        logger.info(
            # §12 — `finding.resolved`.
            "finding.resolved",
            finding_id=str(finding.id),
            rule_id=finding.rule_id,
            website_id=str(finding.website_id),
            previous_status=current.value,
            resolved_by_scan_id=str(scan_session_id),
        )
        return TransitionOutcome(finding.id, current, FindingStatus.RESOLVED, changed=True)

    @staticmethod
    def record_reappearance(
        *, finding_id: UUID, rule_id: str, website_id: UUID, scan_session_id: UUID
    ) -> None:
        """§12's `finding.reappeared`, for a series with an earlier resolved row.

        NO STATE CHANGES. The new row is already `detected`; the historical resolved
        row keeps its own truth. See ARCHITECTURE DECISIONS for why editing it would
        be wrong.
        """
        logger.info(
            "finding.reappeared",
            finding_id=str(finding_id),
            rule_id=rule_id,
            website_id=str(website_id),
            scan_session_id=str(scan_session_id),
        )

    @staticmethod
    def record_created(candidate_rule_id: str, *, finding_id: UUID, scan_session_id: UUID) -> None:
        """§12's `finding.created`."""
        logger.info(
            "finding.created",
            finding_id=str(finding_id),
            rule_id=candidate_rule_id,
            scan_session_id=str(scan_session_id),
        )

    # ── Shared ────────────────────────────────────────────────────────

    def _apply(
        self,
        finding: FindingInstance,
        target: FindingStatus,
        *,
        actor_id: UUID | None,
        note: str | None,
        by_scanner: bool,
    ) -> TransitionOutcome:
        """Write the transition and its timestamps.

        THE ONLY FIELDS TOUCHED ARE LIFECYCLE FIELDS. §8.6: "lifecycle status is
        metadata about remediation, not part of the detection result. A finding's
        evidence records what the scanner saw; its status records what the
        organization did about it."
        """
        current = FindingStatus(finding.status)
        now = datetime.now(UTC)

        finding.status = target
        if note is not None:
            # The entity's one free-text lifecycle column. `findings.md` §3.1 calls
            # it `status_note` on the wire; `verification_notes` is the column
            # `finding_instances.md` §4 gives it. Same field, and the API maps it.
            finding.verification_notes = note[:1000]

        if target is FindingStatus.VERIFICATION and actor_id is not None:
            # A human asked for the re-check. §4 Verification: Verified By,
            # Verified At.
            finding.verified_at = now
            finding.verified_by_id = actor_id

        logger.info(
            "finding.status_changed",
            finding_id=str(finding.id),
            rule_id=finding.rule_id,
            previous_status=current.value,
            status=target.value,
            actor_id=None if actor_id is None else str(actor_id),
            by_scanner=by_scanner,
        )
        return TransitionOutcome(finding.id, current, target, changed=True)


__all__ = [
    "CLOSED_STATUSES",
    "LIFECYCLE_ALIASES",
    "OPEN_STATUSES",
    "SCANNER_TRANSITIONS",
    "USER_TRANSITIONS",
    "FalsePositiveReason",
    "FindingLifecycle",
    "TransitionOutcome",
    "allowed_user_transitions",
    "is_open",
]
