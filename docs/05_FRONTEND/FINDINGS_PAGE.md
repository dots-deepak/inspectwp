# InspectWP - Findings Page

**Project:** InspectWP  
**Document:** Findings Screen  
**Routes:** `/findings`, `/findings/[findingId]`, `/websites/[websiteId]/findings`, `/scans/[scanId]/findings`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the findings screen — where a user reads what the scanner found, understands why it matters, and works through fixing it.

This is the screen the product exists for. `../00_OVERVIEW/00_PROJECT_VISION.md` §1 describes InspectWP as a Security Advisor rather than a Security Scanner, and §4 requires every detected issue to include what was detected, why it matters, the potential impact, a recommended fix, hosting-specific instructions, verification steps, and references. All of that is delivered here.

It is also the screen most constrained by the API contract. Findings carry no guidance prose (`../04_API/findings.md` §3.3), resolution is unreachable without a Verification Scan (§8.5), and guidance must be shown at the version recorded on the finding rather than the current one (§7.4). Each of those constraints exists to protect something the product depends on, and each shows up in this interface as something present or deliberately absent.

---

# 2. Scope

## In Scope

- Layout across the three entry routes
- Filters, search, and sorting
- The findings list and severity presentation
- The evidence panel
- The Knowledge Base guidance drawer
- AI explanation
- Lifecycle actions and false positives
- Verification
- Bulk actions
- Empty states

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Table mechanics | `TABLES.md` |
| Website context and tabs | `WEBSITE_PAGE.md` |
| Severity tokens | `DESIGN_SYSTEM.md` §4.2, §10 |
| Form behaviour | `FORMS.md` |
| Knowledge Base browsing | `../04_API/knowledge_base.md` |
| AI generation | `../06_AI/` |

---

# 3. Entry Routes and Scope Defaults

| Route | Scope | History Toggle |
|-------|-------|:--------------:|
| `/findings` | Latest completed scan of every website | ✔ |
| `/websites/[id]/findings` | Latest completed scan of one website | ✔ |
| `/scans/[id]/findings` | That scan only | ✖ |
| `/findings/[id]` | One finding | — |

## 3.1 The Default Is the Latest Scan

`../04_API/findings.md` §5.6 defaults website- and project-scoped queries to the latest completed scan, and requires `include_history=true` for anything more.

The reason is stated plainly in that document and worth repeating: a website scanned 26 times has produced hundreds of Finding Instances, most of them historical records of resolved issues. Returning all of them by default would present long-fixed problems as current — the single most misleading thing this API could do, and by extension this screen.

```
[ ✓ ] Latest scan only              26 scans in history
```

The toggle is visible rather than hidden in an advanced menu, so a user investigating whether an issue has recurred can find it.

## 3.2 Scan-Scoped Findings Have No Toggle

A scan is one immutable point in time. `../04_API/findings.md` §5.6 needs no history parameter there, and offering one would imply a scan's contents could change.

---

# 4. Layout

## 4.1 Desktop — `lg` and Above

```
┌──────────┬─────────────────────────────────────────┬──────────────────┐
│          │  Findings                               │  ⬢ Critical      │
│ ⬜ Dash   │                                         │                  │
│ 📁 Proj   │  🔍 Search   Severity ▾  Status ▾  ⋯    │  Environment     │
│ 🌐 Sites  │  Severity: Critical, High ✕   Clear     │  File Exposure   │
│ 🔎 Scans  │                                         │                  │
│ 🛡 Find   │  ┌────────┬──────────────┬───────┬────┐ │  FIL-006  v1.0.0 │
│ 📄 Rep    │  │Severity│ Finding      │Status │When│ │  example.com     │
│ 📖 KB     │  ├────────┼──────────────┼───────┼────┤ │  Detected 2h ago │
│          │  │⬢ Crit  │ .env exposed │Detect │ 2h │ │                  │
│ ⚙ Set     │  │⚠ High  │ Missing CSP  │Ack'd  │ 2h │ │  ── Evidence ──  │
│          │  │⚠ High  │ TRACE method │Detect │ 2h │ │  GET /.env → 200 │
│          │  │⚠ High  │ CORS config  │In prg │ 2h │ │  412 bytes       │
│          │  │ⓘ Med   │ Cookie flags │Detect │ 2h │ │  DB_PASSWORD=…   │
│          │  └────────┴──────────────┴───────┴────┘ │                  │
│          │                                         │  [ How to fix ]  │
│          │            [ Load more ]                │  [ Verify fix ]  │
│          │                                         │  Change status ▾ │
└──────────┴─────────────────────────────────────────┴──────────────────┘
```

Three regions: filters, list, and detail panel. The panel is 420px and appears when a row is selected.

## 4.2 Guidance Opens Over the Panel

