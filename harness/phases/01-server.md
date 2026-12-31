# Phase 01 — Server and Response Headers

**Status:** ACCEPTED

**Prerequisite:** Phase 00 accepted by the developer on 2026-12-31.

**Authorization:** Developer said “Go Ahead” on 2026-12-31 after confirming the Phase 00 `/health` response.

## Goal

Implement the first static server audit endpoint using the shared SafeFetch context. Report observable HTTP status, same-host redirects (including safe HTTP-to-HTTPS upgrades), selected response headers, protocol, response size/timing, limited server technology hints, and cache headers. No DNS enrichment, generic security findings, WordPress checks, browser work, or frontend.

## Required checklist IDs

- `SRV-01`: HTTP status and bounded same-host redirect chain; allow HTTP-to-HTTPS upgrades, block HTTPS downgrades and cross-host redirects.
- `SRV-02`: selected response headers, repeated values where allowed, cache headers, encoding, Server/X-Powered-By; omit cookies and sensitive values.
- `SRV-03`: final observed protocol, elapsed timing, and bounded response size. Compressed responses are currently rejected by SafeFetch; do not claim decoded size.
- `SRV-04`: only direct public response-header hints for server/PHP/CDN/reverse proxy/cache technology. Do not infer origin or claim a product from weak evidence.
- `SRV-06`: selected Cache-Control, ETag, Last-Modified, Age, and Vary hints. Report only what was observed; do not claim cache correctness.

`SRV-05` IP/hosting/region enrichment remains in Phase 03 because it requires DNS or enrichment evidence.

## Scope

- Add `POST /api/v1/audit/server` with a typed JSON URL request and typed server-module response.
- Use one `SafeFetcher` call/context and the existing URL, redirect, peer-binding, timeout, and response-size policy. Never fetch independently from the audit module.
- Add a pure server observation function under `backend/app/audits/` and a narrow API router under `backend/app/api/`.
- Preserve only bounded, relevant response-header observations. Drop `Set-Cookie`, authorization, and unrelated headers. Keep repeated non-framing values as separate values; reject ambiguous repeated framing/location headers.
- Return stable safe error codes without raw target URLs, exception details, cookies, or response body. Invalid input must not invoke DNS or transport.
- Tests use synthetic resolver and transport fixtures only. No public target request is required or allowed for phase verification.

## Acceptance criteria

| Case | Required result |
|---|---|
| Endpoint contract | Valid JSON returns typed schema with one server module and stable IDs; invalid request returns safe 4xx without echoing input |
| Status and redirects | Final status and bounded redacted chain are represented; same-host HTTP-to-HTTPS upgrade is followed; HTTPS downgrade, unsafe and cross-host redirects are blocked by SafeFetch |
| Header preservation | Allowlisted values are preserved, repeated safe values remain distinguishable, sensitive headers/values are omitted, header count/size remain bounded |
| Protocol and measurement | Report the protocol from the final HTTP response, response byte count, and measured elapsed milliseconds without inventing HTTP/2/3 or decoded size |
| Technology hints | Report only observed Server/X-Powered-By and explicit proxy/cache markers, with evidence and confidence limits; no origin inference |
| Cache hints | Report selected cache headers if present; absence is unknown/not observed, not a failure |
| Partial/fetch errors | Fetch failures map to stable safe module/API errors; no raw exception, target query, cookie, or HTML appears in output |
| Regression | All Phase 00 tests and Phase 01 deterministic tests pass; no live external fetch occurs |

## Verification

From `backend/`:

- Targeted Phase 01 tests: `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_server*.py" -v` and `.\.venv\Scripts\python.exe -m unittest tests.test_direct_transport -v`
- Full backend regression: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Dependency check: `.\.venv\Scripts\python.exe -m pip check`
- Local API smoke: start Uvicorn bound to `127.0.0.1`; call the endpoint with a test-injected fixture in automated tests. Do not send a real target URL.

**Repair budget:** initial verification plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## Evidence

- Targeted server audit/API tests (from `backend/`): `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_server*.py" -v` -> exit 0, 8 passed.
- Targeted response transport tests: `.\.venv\Scripts\python.exe -m unittest tests.test_direct_transport -v` -> exit 0, 9 passed.
- Full backend regression: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` -> exit 0, 38 passed.
- Additional checks: `.\.venv\Scripts\python.exe -m pip check` -> no broken requirements; `.\.venv\Scripts\python.exe -m compileall -q app tests` -> exit 0. Local Uvicorn on `127.0.0.1:8766` served `/health`; `/openapi.json` included `/api/v1/audit/server`; server shut down cleanly.
- Acceptance results: typed server endpoint returns SRV-01/02/03/04/06; preserves repeated allowlisted values; omits cookie/auth/location and redacts token-like header values; records final status, redacted same-host redirect chain, HTTP/1.x protocol, response bytes and elapsed time; follows same-host HTTP-to-HTTPS upgrades and blocks downgrade/cross-host redirects; optional technology/cache hints are unknown when absent; validation and fetch failures return safe errors; all endpoint tests inject fixture resolver/transport and avoid external requests.
- Changed files/dependencies: `backend/app/api/server.py`, `backend/app/audits/server.py`, SafeFetch response metadata/header filtering, app routing and exception handling, two server test modules, Phase 01 spec/evidence, README endpoint notes. No dependencies added.
- Safety and limitations: no live target URL was submitted. The endpoint's default SafeFetcher can make bounded read-only GETs to approved public HTTP(S) targets when invoked; it validates DNS answers, pins the connection to a public IP, verifies the peer, keeps TLS verification, rejects unsafe/cross-host or downgrade redirects, and filters response headers. Compressed responses are rejected. Only public response-header signals are reported; no origin/hosting inference. `SRV-05` remains for Phase 03.
- Fix rounds: 2. Round 1 fixed a sanitizer class-method reference found by targeted API tests. Round 2 added the SRV-01 same-host HTTP-to-HTTPS upgrade behavior after checklist review and tests for upgrade/downgrade. Targeted and full suites pass.
- Manual review: developer supplied a successful live `/api/v1/audit/server` response and confirmed “mark this one as completed” on 2026-12-31. Response contained completed SRV-01/02/03/04/06 findings; absent cache hints were unknown as designed. No independent live target validation was performed by the assistant.
- Developer decision: accepted on 2026-12-31; next phase explicitly authorized.

Phase 01 is accepted and complete. Phase 02 was authorized explicitly and is tracked in `harness/phases/02-security.md`.
