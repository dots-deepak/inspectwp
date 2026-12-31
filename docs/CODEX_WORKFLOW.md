# Codex execution harness and bounded loops

## Objective

Allow Codex to complete a single approved module autonomously: develop, verify, review, fix, retest and stop with evidence. Reduce repetitive manual prompts without permitting uncontrolled token use, scope expansion or unsafe actions.

The harness is deliberately lightweight: durable instructions, a plan, one current phase specification, a status record and real verification commands. It is not an additional running agent platform, cron, self-spawning process or database. Codex can follow this workflow in VS Code or its desktop/CLI interface; instructions are not an OS security boundary. Actual permissions and runtime limits still govern actions.

## 1. Lifecycle and state

```text
WAITING_FOR_AUTHORIZATION
  -> PLAN_ACTIVE_PHASE (check scope, prerequisites, expected evidence)
  -> IMPLEMENT_AND_TEST (small change)
  -> VERIFY (targeted tests + review)
       -> if failure and budget available: DIAGNOSE -> FIX -> RETEST
       -> if repeated stall/budget/risk: BLOCKED_NEEDS_INPUT
       -> if all criteria: REGRESSION + SELF_REVIEW
            -> if regressions: bounded FIX -> RETEST
            -> if green: READY_FOR_DEVELOPER_REVIEW
  -> DEVELOPER_APPROVED (only explicit approval)
  -> next phase WAITING_FOR_AUTHORIZATION
```

Only one phase is active at any time. Within grouped phases, finish/test a submodule before its sibling. Do not use background agents in parallel on overlapping files. No automatic progression after green tests.

## 2. Session procedure

1. **Orient:** read AGENTS.md and current status; inspect actual repository and relevant existing files/tests. Read only the project's document sections needed by this phase.
2. **Plan:** identify checklist IDs, permitted scope, prerequisites, minimal changes, exact acceptance criteria, tests, dependencies and budget. If missing phase spec, create a small one before implementation. For normal reversible scoped choices, proceed using defined defaults; ask only when decision gates are triggered.
3. **Build:** add failing test/fixture for behavior where practical; implement simplest passing path; include invalid, failure and ambiguous cases. Keep code changes narrow.
4. **Verify:** execute affected tests and inspect outputs. Validate API schema and actual endpoint behavior with HTTPX/FastAPI test clients or Swagger; mock external data. Inspect diffs for security, maintainability, duplication, unnecessary dependency and accuracy defects.
5. **Repair:** find root cause, correct minimal defect, rerun affected checks. Record failure signature, changed approach and measured result. Never repeat the same unsuccessful command/change without new evidence.
6. **Final gate:** run full relevant regression suite once, review patch and check every phase acceptance test. Update status and evidence. Stop; developer performs final manual review.
7. **Next:** after explicit developer acceptance, start the next named phase only. New thread optional; resume via compact phase record, not full chat replay.

## 3. Loop budgets and exit rules

Defaults chosen for this project: initial implementation + initial verification, then **maximum 3 corrective rounds**. Each round is one diagnosis, smallest change and targeted rerun; targeted regressions may be executed within the round. When a new distinct failure appears, it does not reset the budget. Stop early after 2 consecutive rounds showing the same unresolved failure or no measurable progress. Default planning budget: one concise phase plan; don't repeatedly rewrite it.

If execution time is measurable, use 45 minutes as a proposed per-session soft cap. If the host does not expose elapsed time/tokens, don't claim numerical usage or invent it; enforce the round limit, small tool outputs and phase boundary instead. The developer can authorize extra rounds or a revised phase. These are project policy defaults, not guaranteed native controls.

| Condition | Action |
|---|---|
| All acceptance criteria, security checks and regression tests pass | Record READY_FOR_DEVELOPER_REVIEW and stop immediately |
| Test fails, cause clear, in scope, rounds remain | Fix independently; rerun targeted tests |
| 2 consecutive rounds same failure / no improvement | Stop with diagnostics and best next decision |
| 3 correction rounds exhausted | Stop with honest blocked report; no budget reset |
| Missing dependency, data source, credential, permission or command | Diagnose safely once; ask if blocked or decision required |
| Dangerous behavior, SSRF gap, unsafe external scan, credential leak, security regression | Stop affected work immediately; isolate/rollback only authorized changes; escalate |
| Ambiguous/equivocal result with no approved rule | Use unknown if it is per-target uncertainty; ask if it materially changes product scope or check contract |
| New requirement/future module discovered | Log as follow-up; do not expand active phase |
| Developer cancels or changes direction | Stop safely, record state, preserve user changes |
| Tests skipped/unavailable or evidence insufficient | Never mark green; report blocked/partial |

