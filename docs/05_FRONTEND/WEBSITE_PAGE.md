# InspectWP - Website Page

**Project:** InspectWP  
**Document:** Website Detail Screen  
**Routes:** `/websites/[websiteId]` and its tabs  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the website detail screen — the working surface for a single monitored asset.

`../03_DATABASE/websites.md` §1 establishes the Website as the primary security asset in InspectWP: every scan, finding, report, and score originates from one. This screen is where a user verifies ownership, runs scans, reviews findings, tracks improvement over time, and generates reports.

It is also the screen a user returns to most often. `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3 describes a journey that moves repeatedly between a website's scan history and its findings while remediating issues, which is why `ROUTING.md` §9.2 keeps the header and tabs mounted across tab changes. That layout decision matters more here than anywhere else in the application.

---

# 2. Scope

## In Scope

- Layout, header, and tab structure
- The overview tab
- Ownership verification
- Scan history and the security timeline
- Starting and monitoring scans
- The findings, reports, and settings tabs
- Website actions: archive, restore, delete, move
- States: unverified, never scanned, scan running, archived

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Findings list behaviour | `FINDINGS_PAGE.md` |
| Report generation and viewing | `REPORT_PAGE.md` |
| Route structure and nested layouts | `ROUTING.md` §9.1 |
| Table behaviour | `TABLES.md` |
| Form behaviour | `FORMS.md` |
| Chart styling | `DESIGN_SYSTEM.md` §4.7 |

---

# 3. Route Structure

```
/websites/[websiteId]                 Overview
/websites/[websiteId]/scans           Scan history
/websites/[websiteId]/findings        Findings
/websites/[websiteId]/reports         Reports
/websites/[websiteId]/verify          Verification
/websites/[websiteId]/settings        Website settings
```

## 3.1 The Persistent Layout

```tsx
// app/(app)/websites/[websiteId]/layout.tsx
export default async function WebsiteLayout({ children, params }) {
  const { websiteId } = await params
  return (
    <>
      <WebsiteHeader websiteId={websiteId} />
      <VerificationBanner websiteId={websiteId} />
      <WebsiteTabs websiteId={websiteId} />
      <div className="mt-6">{children}</div>
    </>
  )
}
```

The header, banner, and tabs render once and persist. Moving between tabs re-renders only the panel.

`ROUTING.md` §9.2 calls this the highest-value layout decision in the application, because it sits on the path users travel most. Without it, every tab change remounts the header, refetches the website, and flashes the tab bar — making a 180 ms API feel slow.

## 3.2 Tabs Are Links

```tsx
const tabs = [
  { href: `/websites/${websiteId}`,          label: 'Overview' },
  { href: `/websites/${websiteId}/scans`,    label: 'Scans',    count: totalScanCount },
  { href: `/websites/${websiteId}/findings`, label: 'Findings', count: openFindingCount },
  { href: `/websites/${websiteId}/reports`,  label: 'Reports' },
]
```

Link-based rather than state-based, per `ROUTING.md` §9.4. Each tab is addressable, shareable, back-button correct, and keyboard navigable without custom handling.

Counts come from the website resource, which `../04_API/websites.md` §3.3 carries as denormalized columns — so the tab labels cost nothing beyond the header's own request.

---

# 4. Header

## 4.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Dashboard / Client A / example.com                                  │
│                                                                      │
│  example.com                                    [ Start scan ]  ⋯    │
│  🛡 Verified · WordPress 6.5.2 · Kinsta · Germany                     │
│                                                                      │
│  ┌─────────────┬────────────────────────┬──────────────────────────┐ │
│  │     82      │ ⬢ 1  ⚠ 3  ⓘ 6  ⓘ 4    │ Last scan 2 hours ago    │ │
│  │     B       │ 14 open findings       │ 26 scans total           │ │
│  │  ▲ +3       │                        │                          │ │
│  └─────────────┴────────────────────────┴──────────────────────────┘ │
│                                                                      │
│  [ Overview ] [ Scans 26 ] [ Findings 14 ] [ Reports ]               │
└──────────────────────────────────────────────────────────────────────┘
```

## 4.2 Header Data

Every value comes from `GET /websites/{website_id}`, a single indexed row read. `../04_API/websites.md` §3.3 explains why the score and severity counts live on the resource rather than behind an aggregate endpoint: they are denormalized columns maintained by workers on scan completion, so returning them costs nothing.

## 4.3 The Title Is the Domain

