# Phase 06 - Plugins, themes and builders

**Status:** READY_FOR_DEVELOPER_REVIEW - static theme detection submodule
**Prerequisites:** Phase 00 through Phase 05 accepted on 2026-12-31.
**Authorization:** Developer accepted HTML/content and said “create the next module.”

## Sequencing

Static plugin detection was accepted by the developer on 2026-12-31. Implement static theme detection now and stop for review. Builders remain queued until theme detection is accepted. The active submodule uses only the submitted page response and does not call other endpoints.

## Active submodule: static plugin detection

Implement `POST /api/v1/audit/plugins`, covering:
- `PLG-01`: detect unique WordPress plugin slugs from public `/wp-content/plugins/{slug}/` resource paths; report sanitized evidence type and occurrence count, without claiming a complete installed or active inventory.
- `PLG-02`: report strictly validated `ver` query values as low-confidence asset version hints; retain conflicting hints, do not label cache-busters as confirmed versions.
- `PLG-04`: total observed slugs and conservative categories for recognized public slugs; unknown slugs remain `unclassified`.
- `PLG-03`: explicitly `not_run`; directory metadata enrichment needs an approved provider/terms and is outside this static-only submodule. Do not make provider requests or invent metadata.

WordPress detection is based only on the page's public path evidence. No observed plugin paths means “no plugin evidence observed,” not “no plugins installed.” Non-HTML pages return unknown/not-applicable signals explicitly.

## Active submodule: static theme detection

Implement `POST /api/v1/audit/themes`, covering:
- `THM-01`: deduplicate public `/wp-content/themes/{slug}/` resource paths; distinguish a stylesheet-linked theme candidate from other observed theme paths. Report parent/child relationship as unknown unless directly evidenced; never claim an active theme solely from an asset path.
- `THM-02`: report validated `ver` query values as low-confidence theme asset hints. Directory metadata (canonical name, author, URL, latest version, and price) is `not_run` pending approval of a public metadata provider and terms.
- `THM-03`: report direct block/FSE markers when present. Absence of a marker remains unknown; do not infer a classic theme from no evidence.

No theme files or metadata are fetched. Theme detection uses the same single-page, bounded parsing approach as the plugin submodule.

## Bounds and safety

- One submitted page SafeFetch, with maximum 1,000,000 bytes parsed and maximum 512 resource references examined.
- No plugin asset downloads, slug enumeration, guessed paths, directory/API requests, browser execution, or site-wide crawl.
- Do not expose raw URLs, query strings, user data, page body or arbitrary HTML. Slugs must match a conservative lowercase directory-name grammar. Version values must match a bounded numeric version pattern.
- No new dependencies and no live target scans in tests.

## Intended files

- `backend/app/audits/plugins.py`
- `backend/app/api/plugins.py`
- `backend/app/audits/themes.py`
- `backend/app/api/themes.py`
- `backend/app/main.py`
- `backend/tests/test_plugins_audit.py`
- `backend/tests/test_plugins_api.py`
- `backend/tests/test_themes_audit.py`
- `backend/tests/test_themes_api.py`
- README, project plan, status and this phase file

## Acceptance

| Case | Expected behavior |
|---|---|
| Multiple references to one plugin | One deduplicated slug with occurrence count and public path evidence |
| Distinct observed plugin paths | Stable unique list and matching total/category counts |
| Strict version query hint | Report as low confidence with source; do not claim confirmed current version |
| Conflicting or token-like version query values | Preserve only safe version-shaped values; mark conflict or omit unsafe values |
| Unknown plugin slug | Retain observed slug as unclassified without guessing its purpose |
| No plugin path evidence | Explicit unknown; no claim that the target has no plugins |
| HTML/non-HTML and malformed page | Bounded parsing; non-HTML results remain unknown and parser errors are safe |
| Metadata provider not approved | PLG-03 is `not_run`; zero provider requests |
| Privacy/request bound | No raw URLs/query/body; one SafeFetch page request and no secondary requests |
| Unsafe target | Rejected before transport by existing SafeFetch policy |
| Multiple theme paths | Deduplicated observed slugs with stylesheet candidate and other-path evidence kept distinct |
| Theme version query hints | Safe-shaped `ver` values are low confidence and never presented as confirmed versions |
| Block/classic evidence | Direct block markers may produce a block hint; no marker means unknown, not classic |
| Theme metadata or parent/child relationship unavailable | Explicit `not_run`/unknown; no theme file or provider request |
| Theme request/privacy bounds | One submitted page SafeFetch resource; no asset or metadata requests; no raw URLs or query strings |

## Verification

From `backend/`: focused `test_plugins*.py`, full regression, `pip check`, compileall, OpenAPI route check, and whitespace/diff review. Built-in `unittest` fixtures only. Initial implementation plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## Evidence

- From `backend/`, focused plugin/API suite: `.venv/Scripts/python.exe -m unittest discover -s tests -p "test_plugins*.py" -v` -> exit 0, 7 passed.
- From `backend/`, full regression at plugin acceptance: `.venv/Scripts/python.exe -m unittest discover -s tests` -> exit 0, 103 passed.
- From `backend/`, `.venv/Scripts/python.exe -m pip check` -> no broken requirements; `.venv/Scripts/python.exe -m compileall -q app tests` -> exit 0; OpenAPI route check -> `True` for `/api/v1/audit/plugins`; whitespace scan -> clean.
- No new dependencies. No live site or plugin metadata provider was contacted. The endpoint makes one SafeFetch page request subject to its normal redirect cap; it performs no asset, plugin-path or directory-metadata requests.
- Static evidence covers public plugin paths, deduplication, bounded low-confidence version hints and conservative slug categories. PLG-03 directory metadata is `not_run` until a metadata provider and its terms are approved.
- Phase 05 HTML/content was accepted before this submodule began. Themes and builders remain queued until plugin detection is accepted.

## Developer decision

- Developer accepted static plugin detection and authorized the Phase 06 theme submodule on 2026-12-31.
- From `backend/`, focused theme/API suite: `.venv/Scripts/python.exe -m unittest discover -s tests -p "test_themes*.py" -v` -> exit 0, 6 passed.
- From `backend/`, full backend regression: `.venv/Scripts/python.exe -m unittest discover -s tests` -> exit 0, 109 passed.
- From `backend/`, `.venv/Scripts/python.exe -m pip check` -> no broken requirements; `.venv/Scripts/python.exe -m compileall -q app tests` -> exit 0; OpenAPI route check -> `True` for `/api/v1/audit/themes`; whitespace scan -> clean.
- No new dependencies. No live site or theme metadata provider was contacted. The endpoint performs one submitted page SafeFetch request subject to the existing redirect policy; it does not fetch theme assets or metadata.
- THM-01 public theme path observations, THM-02 low-confidence asset hints, and THM-03 direct block indicators are covered. Parent/child relationship and theme directory metadata remain unknown/not_run pending direct evidence and provider approval.
- Theme detection is ready for developer review. Do not begin builders until themes are accepted.
