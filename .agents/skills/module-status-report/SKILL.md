---
name: module-status-report
description: Report Inspect-WP progress when the user asks for status, a status report, progress, what is done, or what remains. Summarize major project phases in a current evidence-based table.
metadata:
  short-description: Show current module status
---

# Inspect-WP module status report

When the user asks for status, a report, progress, or what remains, give a read-only snapshot of all major project phases. Include backend modules and the later frontend and final QA phases from `docs/PROJECT_PLAN.md`.

## Sources and evidence

- Read `harness/STATUS.md` and every existing `harness/phases/*.md` phase record.
- Use `docs/PROJECT_PLAN.md` for the full major-phase list. Check repository paths and tests only when needed to distinguish documented plans from work that actually exists.
- Do not run tests, edit files, start a phase, or change approval state for a status request. Report test results recorded in phase evidence; label absent or stale evidence clearly.
- Treat the harness as the status source of truth. If its status conflicts with files or test evidence, mark the row `BLOCKED / STATUS CONFLICT` and say what needs reconciliation.

## Status labels

Use one clear label per major phase:

- `IN PROGRESS` — authorized active work is underway.
- `IMPLEMENTED / NOT TESTED` — implementation exists, required verification has not run or has no evidence.
- `TESTED / REVIEW PENDING` — required checks are recorded as passing, but developer acceptance is pending.
- `ACCEPTED / COMPLETE` — implementation, required verification, and explicit developer acceptance are recorded.
- `BLOCKED` — the phase record names a blocker, failing required gate, or unresolved critical decision.
- `PENDING` — work has not started or is waiting for its prerequisite/authorization.

Do not call a phase complete because code exists or tests pass alone. Keep `TESTED / REVIEW PENDING` distinct from `ACCEPTED / COMPLETE`. For partial or failed work, add a short reason after the label.

## Response format

Start with the current phase and its status. Then use a compact table with one row per major phase, not one row per test or small task:

| Phase / module | Status | Evidence or blocker | Next action |
|---|---|---|---|

Keep evidence concise: implementation state, recorded test result, review/acceptance state, or the specific blocker. Show pending future phases too, and mention prerequisites where they gate progress. End with the immediate developer action and name what can be tested now. Never imply approval or begin the next phase from a status request.