```
example.com                     ← normalized_domain, prominent
Client A - Marketing Site       ← website_name, secondary
```

The domain is the identity; the name is a label. A user working across eight client sites recognizes `store.example.com` faster than "Client A - E-Commerce", and the domain is what appears in findings, reports, and conversations with the client.

`../04_API/websites.md` §6.2 keeps `display_url` because users recognize what they typed, and it appears in the settings tab.

## 4.4 Verification Status Is Adjacent to the Title

| Status | Display |
|--------|---------|
| `verified` | 🛡 Verified |
| `unverified` | 🛡 Not verified — with a link |
| `pending` | 🛡 Verification pending |
| `failed` | 🛡 Verification failed — with a link |

Unverified is not a subtle state. `../04_API/scans.md` §5.4 makes verification a hard gate on scanning, so a user who does not notice it will wonder why the scan button does nothing.

## 4.5 Infrastructure Line

```
🛡 Verified · WordPress 6.5.2 · Kinsta · Germany
```

From the detection outputs on the website resource. Values that are `null` are omitted rather than shown as "Unknown" — `../04_API/websites.md` §11.4 returns `null` when detection was inconclusive rather than guessing, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 forbids exaggerating findings. An invented hosting provider is a small version of the same failure.

A never-scanned website shows only the verification status, because nothing has been detected yet.

## 4.6 Primary Action

```
[ Start scan ]
```

Gated in the order `../04_API/scans.md` §5.4 gates it server-side:

| Condition | Button State |
|-----------|--------------|
| Email unverified | Disabled — "Verify your email to run scans" |
| Website unverified | Disabled — "Verify this website first", links to `/verify` |
| Website archived | Disabled — "Restore this website to scan it" |
| Scan already running | Replaced by progress |
| Quota exhausted | Disabled — "Scan limit reached, resets 1 August" |
| Otherwise | Enabled |

Mirroring the server's gate order means the client's explanation matches what the server would have said. `AUTH_FLOW.md` §10.3 holds the capability hook.

## 4.7 Overflow Menu

```
⋯  Run verification scan
   Generate report
   Move to another project
   Website settings
   ─────────────────────
   Archive website
   Delete website
```

Destructive actions separated and in the destructive tone, per `DESIGN_SYSTEM.md` §9.1.

---

# 5. Verification

## 5.1 The Banner

```
┌──────────────────────────────────────────────────────────────────┐
│  🛡  Verify example.com before scanning                          │
│                                                                  │
│  Confirm you control this website. Add a meta tag or upload a     │
│  file — it takes about a minute.                                  │
│                                                                  │
│                                          [ Verify website ]      │
└──────────────────────────────────────────────────────────────────┘
```

Persistent on every tab until verification succeeds. It is the only thing blocking every other capability on this screen.

## 5.2 Why the Interface Explains Rather Than Just Blocks

`../04_API/websites.md` §8.1 states the reason verification exists: without it, anyone could direct scan traffic at a website they have no relationship with, and the platform could be used to fingerprint third-party infrastructure at scale.

A user encountering an unexplained gate assumes bureaucracy. A user told that InspectWP confirms control before scanning understands it as the product behaving responsibly — and stating the time cost removes most of the perceived friction.

## 5.3 The Verification Screen

```
┌──────────────────────────────────────────────────────────────────────┐
│  Verify example.com                                                  │
│                                                                      │
│  Choose a method                                                     │
│  ┌────────────────────────────┐  ┌────────────────────────────┐      │
│  │ ● HTML meta tag            │  │ ○ Verification file        │      │
│  │   Add a tag to your        │  │   Upload a file to your    │      │
│  │   homepage <head>          │  │   website root             │      │
│  └────────────────────────────┘  └────────────────────────────┘      │
│                                                                      │
│  Add this tag inside the <head> of your homepage                     │
│  ┌────────────────────────────────────────────────────────────────┐  │
│  │ <meta name="inspectwp-site-verification"                       │  │
│  │       content="7f9a2c4e6b8d0f1a3c5e7b9d1f3a5c7e" />       [📋] │  │
│  └────────────────────────────────────────────────────────────────┘  │
│                                                                      │
│  • The tag must appear in the HTML source of the homepage.            │
│  • Caching plugins and CDNs may delay visibility. Purge your cache.   │
│  • You can remove the tag once verification succeeds.                 │
│                                                                      │
│  Checking https://example.com                                        │
│                                                                      │
│                                              [ Check now ]           │
└──────────────────────────────────────────────────────────────────────┘
```