```
┌──────────┬───────────────────────┬──────────────────────────────────┐
│          │  Findings             │  How to fix                    ✕ │
│ …        │  …                    │                                  │
│          │  ⬢ .env exposed  ●    │  Environment File Exposure        │
│          │  ⚠ Missing CSP        │  KB-FIL-006 · version 1.0.0       │
│          │  …                    │                                  │
│          │                       │  Overview                        │
│          │                       │  Why it matters                  │
│          │                       │  Technical details               │
│          │                       │  Remediation                     │
│          │                       │    Apache · Nginx · Cloudflare    │
│          │                       │  Verification                    │
│          │                       │  References                      │
└──────────┴───────────────────────┴──────────────────────────────────┘
```

480px drawer. Guidance is long-form reading, and the panel is sized for scanning — separating them means the user can keep the finding list visible while reading the fix.

## 4.3 Mobile

The list is a card list, and a finding opens as a route rather than a panel:

```
/findings  →  /findings/[findingId]
```

`RESPONSIVE_DESIGN.md` §9.3 gives three reasons: the back button behaves as expected, the URL is shareable so a developer can send a colleague a link to the specific finding, and a full-screen overlay that behaves differently under the back button is the most common source of mobile navigation frustration.

Guidance becomes accordion sections within the finding route, so a user can reach the remediation steps without scrolling past the technical explanation.

---

# 5. Filters

## 5.1 Filter Bar

```
┌──────────────────────────────────────────────────────────────────────┐
│  🔍 Search rules…   Severity ▾  Status ▾  Category ▾  Confidence ▾  ⋯│
│                                                                      │
│  Severity: Critical, High ✕    Open only ✕              Clear all    │
└──────────────────────────────────────────────────────────────────────┘
```

Active filters appear as removable chips. Without them, a user who set a filter, navigated away, and returned cannot tell why the list is short — and concludes findings are missing rather than filtered.

## 5.2 Available Filters

| Filter | Control | API Parameter |
|--------|---------|---------------|
| Severity | Multi-select | `severity` |
| Minimum severity | Threshold | `severity[gte]` |
| Status | Multi-select | `status` |
| Open only | Toggle | `is_open` |
| Category | Multi-select | `category` |
| Confidence | Multi-select | `confidence` |
| Website | Searchable select | `website_id` |
| Project | Searchable select | `project_id` |
| Rule | Search | `rule_id` |
| OWASP category | Select | `owasp_category` |
| CWE | Search | `cwe_id` |
| Detected | Date range | `detected_at[gte]`, `detected_at[lte]` |

All from `../04_API/FILTERING_AND_SORTING.md` §5.4. Parameter names and values mirror the API exactly, so the URL translates into a request with no mapping layer.

## 5.3 Minimum Severity Uses Risk Order

```
Minimum severity:  ( ) Any   ( ) Low   ( ) Medium   (•) High   ( ) Critical
                                                    ↑
                                     returns Critical and High
```

`../04_API/FILTERING_AND_SORTING.md` §5.4.1 supports `severity[gte]` using the intrinsic risk order rather than alphabetical order, because "at least this serious" is how triage actually works.

The label says "Minimum severity" so the inclusive-upward behaviour is not a surprise. A user selecting "High" and receiving critical findings too would otherwise think the filter was broken.

## 5.4 Open Only Uses the Server's Definition

```
[ ✓ ] Open only
```

`is_open=true` expands server-side to detected, acknowledged, in progress, and verification (`../04_API/FILTERING_AND_SORTING.md` §5.4.2).

The interface sends the toggle rather than assembling four status values. A client that hardcoded them would silently break the day a fifth open state is added, and `../04_API/VERSIONING.md` §4 permits exactly that addition.

`is_open` and `status` are mutually exclusive — selecting explicit statuses clears the toggle, because sending both returns `422 inconsistent_fields`.

## 5.5 OWASP and CWE Filters Work Through the Rule

`../04_API/FILTERING_AND_SORTING.md` §5.4 resolves `owasp_category` and `cwe_id` by joining to `security_checks`, because standards mappings live on the rule rather than being duplicated onto findings.

This is `ADR-008` in practice, and it makes a genuine compliance query possible:

```
/findings?owasp_category=A05&is_open=true&sort=-cvss_score
```

Every open finding mapping to OWASP A05 across the portfolio, worst first.

---

# 6. The Findings List

## 6.1 Columns

| Column | Priority | Content |
|--------|---------:|---------|
| Severity | 1 | `SeverityBadge` |
| Finding | 1 | Title, with rule ID beneath |
| Website | 2 | Domain — omitted when website-scoped |
| Status | 2 | `StatusBadge` |
| Detected | 3 | Relative time |
| Category | 4 | Neutral badge |
| Confidence | 4 | Neutral indicator |

`TABLES.md` §13.2 drops low-priority columns as the viewport narrows.

## 6.2 A Row

```
│ ⬢ Critical │ Environment File Exposure   │ Detected │ 2h ago │
│            │ FIL-006                     │          │        │
```

One colour appears in the row: the severity badge. Category, status, and confidence are neutral, per `DESIGN_SYSTEM.md` §12.

