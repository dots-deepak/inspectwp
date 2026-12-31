# Phase 03 — DNS, Email and Hosting Enrichment

**Status:** ACCEPTED_BY_DEVELOPER

**Prerequisite:** Phase 00, Phase 01 and Phase 02 accepted by the developer on 2026-12-31.

**Authorization:** Developer said the corrected Phase 02 response was correct and “Go Ahead” on 2026-12-31, approving `dnspython==2.9.2` and Phase 03 work.

## Goal and sequencing

Extend the bounded DNS endpoint to report all checklist-required DNS and email authentication evidence plus DNS-derived hosting hints. Reuse the approved resolver dependency. Keep server response details in the existing server endpoint; do not add another HTTP fetch here.

## DNS submodule scope

- Add `POST /api/v1/audit/dns` and a typed DNS module response using the existing scan/result conventions.
- `DNS-01`: bounded A/AAAA answers, CNAME chain and TTL observations, with explicit query name and answer source.
- `DNS-02`: bounded NS, SOA, MX and TXT observations for the exact normalized target hostname, plus explicitly selected email-domain evidence where supplied. Do not silently infer a registrable/root domain.
- `DNS-03`: PTR lookups only for the public A/AAAA addresses observed by this scan; no arbitrary IP input or reverse-range enumeration.
- `DNS-04`: basic A/AAAA/CNAME consistency and explicit negative, timeout and malformed-answer results.
- Resolver: use the machine-configured recursive DNS resolver. Bound query count, total duration and answer count. Never use zone transfers, brute force names, public DoH providers or private-network target queries.
- Add SPF (`MAIL-01`), DMARC (`MAIL-02`), selector-gated DKIM (`MAIL-03`) and MX (`MAIL-04`) findings at the selected mail domain. TXT content remains summarized/redacted. A caller may provide an optional validated `email_domain` parent and `dkim_selector`; never guess a selector.
- Use the exact target host as the default mail domain and report that scope. An explicit validated parent `email_domain` can override it. No public-suffix inference is performed.
- Add low-confidence DNS-derived hosting hints from public CNAME, NS and PTR names. Do not infer country/region or origin hosting. HOST-02 remains available from `POST /api/v1/audit/server`.
- Automated tests must use injected synthetic DNS resolver answers; do not query public DNS during verification.

## Deferred sibling submodules

- `HOST-02`: keep server/protocol evidence in the existing server endpoint; do not perform a second HTTP fetch from the DNS route.

## Dependency decision

Python's standard library resolver supplies address lookups but does not expose the requested DNS record types and TTLs in a portable way. The proposed smallest runtime dependency is `dnspython==2.9.2`, using its asynchronous resolver and the system-configured nameserver. Its default install has no third-party dependencies, its PyPI license expression is ISC, and its package metadata lists Python 3.14 support. No package has been installed and no dependency files have been changed.

The developer approved the runtime pin and lockfile update on 2026-12-31. `dnspython==2.9.2` is pinned in `backend/requirements.txt` and the lockfile matches the installed environment. No additional dependency is planned.

## Acceptance gates after dependency approval

| Area | Required result |
|---|---|
| Safe DNS adapter | Async, system resolver configuration, bounded types/answers/time, sanitized stable errors; no external tests |
| DNS records | Preserve observed TTL and query name; distinguish answer, no-answer, NXDOMAIN, timeout and malformed responses |
| PTR and consistency | Reverse only observed globally routable answer IPs; deterministic consistency notes; no scanning or expansion |
| API and privacy | Typed module response, stable DNS IDs, no raw exceptions or unrelated client data; no live target request in tests |
| Regression | All prior backend suites pass; `pip check`, compile, OpenAPI route check pass |

## Verification

From `backend/`, use the existing `.venv` and built-in `unittest`:

- Targeted DNS tests: `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_dns*.py" -v`.
- Full backend regression: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.
- Dependency check: `.\.venv\Scripts\python.exe -m pip check`.
- Compile and OpenAPI route checks.

Initial implementation plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## Evidence

- Dependency approval: accepted; `dnspython==2.9.2`, installed in `backend/.venv`, and `backend/requirements-lock.txt` regenerated from `pip freeze`.
- Targeted DNS suite: `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_dns*.py" -v` -> exit 0, 19 passed.
- Full backend regression: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` -> exit 0, 65 passed.
- Additional checks: `.\.venv\Scripts\python.exe -m pip check` -> no broken requirements; compileall -> exit 0; OpenAPI lists `/api/v1/audit/dns`; existing dependency lock unchanged.
- Acceptance: bounded A/AAAA/CNAME, NS/SOA/MX/TXT, DMARC, optional DKIM and public-address PTR queries; TTLs retained; query/answer/CNAME/PTR caps represented; TXT values and non-public address values redacted; stable negative and resolver failure states; email domain constrained to target or parent; invalid inputs rejected before DNS queries. SPF, DMARC, DKIM, MX and DNS-derived HOST-01 findings included. All tests inject synthetic resolver data; no live DNS lookup was made during tests.
- Changed files: DNS resolver/audit/API modules, app routing, DNS tests, requirements and lock files, README, project API route list, harness status, and this phase file.
- Dependency: one runtime dependency, `dnspython==2.9.2`; its default install added no other package. No other dependencies/services.
- Expanded endpoint: `MAIL-01` SPF presence/basic syntax/multiple-record checks and all-mechanism strength; `MAIL-02` DMARC presence/policy/basic tag checks with p=none flagged as monitor-only; `MAIL-03` optional selector-gated DKIM presence; `MAIL-04` MX presence/format; `HOST-01` low-confidence CNAME/NS/PTR names. Raw TXT remains redacted and safe underscore-prefixed TXT owners are visible. Region and origin hosting remain unknown.
- Tests use only synthetic resolver answers. No live target was queried during verification.
- Current submodule state: DNS, email and DNS-derived hosting hints are implemented and ready for developer review.
- Developer decision: Phase 03 accepted by ?yes? on the updated DNS response and ?okay then go ahead? on 2026-12-31. Phase 03b hosting/server integration authorized.
