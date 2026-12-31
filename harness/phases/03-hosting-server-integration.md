# Phase 03b — Hosting and server integration

**Status:** ACCEPTED_BY_DEVELOPER

**Prerequisite:** Phase 03 DNS/email/hosting hints accepted by the developer on 2026-12-31.

**Authorization:** Developer said “okay then go ahead” after reviewing the updated DNS response, authorizing the remaining hosting/server integration recorded in `harness/STATUS.md`.

## Scope

Complete `HOST-02` in the existing `POST /api/v1/audit/server` response by mapping already fetched response data. Do not add a second fetch, route, dependency or external data source.

- Report observed HTTP protocol.
- Report public `Server` banner and `X-Powered-By`/PHP version hints only when exposed; hidden values stay unknown.
- Report `Content-Encoding` as observed, identity, or not advertised. SafeFetch currently rejects non-identity encoded responses, so do not claim compressed/decoded-size measurements.
- Preserve existing header sanitization and banner confidence limits; a banner does not prove origin identity or installed PHP version.

## Acceptance

| Case | Expected behavior |
|---|---|
| Server, PHP and protocol headers present | HOST-02 includes only observed values and protocol; PHP and server banner hints are marked low confidence |
| Server/PHP headers absent | Their values are null/unknown; do not infer a server or PHP version |
| Content-Encoding absent or identity | Report not advertised or identity explicitly |
| Non-identity Content-Encoding | Existing SafeFetch rejects response before audit; no false HOST-02 success |
| Sensitive marker embedded in banner | Existing SafeFetch redaction remains effective |
| API request | One SafeFetch request; existing typed response plus HOST-02 finding |

## Intended files

- `backend/app/audits/server.py`
- `backend/tests/test_server_audit.py`
- `backend/tests/test_server_api.py`
- `harness/STATUS.md` and this phase evidence

## Dependencies and safety

No new dependencies. Tests use injected local fixtures only. No live target access.

## Verification

- Targeted: `.\\.venv\\Scripts\\python.exe -m unittest discover -s tests -p "test_server*.py" -v` from `backend/`.
- Full backend regression: `.\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v` from `backend/`.
- Also run `pip check`, compileall and OpenAPI route check; no new route is expected.
- Initial implementation plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## Evidence

- Targeted server suite: `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_server*.py" -v` -> exit 0, 9 passed.
- Full backend regression: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` -> exit 0, 66 passed.
- `pip check` -> no broken requirements; compileall -> exit 0; OpenAPI routes unchanged and include `/api/v1/audit/server`.
- No dependency added and no live target was queried. HOST-02 is returned from the existing server fetch response; absent server/PHP hints remain null and non-identity encoded responses remain rejected by SafeFetch.
- Changed files: `backend/app/audits/server.py`, server audit/API tests, `docs/AUDIT_CHECKLIST.md`, status and this phase file.
- Developer decision: Phase 03b accepted by ?Okay then Go Ahead? on 2026-12-31. Phase 04 CMS/WordPress detection authorized.

## Developer decision

- Phase 03b accepted by the developer on 2026-12-31; the older pending-review line above was stale.