Across fifty rows the only colour on screen is the severity column, which is exactly what makes it readable at a glance. This is the entire justification for the monochrome design system.

## 6.3 Default Sort Is Priority Order

```
sort=severity,-detected_at
```

From `../04_API/PAGINATION.md` §8.1. Findings appear in the order the user should act on them.

Sorting by recency alone would bury a critical exposure beneath five informational notes detected a second later. Sorting by severity uses the risk order native to the database ENUM, not alphabetical order — `../04_API/FILTERING_AND_SORTING.md` §7.4 makes this index-backed.

## 6.4 The Title Is the Only Knowledge Base Text in the Row

`../04_API/findings.md` §3.4 denormalizes `title` onto the finding and nothing else.

The reason is that a findings list is unusable without it — rendering `FIL-006` instead of "Environment File Exposure" would force the client to resolve fifty Knowledge Base articles to draw one page. A title identifies rather than instructs, and it is stable across article versions, so it is the one safe exception to the separation in `ADR-009`.

Everything else — description, impact, remediation, references — arrives through the guidance endpoint in §8.

## 6.5 Recurrence Is Shown

```
│ ⚠ High │ Missing Content-Security-Policy │ Ack'd │ 2h ago │
│        │ HDR-002 · open across 4 scans   │       │        │
```

`../04_API/findings.md` §3.1 returns `occurrence_count` and `first_detected_at`.

An issue open across four scans is visibly stale rather than looking newly reported. This is useful information a user cannot infer from a single row otherwise, and it distinguishes an accumulating problem from a new discovery.

## 6.6 Unknown Severity Renders as Info

```tsx
const variant = SEVERITY_VARIANTS[severity] ?? SEVERITY_VARIANTS.info
```

`DESIGN_SYSTEM.md` §4.5 renders an unrecognized severity in the `info` treatment with the raw value as its label.

Throwing would break the client on a permitted API addition. Rendering it as `critical` would be worse — inventing alarm from a value the client does not understand.

---

# 7. The Evidence Panel

## 7.1 Composition

```
┌──────────────────────────────────────────┐
│  ⬢ Critical                           ✕  │
│                                          │
│  Environment File Exposure               │
│  FIL-006 · rule v1.0.0                   │
│  example.com · scan #26                  │
│  Detected 2 hours ago                    │
│                                          │
│  Confidence  ▮▮▮  High                   │
│  CVSS 9.1 · CWE-538 · OWASP A05          │
│  ────────────────────────────────────    │
│  Evidence                                │
│                                          │
│  Request                                 │
│  GET https://example.com/.env            │
│                                          │
│  Response                                │
│  200 · application/octet-stream · 412 B  │
│                                          │
│  Observation                             │
│  Matched pattern  DB_PASSWORD=           │
│                                          │
│  DB_HOST=localhost                       │
│  DB_USER=[redacted]                      │
│  DB_PASSWORD=[redacted]                  │
│                                          │
│  ⓘ Secret values are redacted.           │
│  ────────────────────────────────────    │
│  Verify this yourself                    │
│  1. Open https://example.com/.env         │
│  2. Confirm it returns 200 with contents  │
│  3. After fixing, run a verification scan │
│  ────────────────────────────────────    │
│  [ How to fix ]                          │
│  [ Verify fix ]                          │
│  Change status ▾    Mark false positive   │
└──────────────────────────────────────────┘
```

## 7.2 Evidence Is Fetched on Open

```ts
const evidence = useFindingEvidence(findingId, { enabled: isPanelOpen })
```

`../04_API/findings.md` §6 makes evidence a separate endpoint precisely so fifty table rows do not each carry a full evidence object. `STATE_MANAGEMENT.md` §11.1 gates the query on the panel being open.

Evidence is cached with `staleTime: Infinity` — `../04_API/findings.md` §3.1 freezes it at detection, so a cached copy can never be wrong.

## 7.3 Nine Evidence Shapes, Nine Renderers

`../04_API/findings.md` §6.4 defines nine evidence types discriminated by `type`, and `../04_API/openapi.md` §5.5 models them as a discriminated union so the client gets a tagged type.

| `type` | Renderer |
|--------|----------|
| `http_header_absent` | Header name plus the headers that *were* present |
| `http_header_value` | Observed value against the expected pattern |
| `http_response` | Request, response metadata, matched pattern, excerpt |
| `cookie_attributes` | Cookie name with an attribute table |
| `tls_configuration` | Protocol, cipher, certificate details |
| `dns_record` | Record type with observed values |
| `html_content` | Selector with the extracted value |
| `redirect_chain` | The chain with status codes |
| `server_banner` | Header or banner value |

An unrecognized type falls back to formatted JSON with a note, so a new evidence type added in a future release degrades rather than breaking.

## 7.4 Absence Is Rendered as Evidence

