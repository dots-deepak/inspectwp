# Phase 04 - CMS and WordPress detection

**Status:** ACCEPTED_BY_DEVELOPER
**Prerequisites:** Phase 00 through Phase 03b accepted by the developer on 2026-12-31.
**Authorization:** Developer said ?Okay then Go Ahead? after accepting the Phase 03b server endpoint response.

## Scope

Implement `POST /api/v1/audit/cms` using one bounded SafeFetch for the submitted page and, only when WordPress evidence is sufficient, at most three same-origin public GET checks for REST, XML-RPC and RSS/feed signals. Parse HTML with the Python standard library. Do not add dependencies, crawl the site, call external hosts, send write methods or expose raw HTML.

Required checklist coverage:
- `CMS-01`: detect WordPress and a small set of common CMSs from independently authored public signatures; expose evidence source, confidence and ambiguity. Unknown when evidence is insufficient.
- `WP-01`: WordPress detection and exposed core version hints from generator metadata; keep per-resource `ver` values separate because library versions are not reliable core-version evidence; detect conflicting generator hints.
- `WP-03`: bounded public REST API, XML-RPC and feed endpoint observations; no authentication or write attempts.
- `WP-04`: visible multisite, Gutenberg/block-editor and block-theme hints; unknown when not exposed.
- `WP-05`: bounded core-resource path categories and other visible WordPress hints; strip URL query/fragment and do not infer a full inventory.

`WP-02` release/support correlation is deferred to Phase 07 because it requires an approved current version source. `WP-06` reuses security findings from existing modules; do not duplicate probes here.

## Limits and decisions

- Maximum 4 total HTTP requests in the module: one submitted page plus three fixed same-origin WordPress endpoint checks, within the shared `ScanContext` budget.
- Secondary failures and response-size limits are reported per endpoint and make the module partial; they do not discard static page evidence. Oversized endpoint responses remain unknown.
- Endpoint availability is not a vulnerability claim. A blocked or ambiguous response is `unknown`, not absent.
- WordPress-only findings are `not_applicable` when a different CMS is positively identified and `unknown` when CMS identity is unknown.
- No public suffix, provider database, version status feed, database, login, plugin inventory, or browser execution.

## Intended files

- `backend/app/audits/cms.py`
- `backend/app/api/cms.py`
- `backend/app/main.py`
- `backend/tests/test_cms_audit.py`
- `backend/tests/test_cms_api.py`
- `README.md`, `docs/PROJECT_PLAN.md`, `harness/STATUS.md`, this file

## Acceptance

| Case | Expected result |
|---|---|
| WordPress generator or multiple WP paths | WordPress detected with explicit evidence; version only if a valid public hint exists |
| No CMS signatures | CMS and WordPress unknown; no unsupported ?not installed? claim |
| Non-WordPress CMS signatures | Identify only supported platform with matching public evidence; WP checks not applicable |
| Conflicting generator version hints | Report conflict and lower confidence; do not select one as confirmed; resource versions remain separate |
| WP static feature hints | Gutenberg/multisite/block theme only when corresponding public marker observed |
| WordPress endpoint checks | At most REST, XML-RPC and feed GET requests; record status/content-type class only, no bodies; 405 is method-limited and oversized responses are unknown |
| Secondary timeout/fetch failure | Keep static evidence, show endpoint failure and partial module status |
| Unsafe or invalid target | Reject before network calls through existing SafeFetch policy |
| Privacy and bounds | No raw HTML, query values, tokens, page text or uncapped resource paths in output |

## Verification

Use built-in `unittest` and injected fake fetcher/resolver/transport only. From `backend/` run targeted `test_cms*.py`, full backend regression, `pip check`, compileall, OpenAPI route check and diff review. No live target scan.

Initial implementation plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## Evidence

- Targeted CMS suite: `python -m unittest discover -s tests -p "test_cms*.py" -v` -> exit 0, 12 passed.
- Full backend regression: `python -m unittest discover -s tests -v` -> exit 0, 78 passed.
- `pip check` -> no broken requirements; compileall -> exit 0; OpenAPI includes `/api/v1/audit/cms`.
- No dependencies added. No live target queried. Up to four SafeFetch requests per positive WordPress finding; non-WordPress and unknown pages do not receive WordPress endpoint probes. WordPress resource versions are separate from core-version claims; oversized endpoint responses are explicitly unknown and method-limited XML-RPC is labeled accordingly.
- Changed files: CMS audit/API modules, app routing, CMS API/audit tests, README, project plan, phase status and this file. WP-02 and WP-06 remain deferred per phase scope.

## Developer decision

- Developer decision: Phase 04 accepted after the developer reviewed the corrected `/api/v1/audit/cms` response and said ?Go Ahead? on 2026-12-31. Phase 05 SEO authorized.