## 5.4 Instructions Come From the API

Every element of this screen — the summary, the snippet, the check URL, and the notes — comes from the `instructions` object in `GET /websites/{id}/verification`.

`../04_API/websites.md` §8.3 explains the decision: returning instructions from the API rather than hardcoding them in the frontend means the web application, the future WordPress plugin, and the CLI all present identical guidance, and a change to the verification mechanism does not require a frontend release.

The copy button is a genuine usability detail. A user hand-typing a 32-character token will make a mistake, and the resulting failure looks like a product bug rather than a typo.

## 5.5 Failure Reasons Are Actionable

`../04_API/websites.md` §8.5 returns a `reason` with every failure, and each maps to something the user can do:

| `reason` | Message |
|----------|---------|
| `token_not_found` | We reached your homepage but did not find the tag. If you use a caching plugin or CDN, purge the cache and try again. |
| `file_not_found` | We got a 404 at that path. Confirm the file name and location. |
| `token_mismatch` | We found a different verification tag. Replace it with the one above. |
| `unreachable` | We could not reach your website. Confirm it is publicly accessible. |
| `dns_resolution_failed` | The domain did not resolve. Check your DNS configuration. |
| `tls_error` | The HTTPS connection failed. There may be a certificate problem. |
| `blocked_by_waf` | Your firewall blocked our check. Allowlist the InspectWP verification agent. |
| `redirect_loop` | Too many redirects. Check your redirect configuration. |

A failure that says only "verification failed" generates a support ticket. One that says "purge your cache" resolves itself — and caching is by far the most common cause.

## 5.6 Attempt Limits Are Surfaced

```
Checked 3 times · 17 attempts remaining
```

`../04_API/websites.md` §8.6 caps checks at 20 per token, because the endpoint makes an outbound request to a customer-supplied URL. Showing the remaining count prevents a user exhausting it by repeatedly clicking while a CDN cache expires.

A 10-second minimum interval between checks disables the button with a countdown.

## 5.7 Success

```
┌──────────────────────────────────────────────────────────────┐
│                            ✓                                 │
│                                                              │
│                  example.com is verified                     │
│                                                              │
│   You can remove the verification tag if you prefer.         │
│                                                              │
│                     [ Start first scan ]                     │
└──────────────────────────────────────────────────────────────┘
```

The next action is offered immediately. Verification is a means rather than an end, and a user who verifies and is then left on a success screen has to find the scan button themselves.

Noting that the tag can be removed matters: `../04_API/websites.md` §8.7 confirms that removing it does not un-verify the website, and users reasonably assume it must stay.

---

# 6. Overview Tab