```
┌──────────────────────────────────────────┐
│  Evidence                                │
│                                          │
│  Header not present                      │
│  Content-Security-Policy                 │
│                                          │
│  Headers observed on https://example.com/ │
│  server, content-type, x-frame-options,   │
│  x-content-type-options, referrer-policy  │
│                                          │
│  Checked  200 response                    │
└──────────────────────────────────────────┘
```

`../04_API/findings.md` §6.6 lists the headers that were present, which proves the response was examined and the header genuinely absent rather than the check having silently failed.

Rendering only "Content-Security-Policy: missing" would leave a user unable to distinguish a real finding from a scanner error. Showing the observed set is what makes the absence credible.

## 7.5 Redaction Is Explained

```
DB_PASSWORD=[redacted]

ⓘ Secret values are redacted. InspectWP records that the file is
  exposed and which keys it contains, but does not store their values.
```

`../04_API/findings.md` §6.5 redacts secret-shaped values while preserving key names. The note explains why, because a user seeing `[redacted]` might otherwise assume the scanner failed to read the file.

The reasoning is worth surfacing: an exposed `.env` file is Critical *because* it discloses secrets, and storing those secrets in InspectWP would move the exposure rather than report it.

## 7.6 Verification Steps Are Instance-Specific

`../04_API/findings.md` §6.7 returns steps containing the actual URL, header, or cookie observed — not a generic template.

This serves the transparency principle in `../00_OVERVIEW/00_PROJECT_VISION.md` §8: a user can confirm the finding independently rather than taking the scanner's word for it. Generic steps are what make security reports feel like form letters.

## 7.7 Confidence Is Neutral

```
Confidence  ▮▮▮  High     Detected directly from the response
Confidence  ▮▮▯  Medium   Inferred from a server fingerprint
Confidence  ▮▯▯  Low      Heuristic with limited evidence
```

`DESIGN_SYSTEM.md` §10.4 keeps confidence uncoloured. Confidence is not severity, and colouring a low-confidence critical finding in amber would conflate two independent dimensions and understate a real risk.

`../02_SCANNER/RULE_ENGINE.md` §16 explains what confidence is for: helping users understand reliability. A high-severity, low-confidence finding still deserves attention; it simply warrants verification first.

---

# 8. The Guidance Drawer

## 8.1 Composition

```
┌────────────────────────────────────────────────────────────────┐
│  How to fix                                                 ✕  │
│                                                                │
│  Environment File Exposure                                     │
│  KB-FIL-006 · version 1.0.0 · Critical · CVSS 9.1               │
│  ──────────────────────────────────────────────────────────    │
│  Overview                                                      │
│  A .env configuration file is publicly accessible and may       │
│  expose database credentials, API keys, and application         │
│  secrets.                                                       │
│                                                                │
│  Why it matters                                                │
│  Disclosed database credentials can allow an attacker to        │
│  read, modify, or destroy application data. Disclosed API       │
│  keys may permit fraudulent use of paid third-party services    │
│  billed to the site owner.                                      │
│                                                                │
│  Technical details                                             │
│  Environment files store configuration values including…        │
│                                                                │
│  Common causes                                                 │
│  • Deploying the application root as the document root          │
│  • Copying a .env file into a publicly served directory          │
│  • Web server configuration that does not deny dotfiles          │
│  ──────────────────────────────────────────────────────────    │
│  Remediation                     30 minutes · Medium · SSH      │
│                                                                │
│  Block public access to the file and rotate every credential    │
│  it contained.                                                  │
│                                                                │
│  1. Deny public access, or move the file outside the root.       │
│  2. Rotate every credential and key it contained. Assume all     │
│     are compromised.                                            │
│  3. Review logs for unauthorized access.                         │
│  4. Configure the server to deny all dotfiles.                   │
│                                                                │
│  ┌─ Nginx ─────────────────── Apache ─ Cloudflare ────────────┐ │
│  │ Add a location block denying dotfiles.                     │ │
│  │                                                            │ │
│  │ location ~ /\. {                                    [📋]   │ │
│  │     deny all;                                              │ │
│  │     return 404;                                            │ │
│  │ }                                                          │ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                │
│  ⚠ Common mistakes                                             │
│  • Blocking only /.env while other dotfiles stay reachable      │
│  • Fixing access without rotating the exposed credentials        │
│  • Relying on a CDN rule while the origin remains reachable      │
│  ──────────────────────────────────────────────────────────    │
│  Verification                                                  │
│  1. Request https://example.com/.env and confirm 403 or 404.     │
│  2. Confirm other dotfiles are also denied.                      │
│  3. Run a verification scan for this finding.                    │
│                                                                │
│                                        [ Verify fix ]          │
│  ──────────────────────────────────────────────────────────    │
│  References                                                    │
│  OWASP A05:2021 Security Misconfiguration              ↗        │
│  CWE-538                                               ↗        │
└────────────────────────────────────────────────────────────────┘
```

## 8.2 Everything Comes From One Request

```
GET /findings/{finding_id}/guidance
```

`../04_API/findings.md` §7.3 returns the Knowledge Base article, the instance context, and the AI explanation in one response.

