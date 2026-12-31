# Project plan — Inspect WP MVP

## 1. Goal

Deliver a fast, evidence-led, independent external audit of an entered website URL, with special support for WordPress. Cover the important publicly documented technical checks of the reference service while keeping the runtime and engineering workflow small. The audit must be useful for developers, maintenance, presales and website reviews without requiring a plugin or account.

Success: enter a public URL, run bounded read-only checks, and return a structured report with observed evidence, confidence, limitations and prioritized remediation. Non-WordPress sites still receive applicable generic checks.

## 2. Scope lock

**Included:** one submitted page plus a small, allowlisted set of same-site technical resources; final URL/HTTP status and headers, hosting/DNS/email, TLS/security, CMS/WordPress fingerprints, SEO/sitemap/feed, HTML/content, plugin/theme/builder fingerprints and metadata, version/advisory correlation, privacy/cookies/third-party tools, basic performance, bounded browser-assisted diagnostics and automated accessibility signals. See the master checklist for specifics. Public standalone checkers in the reference product are mapped into these modules, not separate UIs.

**Not included:** paid services, user accounts, persistent scan records, database, queues, subscriptions, exports requiring server-side persistence, public share-link history, scheduled scans, background job system, recurring monitoring, bulk/full-site crawling, login-protected audit, active pentesting, exploit verification, internal WordPress plugin, security remediation automation, AI-generated audit decisions or separate microservices. No competitor design/assets/code reproduction.

**Future, only after MVP validation:** optional authorized WordPress plugin for site-side inventory and configuration/health data using authenticated, scoped, read-only communication; deeper audits, persistent reports/monitoring, accounts, comparisons and optional AI explanations. Not part of any MVP phase.

## 3. Technology and dependency budget

| Layer | Choice | When |
|---|---|---|
| Language | Python 3.14.6 selected from the installed environment; pinned in `backend/.python-version` | 00 setup |
| API | FastAPI, Pydantic via FastAPI, Uvicorn | 00 |
| Fetch | SafeFetch over stdlib asyncio direct transport bound to validated IPs; do not rely on a default HTTP client resolver or proxy | 00 |
| HTML | BeautifulSoup4 using built-in HTML parser initially | When parsing required |
| Native utilities | asyncio, socket, ssl, ipaddress, urllib.parse, collections, json, hashlib, logging, time, pathlib, unittest, typing | As needed |
| DNS | dnspython | DNS/email only |
| Browser | Playwright + one Chromium browser, separate bounded worker process/context | Browser phase only |
| Accessibility | Pinned, license-reviewed local axe-core script, only if automated checks need it | Accessibility/browser phase, approval required |
| Dev test | Built-in `unittest`; HTTPX ASGI transport for local API tests; no pytest dependency | 00 |
| Frontend | Server-served HTML, locally built Tailwind CSS and minimal vanilla JS; Lucide icons if required | Last phase |

No production React/Next.js, Node server, task broker, ORM, Redis, paid vulnerability/SEO API, or LLM. Node CLI may be needed solely to build Tailwind once frontend is approved. Pin direct and reproducible transitive versions, review licenses, avoid duplicative libs. Approved dependencies are not automatically installed; package installation/access remains subject to environment permissions. If a required feature cannot be implemented safely with the chosen stack, propose the smallest justified dependency before adding it. Free software does not guarantee free hosting, network usage or commercial-data licensing.

## 4. Architecture

```text
HTML/Tailwind + minimal JS (last phase)
            |
       FastAPI router
            |
  Scan coordinator / per-request budget
            |
   Validated ScanContext (shared data)
       |              |               |
    SafeFetch      DNS adapter    Browser adapter
  HTTP/TLS/HTML    (on demand)    (on demand, isolated)
       |              |               |
       +----- independent audit functions -----+
             immutable observations in / findings out
       server, security, dns/email, cms/wp, seo,
       content, plugins/themes, vulnerabilities, privacy,
       tools, performance, accessibility
            |
       Typed JSON report / UI rendering
```

Modules accept a shared context and typed dependency output where needed; they do not call each other's REST endpoints or fetch independently. Fetch the main document once per scan; memoize bounded resources only for the life of that scan. Parse HTML once when useful. Browser-loaded observations are a distinct snapshot with timestamp/source and may differ from static observations; never silently merge contradictory results.

### Dependency graph

- All modules depend on Core. Server/headers, generic security, CMS, SEO, HTML/content and basic performance are otherwise independent.
- DNS/email enriches hosting observations; security can reuse DNS without depending on the DNS report.
- CMS fingerprints inform WordPress categorization. WordPress, plugins and themes reuse one set of public fingerprints. Non-WP status can be unknown; never hide applicable checks merely on weak detection.
- Vulnerability matching consumes observed component and version evidence from WordPress, plugin and theme modules; generic TLS/header security is not blocked by those modules.
- GDPR/privacy, runtime third-party tools, screenshots, console and accessibility reuse a single isolated browser session when requested/required. Static checks operate without it.
- Coordinator combines all independent modules after their own gates; a failed optional module produces a partial result, not total scan failure.