## 6.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  ┌───────────────────────────────┬────────────────────────────────┐  │
│  │ Security score over time      │ Findings by category           │  │
│  │                               │                                │  │
│  │  100                          │ HTTP headers        ⚠ 5        │  │
│  │   80 ──────╮      ╭──────     │ Cookies             ⓘ 3        │  │
│  │   60       ╰──────╯           │ WordPress           ⓘ 3        │  │
│  │   40                          │ Files & dirs        ⬢ 1        │  │
│  │      Jun    Jul    Aug        │ Info disclosure     ⓘ 2        │  │
│  └───────────────────────────────┴────────────────────────────────┘  │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────────┐│
│  │ Top findings                                     View all →      ││
│  │                                                                  ││
│  │ ⬢ Critical  Environment File Exposure        Detected   2h ago   ││
│  │ ⚠ High      Missing Content-Security-Policy  Ack'd      2h ago   ││
│  │ ⚠ High      TRACE Method Enabled             Detected   2h ago   ││
│  │ ⚠ High      Insecure CORS Configuration      In prog.   2h ago   ││
│  │ ⓘ Medium    Cookie missing SameSite          Detected   2h ago   ││
│  └──────────────────────────────────────────────────────────────────┘│
│                                                                      │
│  ┌───────────────────────────────┬────────────────────────────────┐  │
│  │ Infrastructure                │ Latest scan                    │  │
│  │                               │                                │  │
│  │ Platform     WordPress 6.5.2  │ Scan #26         2h ago        │  │
│  │ Server       nginx            │ Duration         28.4s         │  │
│  │ Hosting      Kinsta           │ Checks run       47            │  │
│  │ CDN          Cloudflare       │ Checks passed    33            │  │
│  │ WAF          Detected         │ Engine           1.0.0         │  │
│  │ HTTPS        TLS 1.3          │ Rule set         2026.07.1     │  │
│  │ Certificate  Expires 12 Oct   │                                │  │
│  └───────────────────────────────┴────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────┘
```

All values come from `GET /websites/{id}/overview` (`../04_API/websites.md` §11.3), a single request.

## 6.2 The Score Timeline

```
GET /websites/{website_id}/scans?scan_status=completed&limit=20&sort=-started_at
```

Plotted oldest to newest, one point per completed scan.

| Property | Value |
|----------|-------|
| Line colour | Neutral, single line |
| Y axis | 0–100, fixed |
| Points | Up to 20; 6 on mobile |
| Interaction | Hover shows score, grade, and date; click navigates to the scan |

The line is neutral, per `DESIGN_SYSTEM.md` §4.7. Colouring it green-to-red would introduce a second colour scale competing with severity and imply a score-to-severity mapping that does not exist.

The Y axis is fixed at 0–100 rather than auto-scaled. An auto-scaled axis makes a three-point variation look like a dramatic swing, which overstates change — the same accuracy concern that governs the rest of this document.

## 6.3 Category Breakdown Is a List

`../04_API/websites.md` §11.3 returns `category_breakdown` with an open count and worst severity per category.

Rendered as a ranked list rather than a chart. A five-to-ten category horizontal bar chart is less legible than the list it would replace, and each row links to the findings tab filtered by category — which a chart segment does less clearly.

## 6.4 Top Findings

Five entries, ordered by the default findings sort of severity then recency (`../04_API/PAGINATION.md` §8.1).

This is a summary, not a substitute for the findings tab. `../04_API/websites.md` §11.4 caps `top_findings` at five for the same reason.

## 6.5 Certificate Expiry Is Surfaced

```
Certificate   Expires 12 Oct 2026  (73 days)
```

`../04_API/websites.md` §11.4 includes `certificate_expires_at` because the SSL/TLS scanner already collects it and surfacing it costs nothing.

Under 30 days, it is shown with a warning treatment. Certificate expiry causes a total outage rather than a security weakness, and a user who can see it coming will act on it — which is genuinely useful even though SSL expiry monitoring is a Phase 3 capability.

## 6.6 Never Scanned

```
┌──────────────────────────────────────────────────────────────┐
│                            🔎                                │
│                                                              │
│                    No scans yet                              │
│                                                              │
│   A full scan runs 47 passive checks and takes about          │
│   30 seconds. It never modifies your website.                 │
│                                                              │
│                     [ Start scan ]                           │
└──────────────────────────────────────────────────────────────┘
```

No score, no zero, no empty charts. `../04_API/websites.md` §11.4 returns `null` for every score field on a never-scanned website, and `DESIGN_SYSTEM.md` §10.2 renders that as text.

The reassurance that scanning never modifies the website reflects `../00_OVERVIEW/00_PROJECT_VISION.md` §13 and answers a real hesitation before a first scan on production.

---

# 7. Starting and Monitoring a Scan

## 7.1 Flow

```
[ Start scan ]
      │
      ▼
POST /scans  { website_id, scan_type: "full_scan" }
      │
      ▼
202 Accepted  ·  scan_status: queued
      │
      ▼
Header replaced by progress card
      │
      ▼
Poll GET /scans/{id}/status  every 2s
      │
      ▼
is_terminal
      │
   ┌──┴───┐
   │      │
completed failed
   │      │
   ▼      ▼