## 8.3 Guidance Is Not on the Finding

`../04_API/findings.md` §3.3 keeps description, impact, remediation, and references off the finding entirely, and `../01_ARCHITECTURE/DATA_MODEL.md` §9 instructs plainly: never store description or recommendation on a finding.

The drawer is where that separation becomes visible to the user, and the reason it exists is historical accuracy. A finding stores `knowledge_base_version`, so a finding detected in July 2026 resolves the guidance the user actually read — even after the article reaches version 2.0.0. Copying the prose onto the finding would require rewriting every historical finding when an article changed, which `ADR-010` forbids, and not rewriting them would leave thousands of stale copies drifting from the canonical text.

## 8.4 The Version Is Pinned, and Drift Is Surfaced

```
┌──────────────────────────────────────────────────────────────┐
│  ⓘ  You are viewing version 1.0.0, the guidance recorded      │
│     when this finding was detected. Version 1.2.0 is now      │
│     available.                                                │
│                                     [ View latest version ]   │
└──────────────────────────────────────────────────────────────┘
```

`../04_API/findings.md` §7.4 returns `is_current_version` and `current_version`, and defaults to the pinned version.

The default is deliberate: the pinned version is what the user read when the finding was reported and what any report generated at the time contains. Offering the newer version is useful — `../04_API/knowledge_base.md` §8.3 supplies a `change_summary` so a user can tell whether the update is a wording improvement or a substantive remediation change — but silently switching to it would make a report and the interface disagree.

## 8.5 Hosting Guidance Is Ordered by Detection

`../04_API/findings.md` §7.5 returns the guide matching the detected hosting provider or server software first.

A site on Nginx behind Cloudflare gets Nginx guidance in the active tab rather than a generic list. `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §5 lists eleven supported environments, and presenting all eleven equally would make the user do the matching the platform already did.

That ordering is the practical difference between advice and instructions.

## 8.6 Common Mistakes Are Prominent

`../04_API/knowledge_base.md` §7.3 includes `common_mistakes` because a fix applied incorrectly can be worse than no fix — the HSTS example in that document notes that `includeSubDomains` on a subdomain that is HTTP-only makes it unreachable.

The section is given warning treatment rather than being buried at the end. A warning is frequently more valuable than the instruction it accompanies.

## 8.7 Code Blocks Are Copyable

Every configuration snippet has a copy button and is rendered in monospace, per `DESIGN_SYSTEM.md` §5.4.

A user hand-typing an Nginx location block will make a mistake, and the resulting failure looks like the guidance being wrong.

## 8.8 References Are Attributed

```
OWASP A05:2021 Security Misconfiguration     OWASP    ↗
CWE-538                                      MITRE    ↗
RFC 6797                                     IETF     ↗
```

`../04_API/knowledge_base.md` §7.4 permits only authoritative sources, and the source label is shown so a user can judge the reference before following it. External links open in a new tab with `rel="noopener noreferrer"`.

---

# 9. AI Explanation

## 9.1 Presentation

```
┌────────────────────────────────────────────────────────────────┐
│  ✨ In plain language                                           │
│                                                                │
│  A configuration file on your website is readable by anyone      │
│  on the internet. This file usually holds your database          │
│  password and other secrets, so treat those passwords as         │
│  already known and change them.                                  │
│                                                                │
│  Why this is the priority                                       │
│  This is the most urgent item in this scan because it can lead    │
│  directly to full database access, and requires no skill to      │
│  exploit once discovered.                                        │
│                                                                │
│  Generated by llama3.1:8b · a summary of the guidance above      │
└────────────────────────────────────────────────────────────────┘
```

## 9.2 AI Sits Below the Knowledge Base, Never Above It

The AI section appears *after* the Knowledge Base content and is labelled as a summary of it.

`../04_API/findings.md` §7.6 states the constraint: `../03_DATABASE/knowledge_base.md` §9 forbids AI from inventing remediation that contradicts the Knowledge Base, and `../01_ARCHITECTURE/ARCHITECTURE.md` §4 confines AI to explaining verified findings. The AI is given the article as context and asked to restate it plainly — never to determine what is wrong or how to fix it.

The visual order enforces the epistemic order. A user who reads the AI summary first and the authoritative guidance second has the priority backwards, and `ADR-008` exists to keep the Knowledge Base authoritative.

## 9.3 The Provider Is Disclosed

`../04_API/scans.md` §12.4 returns `provider` and `model`, because `ADR-015` mandates provider abstraction to avoid vendor lock-in and a user should be able to tell which model produced the text.

## 9.4 Absence Is Silent

```tsx
{guidance.ai_explanation.available ? <AiExplanationCard … /> : null}
```

No error, no empty card, no "AI unavailable" banner.

`../04_API/findings.md` §7.6 and `ERROR_BOUNDARIES.md` §10.1 both require this. The Knowledge Base guidance above it is complete without the AI summary, so the user has lost nothing that affects correctness — and surfacing an error for an optional enhancement teaches them to distrust a page that is working perfectly.

---

# 10. Lifecycle Actions

## 10.1 Available Transitions

```
Change status ▾
  Acknowledged
  In progress
  ─────────────
  Mark as false positive