## 5. Repository layout

Create only files needed for the active phase; this is a roadmap, not a scaffold instruction.

```text
Inspect-WP/
  AGENTS.md
  README.md
  .gitignore
  docs/
  harness/
    STATUS.md
    phases/
  backend/
    .python-version
    requirements.txt       # direct backend runtime dependencies
    requirements-dev.txt   # local test dependencies layered on runtime pins
    requirements-lock.txt  # resolved pinned backend development environment
    app/                # created as backend phases authorize code
      main.py
      core/
      audits/
      api/              # routers only as needed
      data/             # only approved small datasets
    tests/
      fixtures/
      unit/
      integration/
  frontend/             # reserved; untouched until backend is complete and validated
```

Use one Git repository rooted at `Inspect-WP/`; do not initialize nested repositories. Python source, backend dependencies, fixtures and tests live under `backend/`. Frontend development and tooling wait until backend modules are complete and validated. Keep project documentation and harness records at the root. Small data tables (JSON fingerprint rules or advisory snapshots if licensed) may live in `backend/app/data/`. Do not commit large mirrored datasets, scan responses, proprietary signatures, screenshots or client URLs. A local immutable advisory index is not a scan-result database, but it requires approved license, size and update policy.

## 6. Public API design

Independent routes enable Swagger/Postman tests. JSON POST body avoids putting arbitrary target URLs in loggable query strings. No separate process per route.

- `GET /health`: readiness/basic version, no target fetch.
- `POST /api/v1/audit/server`
- `POST /api/v1/audit/security`
- `POST /api/v1/audit/dns` (Phase 03 DNS, SPF, DMARC, selector-gated DKIM, MX and DNS-derived hosting hints).
- `POST /api/v1/audit/cms` (Phase 04); a dedicated `/wordpress` alias is not implemented in this phase.
- `POST /api/v1/audit/seo` and `POST /api/v1/audit/content` (Phase 05, implemented and reviewed sequentially).
- `POST /api/v1/audit/plugins` and `/themes` (Phase 06 static path detection); builders and `/vulnerabilities` remain later Phase 06/07 submodules
- `POST /api/v1/audit/privacy`, `/tools`, `/performance`, `/accessibility`
- `POST /api/v1/audit`: final selected/all applicable modules, one per-request context, partial errors supported.

Example request: `{"url":"https://example.com/","modules":["server","security"],"mode":"static"}`. For one-module endpoints omit modules; unsupported flags fail validation. The precise mode policy is approved in browser phase. Static mode explicitly reports browser-only checks as not_run or unknown, not as successes. Full audit must run browser-required checks if safe/available; if not, disclose the limitation.

Do not expose raw HTML, raw browser storage or secrets. Shared result contract in ENGINEERING_STANDARDS.md. Apply CORS only if genuinely needed; frontend and backend same-origin by default.

## 7. Sequential build order and review gates

Each phase starts only after its prerequisite phase has passed and developer approval is recorded. A grouped phase shares observations, but complete its listed submodules one by one. The developer may approve reordering independent phases if no dependency is violated.

| Phase | Scope and prerequisites | Exit evidence |
|---|---|---|
| 00 | Common core: minimal app, safe fetch, normalized URL, limits, contracts, deterministic fixture harness. No audit module yet. | Health response, URL/SSRF/redirect/limits regression matrix, explicit safe network design, tests. |
| 01 | Server + response headers; core only | Header preservation/redaction, redirects/status, observed protocol/size/latency, partial errors; endpoint tests. |
| 02 | Generic security; core/server observations | TLS (verified, invalid, unavailable), relevant header rules, mixed content static, cookies headers; no unsafe target probes. |
| 03 | DNS then email/hosting enrichment | A/AAAA/CNAME/MX/NS/TXT/SOA/PTR, SPF/DMARC and DKIM when selector known; DNS failure tests. |
| 04 | CMS then WordPress detection | Positive, negative and ambiguous fingerprints, version confidence, public feature detection; non-WP results. |
| 05 | SEO then HTML/content | Title/meta/canonical/indexability/schema/sitemap/feed/OG and page structure/media; malformed fixture coverage. |
| 06 | Plugins then themes and builders | Explicit evidence, dedupe, uncertain versions, metadata, no hidden-inventory claims; fixture accuracy checks. |
| 07 | Vulnerability correlation + WP security signals | License/free data gate, fresh/expired data behavior, exact version ranges, unknown versions, passive exposure checks on authorized fixtures. |
| 08 | Browser capture then privacy/tools, runtime HTML/performance | Isolated egress + resource budget tests first; consent-untouched cookies/storage keys, third-party requests, runtime errors and screenshot; static fallback. |
| 09 | Accessibility + performance completion | Automated rule results and sample failures; no compliance claim, observed timing/protocol caveats. Reuse capture. |
| 10 | Combined API / benchmark coverage gate | All modules integrated, duplicate-fetch checks, partial failures, contract consistency, safety regression, documented comparator coverage. |
| 11 | Frontend only: URL form, progress/partial result, report sections | Responsive, accessible, security-safe rendering with errors/loading/unknowns; test representative JSON and browser UI. |
| 12 | Final QA and optional deployment readiness | Complete approved checklist, bounded load tests, redaction, dependency and licensing review, developer acceptance and deployment separately authorized. |