Invalidate  Failure card
Toast       with guidance
```

## 7.2 Progress Card

```
┌──────────────────────────────────────────────────────────────┐
│  ⟳  Scanning example.com                                     │
│                                                              │
│  ████████████████░░░░░░░░  62%                               │
│                                                              │
│  Checking WordPress security                                 │
│  29 of 47 checks · about 11 seconds remaining                 │
│                                                              │
│                                        [ Cancel ]            │
└──────────────────────────────────────────────────────────────┘
```

Determinate, using `progress_percent`, `current_stage`, `rules_executed`, `rules_total`, and `estimated_remaining_seconds` from `../04_API/scans.md` §6.2.

`current_stage` maps to a readable label from the scanner module order in `../02_SCANNER/SCANNER_MODULES.md` §4. "Checking WordPress security" tells the user something; an unlabelled bar does not.

## 7.3 Cancel Is Only Offered While Queued

`../04_API/scans.md` §9.1 permits cancellation of `pending` and `queued` scans only. Once running, cancellation returns `409 scan_not_cancellable`.

The button therefore disappears when the status becomes `running`, rather than remaining and failing. `ARCHITECTURE.md` §13 forbids offering a control for an action the contract refuses.

`../04_API/scans.md` §9.2 gives the reason a running scan cannot be cancelled: it has already issued requests to the target website, and killing it would consume the target's resources while producing no usable record. A tooltip explains this if the user looks for the option.

## 7.4 Completion

```tsx
useEffect(() => {
  if (!status?.is_terminal || settled.current) return
  settled.current = true

  invalidate.onScanCompleted(websiteId, projectId)

  if (status.scan_status === 'completed') {
    toast.success('Scan complete', {
      description: `Score ${status.security_score} · ${findingCount} findings`,
      action: { label: 'View scan', onClick: () => router.push(`/scans/${scanId}`) },
    })
  }
}, [status?.is_terminal])
```

Invalidation follows the dependency map in `STATE_MANAGEMENT.md` §7.1: scans, findings, the website, and the project summary all change when a scan completes, because `../04_API/websites.md` §3.3 keeps counts as denormalized columns. Invalidating only scans would leave the header showing the previous score beside a newly completed scan.

## 7.5 Failure

```
┌──────────────────────────────────────────────────────────────┐
│  ⚠  Scan failed                                              │
│                                                              │
│  The website did not respond within the connection timeout.   │
│                                                              │
│  Confirm the website is publicly reachable and not blocking   │
│  automated requests. If a firewall or WAF is in place,        │
│  allowlist the InspectWP scanner.                             │
│                                                              │
│  3 attempts · failed during HTTP checks                       │
│                                                              │
│                                        [ Try again ]         │
└──────────────────────────────────────────────────────────────┘
```

The guidance text is `failure.guidance` from the API. `../04_API/scans.md` §8.2 supplies it because a scan failure is frequently the website owner's problem to fix — a WAF blocking the scanner, an unreachable host, a TLS misconfiguration — and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that users are never left wondering how to resolve an issue.

The retry button appears only when `failure.retryable` is `true`.

---

# 8. Scans Tab

## 8.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Scan history                                   [ Start scan ]       │
│                                                                      │
│  Status ▾   Type ▾   Date range ▾                                    │
│                                                                      │
│  ┌──────┬──────────┬───────┬───────┬──────────┬─────────┬─────────┐  │
│  │ #    │ Type     │ Score │ Grade │ Findings │ Duration│ Started │  │
│  ├──────┼──────────┼───────┼───────┼──────────┼─────────┼─────────┤  │
│  │ 26   │ Full     │  82   │  B    │ 14       │ 28.4s   │ 2h ago  │  │
│  │ 25   │ Verify   │  79   │  C    │ 15       │ 6.1s    │ 1d ago  │  │
│  │ 24   │ Full     │  79   │  C    │ 15       │ 29.8s   │ 3d ago  │  │
│  │ 23   │ Full     │  ⚠ Failed    │ —        │ 45.2s   │ 4d ago  │  │
│  └──────┴──────────┴───────┴───────┴──────────┴─────────┴─────────┘  │
│                                                                      │
│                        [ Load more ]                                 │
└──────────────────────────────────────────────────────────────────────┘
```

Cursor pagination per `TABLES.md` §5. Sorting and filtering are server-side, using the fields documented in `../04_API/FILTERING_AND_SORTING.md` §5.3.

## 8.2 Failed Scans Show No Score

A failed scan renders `⚠ Failed` in the score column and `—` for findings. `../04_API/scans.md` §3.3 returns `null` for both, and rendering `0` would say the scan found nothing when it in fact ran only six of 47 checks.

## 8.3 Comparison

Selecting two completed scans enables comparison:

```
Compare scan #24 with scan #26  →  /scans/26/compare?against=<scan24Id>
```

`../04_API/scans.md` §11 computes the comparison server-side, which `../04_API/scans.md` §11.1 notes is deliberate: the comparison logic must match what Verification Reports contain, and one implementation guarantees the dashboard and the report agree.

## 8.4 The Comparison View

