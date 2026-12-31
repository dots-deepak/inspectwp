# Phase 00 — Common Scanner Core

**Status:** ACCEPTED

**Dependency:** None. First and only active implementation scope after developer approval.

## Goal

Build the smallest FastAPI foundation that proves safe bounded request processing and typed audit results. No WordPress, SEO, security report, DNS/email enrichment, browser, frontend or other audit module in this phase. Establish a safe local test harness before production/live scanning.

## Scope
- Verify installed Python and tooling; select one supported version and simple dependency declaration. FastAPI/Uvicorn are runtime dependencies; HTTPX is a development dependency for ASGI tests. Use built-in unittest. BeautifulSoup only if necessary for context parsing; otherwise add at relevant phase.
- Create minimal FastAPI app, /health route, shared typed result models, normalized target and per-scan context, configuration and safe error handling.
- Implement SafeFetch boundary and testable resolver/transport interfaces only as needed to guarantee approved destination, validated peer binding/controlled egress, bounded redirects, response byte limits, timeouts, cancellation and redaction.
- Use local synthetic fixture and injected test transport/resolver. No production SSRF bypass switch. If transport/egress cannot be proven safe, explicitly block live scanning and escalate; keep local tests working.
- Establish exact commands for setup, tests and local application smoke verification. Record actual outputs.

## Required checklist IDs
CORE-01, CORE-02, CORE-03. Cross-cutting safety requirements in ENGINEERING_STANDARDS.md section 3. Do not implement report modules yet.

## Phase 00 implementation decision
SafeFetch uses a small stdlib asyncio HTTP/1.1 transport so it can connect to an already validated IP literal, preserve TLS hostname verification, and compare the actual peer. It does not use HTTPX's default network transport, which would resolve the hostname during connection. HTTPX remains a development dependency for local ASGI contract tests. The transport requests identity encoding and rejects compressed responses; it does not attempt decompression.

## Acceptance criteria

| Case | Required result |
|---|---|
| Minimal app starts | /health returns typed non-sensitive health data |
| Valid public HTTP(S) URL fixture | Normalization succeeds; submitted/final redacted URL and observed outcome correct |
| Malformed URL, unsupported scheme, userinfo, unsafe ports | Rejected without network request |
| Internal/non-global or ambiguous IP, mixed DNS answers | Rejected, including IPv4-mapped IPv6 cases |
| Redirect to unsafe or out-of-scope destination | Blocked before request; redirect limit enforced |
| DNS rebinding/peer mismatch fixture | Unsafe connection refused; no unvalidated second resolution |
| Valid TLS connection fixture | Host verification, intended public peer and result represented correctly; invalid TLS not silently bypassed |
| Slow response, excessive redirects, oversized encoded/decoded body | Bounded failure/partial response, cleanup and reason |
| Cancelled fetch, connection errors | Predictable typed outcome, cleanup, no raw stack traces |
| Redaction and prompt-like target content | Credentials/tokens/raw cookie storage never logged or emitted; content treated as data |
| Concurrent/request budget limit | Excess requests refused or bounded; no uncontrolled retries |
| Contract tests | Stable schema, scan/module/finding statuses and safe error representation |
| Regression safety | All required deterministic tests pass; live scan disabled unless safety controls approved/proved |

## Implementation constraints
- Work only on this phase. No broad future directory scaffolding; no database, browser runtime, user authentication or real audit module.
- Keep runtime dependencies minimal. Use only local fixtures for initial tests. No real third-party requests required.
- Prefer a simple verified implementation over an unsafe quick fix. If robust safe transport requires another dependency or infrastructure, write a decision note and ask rather than guessing.

## Verification task
Run commands from `backend/`, e.g. `python -m unittest discover -s tests` (on Windows, `py -3.14 -m unittest discover -s tests` if no virtual environment is active) or, only if pytest is separately approved, `python -m pytest -q`. Establish and record the actual run command, e.g. `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` if that is the final module path. Use only local health smoke tests; API routes for audit modules will be added later.

**Repair budget:** initial verification plus at most three fix/retest rounds. Early stop after two consecutive stalled rounds. See docs/CODEX_WORKFLOW.md.

## Evidence (to fill only after execution)
- Environment setup: `py -3.14 --version` -> Python 3.14.6; `py -3.14 -m venv backend/.venv` -> success; from `backend/`, `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` -> success; `pip freeze` captured in `requirements-lock.txt`; reinstall from that lock -> success; `pip check` -> no broken requirements.
- Acceptance command (from `backend/`): `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` -> exit 0, 25 tests passed.
- Additional checks: `.\.venv\Scripts\python.exe -m compileall -q app tests` -> exit 0; local `uvicorn app.main:app --host 127.0.0.1 --port 8765` -> started; `GET http://127.0.0.1:8765/health` -> `{"status":"ok","service":"inspect-wp-backend","api_version":"1.0"}`; server shut down cleanly.
- Acceptance results: URL normalization and rejection cases pass; invalid input causes no resolver/transport calls; mixed DNS answers and unsafe redirects are blocked; redirects are same-origin and bounded; actual peer mismatch is refused before HTTP request; TLS context retains certificate and hostname verification; timeouts, cancellation, connection errors and size limits are bounded; requests and concurrency are budgeted; errors and displayed URLs omit query secrets; prompt-like fixture body is treated as opaque bytes; typed health and common result schemas are verified.
- Changed files: backend app/core, health app, 4 unittest modules, requirements files; root `.gitignore`; repository guidance, architecture and harness evidence. No new dependency beyond the already configured FastAPI, Uvicorn and HTTPX; HTTPX is now a development dependency. Frontend remains empty/reserved.
- Safety verification and limitations: all network behavior tests use synthetic resolver/transport or a mocked connector. No live target request was made. The direct transport dials a validated literal address and checks `peername`; TLS verification is on; automatic redirects and proxies are not used. Compressed responses are rejected rather than decoded. There is no audit route or live scan workflow in this phase. Browser egress and deployment controls remain future gates.
- Fix rounds: 2. Round 1 aligned the unsafe-redirect assertion with the stable generic safe error while retaining the pre-request block assertion, and replaced deprecated Starlette TestClient use with HTTPX ASGI transport. Round 2 suppressed source exception context for safe fetch errors and added a formatted-traceback redaction assertion. Final suite passed.
- Manual review: developer confirmed `/health` returned the expected response on 2026-12-31.
- Developer decision: accepted; developer said “Go Ahead” to authorize Phase 01 on 2026-12-31.

Phase 00 was accepted on 2026-12-31. Do not start Phase 02 until Phase 01 is accepted and explicitly authorized.