**Before a new phase:** produce a small phase spec with check IDs, prerequisites, intended files, pass/fail fixtures, commands, budget and exit conditions. Do not write implementation for later phases.

## 8. Performance, abuse and cost budgets

Proposed conservative defaults for initial local testing, to be measured and tuned in current-phase scope:

- One application process; in-memory counters only, no persistent state.
- HTTP connect timeout 5s, per-request timeout 10s; total static scan budget 30s; browser phase bounded to additional 30s or less; report partial results on budget exhaustion.
- Max 5 redirect hops, 20 bounded HTTP fetches per submitted page excluding browser subresources; max 2 MiB decoded body per HTML/technical resource (sitemap cap/truncation explicitly reported), cap compressed and decoded bytes.
- Max 4 concurrent outbound operations per scan; max 2 scans per process initially. Browser one isolated context at a time, separate request/byte/time ceilings; refuse oversize/unsupported content and cancel cleanup.
- Rate limit per requester and target origin; no blind retry storms; single retry for transient safe idempotent requests only within budget.
- Use actual p50/p95 duration and peak memory on representative fixtures; define deployment-specific thresholds before release, not invented speed or scalability claims.
- No paid network service needed by default; if external enrichment cannot be obtained freely under permitted usage and terms, fail transparently and seek approval for an alternative.

## 9. Coverage / data decisions

Reference public report guide lists WordPress, Security, GDPR, SEO, Tools, HTML, Content, Headers, DNS, Email, Performance, Hosting, and Misc. The master checklist maps these and published standalone checkers to modules. No hidden comparator fields are assumed.

Before claiming coverage, compare a few representative developer-owned/authorized sites against the reference product's public report, record field-by-field differences, and classify as implemented, not applicable, unknown due to external visibility, or missing. Use public documentation and independently authored detectors; no reverse engineering of restricted implementation or copying an interface. Add documented missing required checks within an approved phase, not stealth scope expansion.

Plugin/theme latest metadata may use WordPress.org public data under its terms; third-party premium/custom metadata may be unavailable. Wordfence Intelligence advertises free personal/commercial vulnerability access; verify current account/key requirements, rate limit, data license, attribution and redistribution before adopting. Use a provider adapter and mocked data in tests, never promise all-source vulnerability coverage. If no approved source is available, label unavailable and require a developer decision for release coverage. Hosting geolocation/CDN and HTTP/3 detection need bounded, verified evidence; do not guess origin hosting or protocol. Resolve data-source limitations without paid services or excessive scraping.

## 10. Design and reporting principles

Responsive, clean, minimal professional original UI; white/warm-neutral surface, Inter or system sans, neutral text, modest accent selected at frontend phase. No sign-in wall or persistent dashboard for MVP. One URL form, clear scan state, grouped results with status/severity/evidence, concise remediation and limitations. Score only if a transparent rule is approved; do not imply unknown/skipped checks passed. Print/browser save may be supported without a backend PDF service if explicitly desired; persistent reports remain out of scope.

## Sources and scope basis (checked 30 Dec 2026)

- Reference homepage: https://inspectwp.com/en
- Public report categories: https://inspectwp.com/en/help/understanding-your-first-report
- Technical security signals: https://inspectwp.com/en/wordpress-security-checker
- Privacy: https://inspectwp.com/en/gdpr-check
- Header coverage: https://inspectwp.com/en/http-security-header-checker
- DNS: https://inspectwp.com/en/dns-records-checker
- Hosting: https://inspectwp.com/en/hosting-check
- Plugin metadata: https://inspectwp.com/en/wordpress-plugin-detector
- Browser cookie checks: https://inspectwp.com/en/cookie-checker
- Builder signals: https://inspectwp.com/en/wordpress-page-builder-detector
- Automated accessibility: https://inspectwp.com/en/accessibility-checker
- Candidate vulnerability source: https://www.wordfence.com/threat-intel/vulnerabilities/
- SSRF defensive reference: https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html

All technical limits, phase estimates and implementation choices are proposed engineering defaults, not claims about the reference product's internals.