```
┌──────────────────────────────────────────────────────────────────────┐
│  Scan #24 → Scan #26                                                 │
│                                                                      │
│  Score  79 → 82   ▲ +3        Grade  C → B                           │
│                                                                      │
│  ✓ Resolved (2)                                                      │
│    Missing Secure flag on cookie              ⚠ High                 │
│    Readme file accessible                     ⓘ Low                  │
│                                                                      │
│  ⚠ Introduced (1)                                                    │
│    Insecure CORS configuration                ⚠ High                 │
│                                                                      │
│  ↻ Reappeared (0)                                                    │
│                                                                      │
│  = Still present (12)                                                │
│    Environment file exposure   ⬢ Critical   open 4 scans             │
│    Missing CSP header          ⚠ High       open 4 scans             │
│    …                                                                 │
└──────────────────────────────────────────────────────────────────────┘
```

## 8.5 Reappeared Is Its Own Group

`../04_API/scans.md` §11.4 distinguishes `introduced` from `reappeared`, and the interface preserves the distinction.

A reappearance means a fix was undone, which usually indicates a deployment or configuration process problem rather than an unknown weakness. `../03_DATABASE/finding_instances.md` §9 treats "Reappeared" as a distinct verification outcome for the same reason. Merging the two groups would hide a regression among new discoveries.

## 8.6 Rule Set Changes Are Flagged

```
┌──────────────────────────────────────────────────────────────────┐
│  ⓘ These scans used different rule sets (2026.06.1 → 2026.07.1). │
│    2 checks are no longer available and are not counted as       │
│    resolved.                                                     │
└──────────────────────────────────────────────────────────────────┘
```

`../04_API/scans.md` §11.5 sets `rule_set_changed` and populates `rules_no_longer_available` rather than counting removed rules as resolved.

Silently reporting a removed rule as a fix would tell the user they solved a problem they never touched. Surfacing the difference is what keeps the comparison honest.

---

# 9. Findings and Reports Tabs

## 9.1 Findings

```
/websites/[websiteId]/findings
```

Renders the findings table from `FINDINGS_PAGE.md`, scoped to this website.

The default scope is the **latest completed scan only**, per `../04_API/websites.md` §12.2. Historical findings require `include_history=true`:

```
[ ✓ ] Latest scan only        26 scans in history
```

The default matters. A website scanned 26 times has produced hundreds of Finding Instances, most of them records of issues already resolved. Defaulting to full history would present long-fixed problems as current — the most misleading thing this screen could do.

## 9.2 Reports

```
/websites/[websiteId]/reports
```

Renders the report list from `REPORT_PAGE.md`, scoped to this website across all its scans.

---

# 10. Website Settings