```

## 10.2 There Is No "Mark as Resolved"

This is the single most important absence in the InspectWP interface.

`../04_API/findings.md` §8.5 makes `resolved` reachable only through a Verification Scan. The reasoning given there is the product's central commitment: `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires findings to be backed by actual evidence, and the converse holds equally — a finding cannot be reported as fixed without evidence that it was fixed.

If users could self-declare resolution, the security score, the dashboard, every project summary, and every report would reflect claims rather than observations. The product's value rests entirely on that distinction.

So the menu offers what the contract permits, and the Verify action sits beside it. `ARCHITECTURE.md` §13 and `COMPONENT_GUIDELINES.md` §13 both make offering a control that reliably returns `409` a defect: it teaches users the product is broken.

## 10.3 Status Changes Are Optimistic

```tsx
onMutate: async (input) => {
  const previous = qc.getQueryData(key)
  qc.setQueryData(key, (old: Finding) => ({ ...old, status: input.status }))
  return { previous }
}
```

The badge updates immediately. `STATE_MANAGEMENT.md` §9.1 permits this because a lifecycle transition's outcome is fully determined by the request.

Denormalized counts are **not** updated optimistically. `STATE_MANAGEMENT.md` §9.3 explains why: the website's `open_finding_count` and the project's severity breakdown are server-computed, and guessing them means guessing wrong at some point. A count that flickers to a wrong value and then corrects itself is worse than one that arrives a moment later, because the user cannot tell which reading to believe.

## 10.4 Invalidation Spans Three Resources

```ts
invalidate.onFindingStatusChanged(finding.website_id, finding.project_id)
```

A status change alters the finding, the website's counts, and the project's summary, per `STATE_MANAGEMENT.md` §7.3.

Invalidating only findings would leave a user who resolved a critical finding returning to a dashboard that still shows "1 critical" — the interface contradicting itself, which is the failure the dependency map exists to prevent.

## 10.5 Notes Are Optional and Useful

```
Change status to In progress

Note (optional)
┌────────────────────────────────────────────────────┐
│ Deploying an Nginx dotfile deny rule this afternoon │
└────────────────────────────────────────────────────┘
```

`../04_API/findings.md` §8.3 accepts a note up to 1000 characters. It is the only place a user can record *why* a finding is in its current state, which matters when a colleague opens the same finding a week later.

---

# 11. False Positives

## 11.1 The Form

```
┌──────────────────────────────────────────────────────────────────┐
│  Mark as false positive                                          │
│                                                                  │
│  Missing Content-Security-Policy · HDR-002                        │
│                                                                  │
│  Why is this a false positive?                                    │
│  ( ) Does not apply to this site                                  │
│  (•) Mitigated by a control the scanner cannot see                │
│  ( ) Risk understood and accepted                                 │
│  ( ) The scanner is wrong about what it observed                  │
│  ( ) Relates to a non-production surface                          │
│  ( ) Other                                                        │
│                                                                  │
│  Explanation (required)                                           │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │ The header is set by our CDN edge worker, which the         │  │
│  │ scanner does not observe from this origin.                  │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  [ ✓ ] Also suppress this check on example.com for 12 months      │
│                                                                  │
│  ⓘ This does not change the score of scan #26. Completed scans     │
│    are immutable. Future scans will exclude this check while       │
│    suppression is active.                                          │
│                                                                  │
│                              [ Cancel ]  [ Mark false positive ]  │
└──────────────────────────────────────────────────────────────────┘
```

## 11.2 The Explanation Is Mandatory

`../04_API/findings.md` §9.3 requires a note of 10–1000 characters and explains why: a false positive without an explanation is unreviewable, and a reason of `incorrect_detection` recurring on one rule across many websites is a rule defect that should reach maintenance rather than disappearing into a status field.

`../00_OVERVIEW/01_PRD.md` §18 tracks false positive rate as a success metric, and this form is the only place that data originates.

## 11.3 The Score Notice Is Required

`../04_API/findings.md` §9.5 does not recalculate the originating scan's score, because `ADR-010` makes completed scans immutable and recalculating would break every report already generated from that scan.

The notice is required rather than optional. A user who marks a false positive expecting the score to improve, sees no change, and receives no explanation will conclude the feature is broken. Stating that future scans will reflect it — and why this one cannot — turns a confusing non-event into understood behaviour.

## 11.4 Suppression Still Runs the Rule

```
⚠ Suppressed on example.com until 31 July 2027
  This check still runs. Findings are recorded and excluded from the score.
```

`../04_API/findings.md` §9.6 continues executing the rule and creates findings with `status: false_positive` rather than skipping it.

This matters and is worth surfacing: if the underlying condition changes — the CDN worker is removed and the header genuinely disappears from the origin — the evidence is still collected and visible. Skipping the rule would create a permanent blind spot, which is how suppression features become security incidents.

