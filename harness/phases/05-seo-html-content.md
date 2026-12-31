# Phase 05 - SEO and HTML/content

**Status:** READY_FOR_DEVELOPER_REVIEW - HTML/content sibling
**Prerequisites:** Phase 00 through Phase 04 accepted on 2026-12-31.
**Authorization:** Developer said ?Go Ahead? after Phase 04 CMS response review.

## Sequencing

SEO submodule accepted by the developer on 2026-12-31. Implement the static HTML/content sibling now and stop at its review gate. Both use the same existing SafeFetch boundary and standard-library parsing; no new dependencies.

## Active submodule: SEO

Implement `POST /api/v1/audit/seo`, covering:
- `SEO-01`: title and meta description values/lengths, duplicate tags on this page only.
- `SEO-02`: canonical URL parsing/validity and representation; meta robots directives. Resolve relative canonical links without fetching. Redact query and fragment.
- `SEO-03`: bounded same-origin `/robots.txt` request, availability and summarized directives.
- `SEO-04`: detect sitemap from robots directives, standard `/sitemap.xml`, or page link; fetch at most one same-origin sitemap and report basic valid XML, urlset/index type and counts. Do not fetch sitemap children or listed URLs.
- `SEO-05`: Open Graph and Twitter/X metadata presence, values and duplicate counts.
- `SEO-06`: JSON-LD script count, bounded parse, types and parse errors; no rich-result eligibility claim.
- `SEO-07`: page meta robots, response `X-Robots-Tag`, language and hreflang hints. Do not claim actual search indexing.
- `SEO-10` feed discoverability from page link metadata only. Feed availability was covered by Phase 04 where WordPress was positively detected; do not duplicate feed requests.

## Active submodule: HTML/content

Implement `POST /api/v1/audit/content`, covering:
- `HTML-01`: doctype, document language, charset and viewport hints.
- `HTML-02`: icon link discovery and one bounded same-origin favicon reachability/type check; do not fetch external icons or all candidates.
- `HTML-03`: bounded CSS/JavaScript references with same-origin/external counts. Do not expose resource URLs.
- `HTML-04`: static mixed-content references from the fetched HTML. Browser runtime warnings and console errors are explicitly `not_run`.
- `HTML-05`: HTML response byte count, content type, parser outcome, and bounded structural signals (doctype, duplicate IDs, unclosed parser stack as heuristic).
- `CONT-01`: heuristic visible-text word count and H1-H6 counts/order; ignore script, style, template, noscript and SVG contents.
- `CONT-02`: image count, valid declared dimensions and file-format extension hints only. Do not download images or claim transferred image sizes.
- `CONT-03`: missing/empty alt counts and detectable decorative images.
- `SEO-08`: heading hierarchy and alt signals from the same content parse.
- `SEO-09`: observed webmaster verification and analytics/tag-manager marker categories, favicon and feed availability. Never expose verification token values. Fetch one same-origin discovered feed only; provide a bounded XML/root-type validity summary. An undiscovered or cross-origin feed remains unchecked.

Maximum three requests: submitted page, one selected same-origin favicon, and one selected same-origin feed. Static parsing remains available when secondary resources fail. No browser use, no arbitrary resource fetching, and no raw HTML or text in output.

## Bounds and safety

- Maximum three total HTTP requests for this submodule: submitted page, one selected same-origin favicon, and one selected same-origin feed. No recursive or bulk resource fetch.
- Only SafeFetch; preserve existing URL validation, peer pinning, TLS and redirect limits. Secondary fetch failure leaves other findings and marks module partial.
- Cap sitemap bytes using existing SafeFetch cap; reject DTD/entity declarations before bounded XML parse. Bound extracted values and item counts.
- Never expose raw HTML, page text, resource URLs, verification tokens, query values, or uncapped attributes. Candidate icon/feed URLs are same-origin-only for fetch and sanitized in output.
- No live target scans in tests.

## Intended files

- `backend/app/audits/content.py`
- `backend/app/api/content.py`
- `backend/app/main.py`
- `backend/app/core/context.py` only to expose bounded request accounting accurately
- `backend/app/core/safe_fetch.py` only if needed to allowlist X-Robots-Tag
- `backend/tests/test_content_audit.py`
- `backend/tests/test_content_api.py`
- README, project plan, status and this phase file