## 10.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Website settings                                                    │
│                                                                      │
│  Details                                                             │
│  Website name    [ Client A - Marketing Site          ]              │
│  Website URL     [ https://example.com                ]  read-only   │
│                  A website URL cannot be changed. To monitor a       │
│                  different URL, add it as a new website so that      │
│                  existing scan history stays accurate.                │
│  Project         [ Client A                         ▾ ]              │
│                                                                      │
│                                              [ Save changes ]        │
│  ──────────────────────────────────────────────────────────────────  │
│  Scan defaults                                                       │
│  Default scan type   ( • ) Full scan   (   ) Verification scan        │
│  Automatic scanning  [   ] Enabled            Available in Phase 2    │
│  ──────────────────────────────────────────────────────────────────  │
│  Verification                                                        │
│  🛡 Verified on 14 July 2026 using an HTML meta tag                  │
│  ──────────────────────────────────────────────────────────────────  │
│  Danger zone                                                         │
│  Archive website     Hide from active management. History is kept.    │
│                                              [ Archive ]             │
│  Delete website      Remove from your account. History is kept.       │
│                                              [ Delete ]              │
└──────────────────────────────────────────────────────────────────────┘
```

## 10.2 The URL Field Is Read-Only and Explains Why

`../04_API/websites.md` §9.4 makes `primary_url` immutable, because scan history carries an implicit assertion about which host was examined and a changed URL would misattribute immutable findings.

The field is shown rather than hidden, with the reason and the remedy. `FORMS.md` §10.1 records the pattern: hiding it leaves a user wondering where the URL went, and showing an editable field that returns `422 immutable_field` wastes their time.

## 10.3 Moving Between Projects

`../04_API/websites.md` §9.3 permits moving a website to another project owned by the same user. Scan history, findings, and reports move with it — they belong to the website, not the project.

The select lists only the user's own non-archived projects.

## 10.4 Automatic Scanning Is Visible but Inert

`auto_scan_enabled` is stored in Phase 1 and effective in Phase 2 (`../04_API/websites.md` §9.2). The control is shown, disabled, and labelled with its availability.

Showing it sets an accurate expectation about the roadmap. Hiding it would mean a user cannot tell whether scheduled scanning exists.

---

# 11. Archive, Restore, Delete

## 11.1 Lifecycle

```
Pending verification
        │
        ▼
    Verified
        │
        ▼
     Active  ◄──── Restore ────┐
        │                       │
      Archive                   │
        ▼                       │
    Archived  ──────────────────┘
        │
      Delete
        ▼
   Soft deleted
```

## 11.2 Archive

```
┌──────────────────────────────────────────────────────────────┐
│  Archive example.com?                                        │
│                                                              │
│  Archiving hides this website from active management.         │
│                                                              │
│  • Scan history, findings, and reports are kept and remain    │
│    viewable                                                   │
│  • Queued scans are cancelled; a running scan will finish     │
│  • New scans are blocked until you restore it                 │
│  • It no longer counts toward your website limit              │
│                                                              │
│                            [ Cancel ]  [ Archive ]           │
└──────────────────────────────────────────────────────────────┘
```

Each bullet is a documented behaviour from `../04_API/websites.md` §10.1. The last one is practically useful: a user at their plan limit can archive an unused website to make room without losing its history.

## 11.3 Archived State

```
┌──────────────────────────────────────────────────────────────────┐
│  📦  This website is archived                                    │
│                                                                  │
│  Scan history and findings remain available. Restore it to run    │
│  new scans.                                                       │
│                                              [ Restore ]         │
└──────────────────────────────────────────────────────────────────┘
```

The header, tabs, scan history, and findings all remain readable. `../03_DATABASE/websites.md` §8 requires archived websites to retain all historical security information, and hiding it would break that promise from the user's point of view even though the data survives.

Scan and report generation controls are disabled with the archived reason.

## 11.4 Delete Requires the Domain

```
┌──────────────────────────────────────────────────────────────┐
│  Delete example.com?                                         │
│                                                              │
│  This removes the website from your account.                  │
│                                                              │
│  Scan history, findings, and reports are preserved and can     │
│  be restored by support.                                       │
│                                                              │
│  Type example.com to confirm:                                 │
│  ┌────────────────────────────────────────────────────────┐   │
│  │                                                        │   │
│  └────────────────────────────────────────────────────────┘   │
│                                                              │
│                            [ Cancel ]  [ Delete website ]    │
└──────────────────────────────────────────────────────────────┘
```

`../04_API/websites.md` §10.3 requires the normalized domain as confirmation, and `FORMS.md` §9 specifies the form.

## 11.5 The Consequence Statement Is Accurate

The dialogue says history is preserved, because it is. `../04_API/websites.md` §10.3 makes deletion a soft delete retaining every Scan Session, Finding Instance, and Report, and `../03_DATABASE/relationships.md` §15 states plainly that deleting a website must never remove them.

`FORMS.md` §9.3 explains why accuracy matters in both directions: overstating the consequence would be a lie that discourages a reversible action, and understating it would be worse.

---

# 12. Verification Scans

## 12.1 Where They Are Offered

| Location | Scope |
|----------|-------|
| Overflow menu — "Run verification scan" | All open findings on the latest scan |
| Finding detail — "Verify fix" | One finding |
| Findings table bulk action | Selected findings |

## 12.2 The Remediation Loop

```
Finding detected
      │
      ▼
User applies the fix
      │
      ▼
Verify
      │
      ▼
Verification scan runs only that finding's rule    < 10 seconds
      │
   ┌──┴────┐
   │       │
absent   present
   │       │
   ▼       ▼
Resolved  In progress
```

This is the loop `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §6 describes and `ADR-012` exists to support: add the fix, save, click verify, the scanner re-checks only that rule, and the issue becomes resolved.

`../04_API/RULE_ENGINE.md` §18 and `../02_SCANNER/RULE_ENGINE.md` §20 target under 10 seconds because a verification scan runs one rule instead of 47.

## 12.3 Verification Is the Only Path to Resolved

`../04_API/findings.md` §8.5 makes `resolved` reachable only through a Verification Scan, and this screen offers no control that would bypass it.

The reasoning is the product's central commitment: `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires findings to be backed by evidence, and a finding cannot be reported as fixed without evidence that it was fixed. If users could self-declare resolution, the score, the dashboard, and every report would reflect claims rather than observations.

`FINDINGS_PAGE.md` §9 specifies the finding-level controls.

---

# 13. Responsive Behaviour

| Element | Mobile |
|---------|--------|
| Header | Domain and verification stacked; score card full width |
| Tabs | Horizontally scrollable, active tab centred |
| Score timeline | 6 points, fewer axis labels |
| Category breakdown | Full-width list |
| Top findings | Cards |
| Infrastructure | Two-column definition list |
| Scan history | Cards |
| Comparison | Groups stacked, collapsible |
| Verification | Snippet in a scrollable monospace block with a copy button |

`RESPONSIVE_DESIGN.md` §6 specifies the table-to-card transformation, and §9.3 makes the finding detail a route rather than a panel on mobile.

The verification snippet is the one place horizontal scrolling within a container is accepted, per `ACCESSIBILITY.md` §9.4 — the meta tag must be reproduced exactly, and wrapping it would risk a user copying a broken value.

---

# 14. Website Page Rules

| Rule | Rationale |
|------|-----------|
| Header and tabs persist across tabs | The path users travel most |
| Tabs are links | Addressable, shareable, keyboard correct |
| Domain is the title, name is secondary | Users recognize domains |
| Verification status adjacent to the title | It gates everything else |
| Null detection values omitted, not "Unknown" | Guessing would exaggerate |
| Scan button gated in the server's order | The client's reason matches the server's |
| Verification instructions come from the API | One source for web, plugin, and CLI |
| Failure reasons are actionable | Caching is the most common cause |
| Attempt count surfaced | The endpoint makes outbound requests |
| Success offers the next action | Verification is a means, not an end |
| Score timeline neutral, axis fixed 0–100 | Auto-scaling overstates variation |
| Category breakdown is a list | More legible than a bar chart, and linkable |
| Never-scanned shows no score | `null` is not zero |
| Scan progress determinate with a stage label | 30 seconds of spinner reads as hung |
| Cancel disappears when running | The contract refuses it |
| Failure renders the API's guidance | Often the owner's problem to fix |
| Failed scans show `—`, not `0` | Zero would claim a clean result |
| Reappeared is a separate group | A regression is not a discovery |
| Rule set changes flagged | Removed rules are not fixes |
| Findings default to the latest scan | History would present fixed issues as current |
| URL read-only with reason and remedy | Immutable; scan history depends on it |
| Archived websites stay readable | History must remain available |
| Delete requires the domain typed | Real friction for a portfolio-level action |
| Consequences stated accurately | Overstating discourages a reversible action |
| No control bypasses verification for resolution | Claims are not observations |

---

# 15. Summary

The website page is the working surface for a single security asset, and the layout decision that matters most is that its header and tabs persist across tab changes — the remediation journey moves repeatedly between scan history and findings, and remounting the header on every move would make a fast API feel slow.

Verification dominates the screen until it succeeds, because it gates everything else. The interface explains why it exists rather than merely blocking: without it, anyone could direct scan traffic at a website they have no relationship with. Instructions, check URLs, and failure reasons all come from the API rather than being hardcoded, so the web application, the future WordPress plugin, and the CLI present identical guidance — and every failure reason maps to an action, because a bare "verification failed" generates a support ticket while "purge your cache" resolves itself.

Several displays exist specifically to avoid making a false statement. Null detection values are omitted rather than shown as "Unknown", since an invented hosting provider is a small exaggeration. The score timeline's Y axis is fixed at 0–100 rather than auto-scaled, because auto-scaling makes a three-point variation look dramatic. Failed scans show `—` rather than `0`, since zero findings would claim a clean result from a scan that ran six of 47 checks. And the findings tab defaults to the latest scan only, because 26 scans of history would present long-resolved issues as current.

The screen offers no path to marking a finding resolved. `../04_API/findings.md` §8.5 makes resolution reachable only through a Verification Scan, and that constraint is the product's central commitment expressed as an absent control: a finding cannot be reported as fixed without evidence that it was fixed, or else the score, the dashboard, and every report would reflect claims rather than observations.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `DESIGN_SYSTEM.md`
- `TABLES.md`
- `FORMS.md`
- `ERROR_BOUNDARIES.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `DASHBOARD.md`
- `FINDINGS_PAGE.md`
- `REPORT_PAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/websites.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../03_DATABASE/websites.md`
- `../03_DATABASE/relationships.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Website Detail Screen specification |