## 4. When human input is actually necessary

No repeated confirmation for ordinary local edits, defect fixes, fixture/unit/integration tests or narrow internal refactoring of approved scope (within actual permissions).

Request approval **before**:
- changing MVP scope, module order where dependencies change, acceptance criteria or public API contract;
- adding an unapproved runtime or dev dependency, data feed, provider, paid service, database or new infrastructure;
- using a live site without verified authorization, obtaining credentials/API tokens, contacting external systems, handling real sensitive data;
- modifying security policy, relaxing checks, extending browser egress, opening risky ports or performing destructive operations;
- extensive refactoring of accepted modules, changing public semantics, broad file deletes, branch/commit/push/deploy actions;
- extending loop budget or handling unresolved critical ambiguity, data-license restriction, unavailable free data or environment permissions.

Ask a single focused question with current outcome, why it matters, 1–3 options and preferred choice. Continue independent safe tests/documentation if they don't rely on the answer. Do not ask just to choose between equivalent local variable names or formatting. When required system review appears, honor it; these docs cannot bypass it.

## 5. Harness records

`harness/STATUS.md` is a compact current state (phase, status, decisions, blocked item, next authorized action). Do not append verbose conversation history. Each phase file holds checklist IDs, preflight decisions, acceptance matrix, exact actual commands and results, fix-round count/failure signatures, relevant changed paths, risk/limitations and developer review step.

Template for each new phase:
```md
# Phase NN — Name
Status: WAITING_FOR_AUTHORIZATION
Prerequisites:
Scope / non-goals:
Required checklist IDs/subchecks:
Intended files:
Acceptance (case -> expected behavior -> test command):
Approved dependencies / permissions:
Loop budget: initial + 3 fixes; stop after 2 stalls
Evidence:
- Command:
- Actual exit code / pass-fail / meaningful result:
- Runtime / limits if measured:
Fix rounds:
- Round / root cause / patch / result:
Residual limitations / blockers:
Manual verification:
Developer decision: pending
```

State transitions are meaningful only when supported by real results. Never mark tests "pass" just by reading code. Evidence should be concise and reproducible. Persist only harmless synthetic fixture data; redact sensitive target data in documentation.

## 6. Token-efficient operation

- One module per prompt/thread; reuse shared typed core. Load only relevant docs and file ranges.
- Targeted tests first; full previous regression once per gate (plus targeted reruns when failures occur). Use concise test output and failure summaries rather than huge dumps.
- Avoid unnecessary tool calls, repeated documentation lookups, retries without a changed hypothesis, broad repo scans, multi-agent orchestration, redundant skills and premature future scaffolding.
- Keep instructions stable and small. Store a single source of truth for architecture, checklist, phase state and standards; do not duplicate them. Record only important decisions and observed failures; transfer to next phase in status.
- When uncertain on technical details, verify against official documentation and actual installed versions rather than hallucinating APIs.
- Choose reasoning/tool budget appropriate to risk: small deterministic checks need little context; safe fetch, browser isolation and version matching deserve deeper review. Do not claim exact token saving.

## 7. Ready-for-review report

Codex final output for a phase:
- Phase ID and state; what changed and checklist IDs covered.
- Files changed, added dependencies (or none), actual commands/results and fix rounds.
- Security, error cases and regression results; scope/coverage limitations.
- Exact manual validation steps and any unresolved decision.
- Next phase recommendation, explicitly NOT started.

Developer review: inspect diff, reproduce tests, try representative edge cases/Swagger for accepted scope, record accept or request repair. If accepted, update status and authorize next phase. If rejected, new scoped repair session with explicit budget and evidence.

## References

OpenAI's official guidance supports small milestone plans and verification records: https://developers.openai.com/blog/run-long-horizon-tasks-with-codex ; https://developers.openai.com/cookbook/examples/codex/workflow_review/readme . Proposed loop limits and gates above are project conventions, not a claim of automatic enforcement in every Codex version.