## Acceptance

| Case | Expected behavior |
|---|---|
| Complete static HTML metadata | SEO-01/02/05/06/07 and feed-link evidence reflect only submitted page |
| Duplicate title/description/canonical/OG values | Duplicate counts shown; no site-wide claims |
| Missing or malformed metadata | Explicit unknown/missing/invalid state; no raw parse exception |
| Canonical with query/fragment | Relative URL resolved; query/fragment not exposed |
| Robots/sitemap available, absent, blocked, malformed or oversized | Stable status; one sitemap max; no recursive URL fetch |
| JSON-LD malformed, large, or DTD/entity payload | Safe bounded parse result; no external entity resolution or raw JSON output |
| Secondary fetch failure | Other findings retained and module marked partial |
| Unsafe target | Rejected before network calls by SafeFetch |
| Privacy/request bounds | No response body/raw page text/secrets; at most three SafeFetch requests |
| HTML metadata and content | Document signals, heading order/count, word heuristic and image alt/dimension summaries are stable on synthetic fixtures |
| Secondary resources | At most one same-origin icon and one same-origin feed; external candidates are not fetched; failure preserves static findings |
| Privacy and static limits | No page text/resource URLs/token values; browser runtime checks are not_run; image byte sizes are unknown |

## Verification

Built-in `unittest`, injected local fixtures only. From `backend/`: focused `test_content*.py`, full regression, `pip check`, compileall, and OpenAPI route check. Initial implementation plus at most 3 fix/retest rounds; stop after 2 consecutive stalls.

## SEO submodule evidence and developer decision

- Targeted SEO suite: `python -m unittest discover -s tests -p "test_seo*.py" -v` -> exit 0, 12 passed.
- Full backend regression: `python -m unittest discover -s tests -v` -> exit 0, 90 passed.
- `pip check` -> no broken requirements; compileall -> exit 0; OpenAPI includes `/api/v1/audit/seo`; `git diff --check` passed.
- No new dependencies. All tests use synthetic fixtures; no live target scan. Request count is capped at the submitted page, robots.txt and one same-origin sitemap. Sitemap child URLs are never fetched. Missing HTML meta descriptions produce a low-severity warning; unavailable non-HTML metadata stays unknown; JSON-LD absence is unknown with no severity; sitemap candidate truncation is explicit.
- Changed files: SEO audit/API modules, SafeFetch X-Robots-Tag allowlist, application routing, SEO audit/API tests, README, project plan, status and this phase spec.
- WP-02/WP-06 remain deferred from Phase 04; SEO-08/09 and HTML/content are queued for the sibling submodule.

## Developer decision

- Developer accepted the SEO submodule and explicitly authorized the next sequential module on 2026-12-31.

## HTML/content evidence

- From `backend/`, focused content/API suite: `.venv/Scripts/python.exe -m unittest discover -s tests -p "test_content*.py" -v` -> exit 0, 6 passed.
- From `backend/`, full regression: `.venv/Scripts/python.exe -m unittest discover -s tests` -> exit 0, 96 passed.
- From `backend/`, `.venv/Scripts/python.exe -m pip check` -> no broken requirements; `.venv/Scripts/python.exe -m compileall -q app tests` -> exit 0; OpenAPI route check -> `True` for `/api/v1/audit/content`.
- No new dependencies and no live-site requests. The endpoint is limited to three SafeFetch requests: page, one same-origin favicon, and one same-origin discovered feed. Runtime/browser diagnostics and image asset sizes remain explicitly unobserved.
- A zero-H1 page now receives a low-severity review warning and recommendation in `CONT-01`/`SEO-08`; missing image alt attributes also include a remediation suggestion. Empty alt remains a decorative candidate and is not automatically called an error.
- Changed for this sibling: content audit/API modules, request accounting property, application routing, content/API tests, README, project plan, status and this phase record.
- The HTML/content sibling is ready for developer review. Do not start Phase 06 until the developer accepts it.

## Developer decision

- Developer accepted the Phase 05 HTML/content sibling and authorized Phase 06 plugin detection on 2026-12-31.
