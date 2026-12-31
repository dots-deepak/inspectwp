# Phase 02 — Generic Security

**Status:** ACCEPTED

**Prerequisite:** Phase 00 and Phase 01 accepted by the developer on 2026-12-31.

**Authorization:** Developer said “Go Ahead with next module and mark this one as completed” on 2026-12-31.

## Goal

Add one static security audit endpoint reusing the existing SafeFetch result. Report TLS evidence, selected response security policies, safe cookie attributes, and mixed-content URL references present in the one fetched HTML document. All observations are passive and bounded. Never retry insecurely, probe guessed paths, or fetch referenced resources.

## Checklist coverage

- `SEC-01`: report observed requested/final scheme and redirect result; HTTPS availability is only claimed when the verified fetch actually reached HTTPS. No speculative alternate-scheme request.
- `SEC-02`: expose verified TLS protocol, cipher, certificate subject/issuer and validity when the safe transport provides verified peer data. A certificate verification failure remains a safe finding/error; never disable verification. Expiration/hostname details are reported only when available from verified certificate metadata.
- `SEC-03`: report only the negotiated TLS version/cipher available from the verified connection. No exhaustive cipher scan or protocol probing.
- `SEC-04`–`SEC-08`, `SEC-16`: inspect selected CSP, HSTS, frame/content-type, referrer/permissions, cross-origin isolation and CORS headers. Parse only bounded, relevant directives; use unknown for ambiguous syntax and avoid exploitability claims.
- `SEC-10`: parse static HTML references for HTTP script, stylesheet, iframe, and image URLs on HTTPS pages. Separate active and passive references; no claim that resources loaded or were blocked.
- `SEC-11`: report only safe Set-Cookie attribute observations (Secure, HttpOnly, SameSite, Domain, Path, expiry/max-age). Never retain or return cookie names or values.
- `SEC-09` is covered by Phase 01 `SRV-02/04`; reuse that observation rather than duplicate a finding. `SEC-12`–`SEC-15` are explicitly deferred to later WordPress/security phases.

## Scope and non-goals

- Add `POST /api/v1/audit/security`, typed request/response and pure analysis under `backend/app/audits/`.
- Reuse exactly one SafeFetch call for the main page. No DNS, browser, extra HTTP requests, active probes, plugin fingerprints, advisory data, or frontend.
- Keep the public result body-free. Do not persist target HTML or raw cookie/header values.
- Use standard-library HTML parsing unless an existing approved dependency is clearly necessary. Do not add dependencies.

## Acceptance criteria

| Area | Required result |
|---|---|
| API and common fetch | Typed result, stable finding IDs, safe errors; one fixture-controlled fetch; invalid input causes no resolver/transport call |
| TLS | Verified metadata only; HTTP is not applicable; certificate errors do not trigger insecure retries or expose exception details |
| Security headers | Selected repeated values handled safely; CSP/HSTS and policy headers reported with evidence and limitations; absent headers are findings with contextual severity, not proof of exploitation |
| Cookies | Attributes only; cookie name/value and raw Set-Cookie never appear in API output, logs, errors or stored models |
| Mixed content | Bounded references extracted from HTML using relevant element/attribute pairs; active and passive references distinguished; no secondary fetch |
| Safety/regression | HTML and header bounds honored; malformed input handled; all prior tests pass; synthetic fixtures only; no live target request during verification |

## Verification commands

From `backend/` use the existing `.venv` and built-in `unittest`:

- Targeted: `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_security*.py" -v` and `.\.venv\Scripts\python.exe -m unittest tests.test_direct_transport -v`.
- Full regression: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.
- `.\.venv\Scripts\python.exe -m pip check` and `.\.venv\Scripts\python.exe -m compileall -q app tests`.
- API contract tests use injected synthetic resolver/transport. No live target required.

**Repair budget:** initial verification plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## Evidence

- Targeted security tests: `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_security*.py" -v` -> exit 0, 8 passed.
- Targeted transport regression: `.\.venv\Scripts\python.exe -m unittest tests.test_direct_transport -v` -> exit 0, 9 passed.
- Full backend suite: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` -> exit 0, 46 passed.
- Environment/compile checks: `.\.venv\Scripts\python.exe -m pip check` -> no broken requirements; `.\.venv\Scripts\python.exe -m compileall -q app tests` -> exit 0.
- OpenAPI schema inspection: the app exposes `/health`, `/api/v1/audit/server`, and `/api/v1/audit/security`.
- Acceptance: one injected fetch per security request; verified TLS metadata and certificate failure mapping; certificate expiry warning; selected header checks; safe cookie attributes only; bounded active/passive mixed-content origins; CORS inconsistency signal; invalid targets rejected before resolution. No public target was contacted by tests; no dependencies added.
- Changed files: `backend/app/api/security.py`, `backend/app/audits/security.py`, `backend/app/core/safe_fetch.py`, `backend/app/main.py`, `backend/tests/test_security_api.py`, `backend/tests/test_security_audit.py`, `backend/tests/test_direct_transport.py`, `README.md`, `harness/STATUS.md`, and this phase record.
- Limitations: no alternate HTTP/HTTPS request; HTTP input that remains HTTP reports HTTPS availability unknown. Mixed-content analysis is static and reports HTTP origins without fetching them. Only the main page response and response cookies are observed. Browser-only checks and SEC-12–15 remain deferred. Certificate details appear only from verified TLS metadata.
- Fix rounds: 2 post-test review rounds. Round 1 refined response privacy, conservative HTTPS/CORS reporting, and certificate expiry handling. Round 2, prompted by the developer's endpoint response, changed SEC-07 to distinguish absent headers from malformed syntax. Targeted and full regression reruns passed after both rounds.
- Manual verification: developer supplied a second live endpoint response. It showed SEC-07 distinguishing the absent Referrer-Policy from the recognized Permissions-Policy, and the other findings matched the reported evidence. No independent live target request was made by the assistant.
- Developer decision: accepted on 2026-12-31; next phase authorized conditionally on the response review, which passed.