Expiry after 12 months forces re-examination, because a compensating control that existed last year may not exist now.

---

# 12. Verification

## 12.1 The Action

```
[ Verify fix ]
```

Appears in the panel, in the guidance drawer's verification section, and as a bulk action.

## 12.2 Flow

```
[ Verify fix ]
      │
      ▼
POST /findings/{id}/verify
      │
      ▼
202 Accepted  ·  finding status → verification
      │        ·  verification scan queued
      ▼
Poll GET /scans/{scan_id}/status        < 10 seconds
      │
   ┌──┴───┐
   │      │
absent  present
   │      │
   ▼      ▼
resolved  in_progress
```

## 12.3 During Verification

```
┌──────────────────────────────────────────┐
│  ⟳  Verifying                            │
│                                          │
│  Re-checking FIL-006 on example.com       │
│  About 5 seconds                          │
└──────────────────────────────────────────┘
```

`../04_API/scans.md` §5.3 returns `verifying_rules` so the interface can name exactly what is being re-checked. Under 10 seconds because it runs one rule instead of 47 (`../02_SCANNER/RULE_ENGINE.md` §20).

## 12.4 Outcomes

```
Resolved
┌──────────────────────────────────────────┐
│  ✓  Resolved                              │
│                                          │
│  The environment file is no longer        │
│  publicly accessible.                     │
│                                          │
│  Verified by scan #27 · just now          │
└──────────────────────────────────────────┘

Still present
┌──────────────────────────────────────────┐
│  ⚠  Still present                         │
│                                          │
│  The file is still returning 200. Check    │
│  that your configuration is deployed and   │
│  any CDN cache is purged.                  │
│                                          │
│  [ View updated evidence ]                │
└──────────────────────────────────────────┘
```

A failed verification is not an error — it is a result. The message points at the two most common causes, because an undeployed configuration and a stale CDN cache account for most of them.

## 12.5 Some Rules Cannot Be Verified

```
[ Verify fix ]   disabled
This check cannot be verified independently.
```

`../04_API/findings.md` §10.5 returns `409 finding_not_verifiable` for informational detections such as `WP-001 WordPress Detected`, where there is nothing to fix.

`../04_API/knowledge_base.md` §5.4 returns `supports_verification` on the Security Check specifically so the interface can disable the control rather than surfacing the error — the reason that field exists.

---

# 13. Bulk Actions

## 13.1 Selection Bar

```
┌──────────────────────────────────────────────────────────────────────┐
│  3 findings selected    Acknowledge  In progress  Verify  ⋯   Clear ✕│
└──────────────────────────────────────────────────────────────────────┘
```

## 13.2 Selection Covers the Loaded Page

```
[ ✓ ] 50 on this page selected.
```

`TABLES.md` §8.3 states the constraint: `../04_API/findings.md` §4 offers no bulk endpoint accepting a filter, so "select all 1,847" would mean 1,847 requests.

Implying otherwise is the more dangerous choice. A user who believes they acknowledged 1,847 findings but actually acknowledged 50 has a false picture of their remediation state.

## 13.3 Bulk Verification Creates One Scan

```ts
await createScan({
  website_id: websiteId,
  scan_type: 'verification_scan',
  source_scan_id: sourceScanId,
  finding_ids: Array.from(selectedIds),
})
```

`../04_API/scans.md` §5.3 accepts a `finding_ids` array and runs only the rules those findings reference.

One scan consumes one quota unit and issues one round of requests to the customer's website. Five separate scans would consume five and multiply the load on a third party — which the per-domain limits in `../04_API/RATE_LIMITING.md` §8.3 exist to prevent, and which `../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits the product to avoiding.

Bulk verification requires all selected findings to share one website. A mixed selection disables the action with an explanation.

## 13.4 Partial Success Is Reported Honestly

```
2 of 3 findings updated
1 could not be changed — already resolved.        [ Details ]
```

`TABLES.md` §8.5 requires this. Some transitions legitimately fail — `../04_API/findings.md` §8.7 returns `409 invalid_finding_transition` for a finding already resolved — and reporting "3 findings acknowledged" when one failed would leave the user with a wrong belief about their remediation state.

---

# 14. Empty States

## 14.1 Three Distinct States

```
No findings on a completed scan
┌──────────────────────────────────────────────┐
│                     ✓                        │
│        No issues found in this scan          │
│                                              │
│  47 checks ran and all passed. Nothing        │
│  requires attention.                          │
└──────────────────────────────────────────────┘

Filters exclude everything
┌──────────────────────────────────────────────┐
│                     🔍                        │
│            No findings match                 │
│                                              │
│  No findings match: Severity Critical,        │
│  Status Open                                  │
│                                              │
│              [ Clear filters ]               │
└──────────────────────────────────────────────┘

Never scanned
┌──────────────────────────────────────────────┐
│                     🔎                        │
│               No scans yet                   │
│                                              │
│  Run a scan to see this website's findings.   │
│                                              │
│               [ Start scan ]                 │
└──────────────────────────────────────────────┘
```

## 14.2 Why the Distinction Is Not Cosmetic

`TABLES.md` §9.1 makes this the most consequential empty-state rule in the application.

"No findings" shown after a filter is applied reads as an all-clear. A user who filtered to critical findings, saw an empty list, and concluded their site was clean has been actively misled by the interface — while the site may have twelve high-severity findings one filter away.

The clean state names the number of checks that ran, because an unqualified "no issues found" is ambiguous between "we checked thoroughly" and "we did not check". Naming 47 executed checks makes the all-clear credible, which is what `../00_OVERVIEW/00_PROJECT_VISION.md` §8 means by transparency.

---

# 15. Findings Page Rules

| Rule | Rationale |
|------|-----------|
| Default scope is the latest scan | History would present fixed issues as current |
| History toggle is visible | Recurrence investigation must be discoverable |
| Filters mirror API parameters exactly | No mapping layer; URLs are shareable |
| Minimum severity uses risk order and says so | Inclusive-upward must not surprise |
| Open-only uses the server's definition | A hardcoded status list breaks on additions |
| Default sort is severity then recency | Priority order, not chronology |
| Severity is the only colour in a row | What makes it readable across fifty rows |
| Title is the only Knowledge Base text in the list | Identifies rather than instructs; stable across versions |
| Unknown severity renders as info | Never throw, never invent alarm |
| Recurrence count shown | Distinguishes accumulating from new |
| Evidence fetched on panel open | Fifty evidence objects would not fit a page |
| Absent headers list what was observed | Makes absence credible |
| Redaction explained | `[redacted]` otherwise reads as a scanner failure |
| Verification steps are instance-specific | Generic steps feel like a form letter |
| Confidence is neutral | Not severity; conflating understates risk |
| Guidance is a separate request | Protects historical accuracy |
| Pinned version is the default, drift surfaced | Reports and interface must agree |
| Hosting guidance ordered by detection | Advice versus instructions |
| Common mistakes given warning treatment | Often more valuable than the instruction |
| AI appears below the Knowledge Base | The visual order enforces the epistemic order |
| AI absence is silent | Optional content must not raise alarms |
| **No "Mark as resolved" control** | Claims are not observations |
| Status changes optimistic, counts are not | A flickering wrong count is worse than a late right one |
| Invalidation spans finding, website, project | Otherwise the dashboard contradicts itself |
| False positive explanation required | Feeds rule maintenance |
| Score-immutability notice required | Otherwise the feature looks broken |
| Suppression still runs the rule | Skipping creates a blind spot |
| Verification disabled where unsupported | The API supplies the flag for this |
| Selection covers the loaded page and says so | A false remediation picture is worse |
| Bulk verify creates one scan | Five would hit the target five times |
| Partial success reported honestly | Same reasoning |
| Three distinct empty states | "No results" must not read as an all-clear |
| Clean state names the checks that ran | Makes the all-clear credible |

---

# 16. Summary

The findings page is where InspectWP delivers on being a Security Advisor rather than a Security Scanner. A finding row carries evidence and identifiers; the guidance drawer carries the explanation, the impact, the hosting-specific fix, the common mistakes, and the verification steps — all resolved at the Knowledge Base version recorded when the finding was detected, so the interface and any report generated at the time cannot disagree.

That separation is not an inconvenience to work around. `ADR-008` and `ADR-009` keep guidance off the finding so that revising an article does not require rewriting history, and the pinned version is what makes a report reproducible years later. The one exception is the finding title, which identifies rather than instructs and is stable across article versions — without it, drawing one page would require resolving fifty articles.

The AI explanation appears below the Knowledge Base content and is labelled as a summary of it, because the visual order enforces the epistemic one: `../03_DATABASE/knowledge_base.md` §9 forbids AI from contradicting the Knowledge Base, and a user who reads the generated text first has the authority backwards. When AI is unavailable the section simply does not appear, since the guidance above it is complete without it.

The most important element of this screen is a control that does not exist. There is no "Mark as resolved", because `../04_API/findings.md` §8.5 makes resolution reachable only through a Verification Scan. If users could self-declare fixes, the score, the dashboard, every project summary, and every report would reflect claims rather than observations — and the product's entire value rests on that distinction. The menu offers what the contract permits, the Verify action sits beside it, and a user who disputes a finding has the false-positive path, which records disagreement without pretending the issue was fixed.

---

# 17. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `DESIGN_SYSTEM.md`
- `COMPONENT_GUIDELINES.md`
- `TABLES.md`
- `FORMS.md`
- `ERROR_BOUNDARIES.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `WEBSITE_PAGE.md`
- `DASHBOARD.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/findings.md`
- `../04_API/scans.md`
- `../04_API/knowledge_base.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/RATE_LIMITING.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/knowledge_base.md`
- `../06_AI/`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Findings Screen specification |
