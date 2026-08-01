# InspectWP - Dashboard

**Project:** InspectWP  
**Document:** Dashboard Screen  
**Route:** `/dashboard`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the dashboard — the screen a user reaches after every sign-in and the most frequently visited route in the application.

The dashboard answers one question: **what needs my attention?**

That framing determines everything below. It is not a summary of activity, and it is not a place to display every number the API can produce. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that findings be actionable and that the interface prioritize clarity over complexity, and `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §16 describes the dashboard flow as latest scan, security score, top issues, progress, history, recommendations — in that order. A dashboard that shows twelve charts and no next action has failed regardless of how much data it displays.

---

# 2. Scope

## In Scope

- Layout and widget composition
- Data sources and their endpoints
- The security score display
- Risk breakdown and charts
- Recent scans and website list
- Quota display
- Quick actions
- Empty and onboarding states
- Loading and error behaviour

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Website detail | `WEBSITE_PAGE.md` |
| Findings list | `FINDINGS_PAGE.md` |
| Navigation shell | `ROUTING.md` §4 |
| Chart styling | `DESIGN_SYSTEM.md` §4.7, `THEMING.md` §10 |
| Streaming mechanics | `PERFORMANCE.md` §7 |
| Responsive reflow | `RESPONSIVE_DESIGN.md` §8 |

---

# 3. Data Sources

| Widget | Endpoint | Cache |
|--------|----------|-------|
| Portfolio score | `GET /projects` + `GET /projects/{id}/summary` | 60s |
| Risk breakdown | Derived from project summaries | 60s |
| Quota | `GET /users/me/quotas` | 60s |
| Recent scans | `GET /scans?limit=5&sort=-started_at` | 30s |
| Websites needing attention | `GET /websites?sort=latest_security_score&limit=5` | 30s |
| Verification prompts | `GET /websites?verification_status=unverified` | 30s |
| Running scans | `GET /scans?scan_status=queued,running` | 0 |

## 3.1 The Dashboard Composes, It Does Not Aggregate

Every number on this screen comes from an endpoint that already computes it. Nothing is derived by fetching a list and reducing it client-side.

`../04_API/projects.md` §9.4 builds project summaries from the denormalized overview columns that `../03_DATABASE/websites.md` §18 requires workers to maintain, precisely so the dashboard does not aggregate scan history at request time.

`README.md` §10 makes this an architectural rule: a screen that needs data the API does not expose is an API gap, and assembling it from several client-side calls is how dashboards become slow and inconsistent with reports.

## 3.2 Running Scans Poll, Nothing Else Does

The running-scan query is the only one with `staleTime: 0`. When it returns a running scan, the dashboard renders a progress card that polls `/scans/{id}/status` at two seconds, per `../04_API/scans.md` §6.5.

Everything else refetches on window focus and on invalidation. `STATE_MANAGEMENT.md` §8.4 explains why nothing else polls: dashboard data changes when a scan completes, and the scan poll already learns about that.

---

# 4. Layout

## 4.1 Desktop — `lg` and Above

```
┌──────────┬──────────────────────────────────────────────────────────┐
│          │  Dashboard                        [ + Add website ]      │
│ ⬜ Dash   │                                                          │
│ 📁 Proj   │  ┌───────────────────────────────────────────────────┐  │
│ 🌐 Sites  │  │ ⚠  Verify example.com to run its first scan  →    │  │
│ 🔎 Scans  │  └───────────────────────────────────────────────────┘  │
│ 🛡 Find   │                                                          │
│ 📄 Rep    │  ┌───────────────┬───────────────┬───────────────────┐  │
│ 📖 KB     │  │ Portfolio     │ Open findings │ This month        │  │
│          │  │               │               │                   │  │
│ ⚙ Set     │  │      78       │  ⬢ 1   ⚠ 5   │ 18 of 25 scans    │  │
│          │  │      C        │  ⓘ 12  ⓘ 9    │ ████████░░  72%   │  │
│          │  │  ▲ +4 in 30d  │  27 total     │ Resets 1 Aug      │  │
│          │  └───────────────┴───────────────┴───────────────────┘  │
│          │                                                          │
│          │  ┌─────────────────────────┬───────────────────────────┐│
│          │  │ Needs attention         │ Recent scans              ││
│          │  │                         │                           ││
│          │  │ store.example.com   64  │ example.com    82  2h ago ││
│          │  │ ⬢ 1  ⚠ 3               │ store.example  64  5h ago ││
│          │  │                         │ blog.example   91  1d ago ││
│          │  │ blog.example.com    71  │ example.com    79  3d ago ││
│          │  │ ⚠ 2  ⓘ 4               │ store.example  61  4d ago ││
│          │  │                         │                           ││
│          │  │ View all websites →     │ View all scans →          ││
│          │  └─────────────────────────┴───────────────────────────┘│
│          │                                                          │
│          │  ┌───────────────────────────────────────────────────┐  │
│          │  │ Most common issues                                 │  │
│          │  │                                                    │  │
│          │  │ Missing CSP header          ⚠ High      3 sites    │  │
│          │  │ Cookie missing SameSite     ⓘ Medium    3 sites    │  │
│          │  │ XML-RPC enabled             ⓘ Medium    2 sites    │  │
│          │  └───────────────────────────────────────────────────┘  │
└──────────┴──────────────────────────────────────────────────────────┘
```

## 4.2 Widget Order Is Priority Order

| Position | Widget | Why Here |
|---------:|--------|----------|
| 0 | Action banner | A blocked website cannot be scanned; nothing else matters until it is |
| 1 | Portfolio score | The single number that answers "how am I doing?" |
| 2 | Open findings | The work outstanding |
| 3 | Quota | Whether the user can act |
| 4 | Needs attention | Where to start, worst first |
| 5 | Recent scans | What happened |
| 6 | Most common issues | Where a single fix helps several sites |

`RESPONSIVE_DESIGN.md` §4.3 makes this the DOM order, so on mobile the stacking sequence is the priority sequence.

## 4.3 What Is Deliberately Absent

| Not Present | Reason |
|-------------|--------|
| Activity feed | `../00_OVERVIEW/00_PROJECT_VISION.md` §9 calls for minimal distraction; an audit log is not a next action |
| Score gauge or dial | Consumes space for one number that reads better as text |
| Per-category radar chart | Impressive and unreadable; the category list is clearer |
| Announcements panel | Product news competes with security findings |
| Multiple time-range selectors | One 30-day window; deeper analysis is on the project page |

The dashboard has six widgets. Each answers a question a user actually has.

---

# 5. Portfolio Score

## 5.1 Composition

```
┌───────────────────────┐
│ Portfolio             │
│                       │
│         78            │  text-5xl, neutral, tabular
│         C             │  grade beneath
│                       │
│   ▲ +4 in 30 days     │  neutral arrow + signed value
│   4 websites          │
└───────────────────────┘
```

## 5.2 The Score Is Neutral

`DESIGN_SYSTEM.md` §10.3 keeps scores uncoloured. A green 78 and a red 34 would introduce a second colour scale competing with severity, and would imply a mapping between score bands and severity levels that does not exist — a score of 60 is the output of the weighted algorithm in `../04_API/scans.md` §12.5, not "medium severity".

The grade letter and the severity counts beside it carry the interpretation.

## 5.3 The Average Is Unweighted and Says So

`../04_API/projects.md` §9.5 computes an unweighted average across websites, because weighting by traffic or importance would require data InspectWP does not have.

A tooltip states this: *Average of the latest score for each scanned website.* Without it, a user with one excellent site and one poor site cannot tell how the middling number was produced.

## 5.4 Never-Scanned Websites Are Excluded

Websites with `latest_security_score: null` are excluded from the average and reported separately.

`../04_API/projects.md` §9.5 gives the reason: including them as zero would show a portfolio as critically insecure when it is merely incompletely onboarded. That is a false alarm, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 forbids exaggerating findings.

```
         78
         C

   ▲ +4 in 30 days
   3 of 4 websites scanned
```

## 5.5 Trend Is Neutral

```tsx
<span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
  {change > 0 ? <TrendingUp className="size-3.5" aria-hidden="true" />
              : <TrendingDown className="size-3.5" aria-hidden="true" />}
  <span>{change > 0 ? '+' : ''}{change} in 30 days</span>
  <span className="sr-only">
    {change > 0 ? 'improved by' : 'declined by'} {Math.abs(change)} points
  </span>
</span>
```

Direction is carried by the arrow and the sign, not by colour — a green upward arrow would be a persistent non-severity colour on screen. The hidden text spells out the direction because "+4" alone is ambiguous when read aloud. `ACCESSIBILITY.md` §8.2 records the pattern.

---

# 6. Risk Breakdown

## 6.1 Composition

```
┌─────────────────────────────────┐
│ Open findings                   │
│                                 │
│  ╭─────╮      ⬢ Critical    1   │
│ │       │     ⚠ High        5   │
│  ╰─────╯      ⓘ Medium     12   │
│                ⓘ Low         9   │
│   27 open      ○ Info        0   │
│                                 │
│ View all findings →             │
└─────────────────────────────────┘
```

## 6.2 Chart and Counts Together

Every count appears as text beside the chart, and the chart itself is `aria-hidden` with a visually hidden table alongside it.

`ACCESSIBILITY.md` §11 requires the text equivalent, and it serves more than screen readers: a user who wants to know how many critical findings exist reads the number rather than estimating a proportion from an arc. The chart conveys distribution; the list conveys quantity.

## 6.3 Severity Order, Not Size Order

Segments and rows follow the severity enum order — critical, high, medium, low, info — regardless of count.

Ordering by magnitude would put twelve medium findings above one critical, which inverts the priority the whole product is built to communicate.

## 6.4 Counts Are Open Findings Only

The `is_open` definition from `../04_API/FILTERING_AND_SORTING.md` §5.4.2 applies: detected, acknowledged, in progress, verification.

`../04_API/projects.md` §9.5 counts only open findings in summaries, because including resolved ones in a current-risk figure would overstate risk. The widget label says "Open findings" so the scope is explicit.

## 6.5 Clicking a Severity Filters

```
⬢ Critical  1  →  /findings?severity=critical&is_open=true
```

Each row links to the findings list pre-filtered. `ROUTING.md` §10.2 keeps filters in the URL, so the link is a shareable filtered view rather than a client-side state change.

## 6.6 Zero Open Findings

```
┌─────────────────────────────────┐
│ Open findings                   │
│                                 │
│              ✓                  │
│                                 │
│      No open findings           │
│                                 │
│  All 4 websites are clean as    │
│  of their latest scans.         │
└─────────────────────────────────┘
```

The only genuinely good news on the dashboard, and it names the number of websites so the all-clear is credible. `TABLES.md` §9.4 applies the same reasoning to an empty findings table: an unqualified "no issues" is ambiguous between thorough and absent.

---

# 7. Needs Attention

## 7.1 Composition

```
┌───────────────────────────────────┐
│ Needs attention                   │
│                                   │
│ store.example.com            64   │
│ ⬢ 1   ⚠ 3   ⓘ 5                  │
│ Scanned 5 hours ago               │
│                                   │
│ blog.example.com             71   │
│ ⚠ 2   ⓘ 4                        │
│ Scanned 1 day ago                 │
│                                   │
│ example.com                  82   │
│ ⬢ 0   ⚠ 2   ⓘ 6                  │
│ Scanned 2 hours ago               │
│                                   │
│ View all websites →               │
└───────────────────────────────────┘
```

## 7.2 Sorted Worst First

```
GET /websites?sort=latest_security_score&limit=5
```

Ascending score, so the weakest site is first. `../04_API/websites.md` §9.1 notes this is the most useful default for an agency triaging a portfolio, and it is the same reasoning as the findings default sort.

## 7.3 Unverified and Unscanned Are Promoted

Websites that cannot be scanned appear above scored websites, because a site with no data is a more urgent gap than a site with a poor score.

```
store.example.com          Not verified
Verify to run a scan  →

blog.example.com           Not yet scanned
Start first scan  →
```

Neither shows a number. `DESIGN_SYSTEM.md` §10.2 renders `null` scores as text, never as zero.

---

# 8. Recent Scans

## 8.1 Composition

```
┌─────────────────────────────────────────┐
│ Recent scans                            │
│                                         │
│ example.com          82  B   2h ago     │
│ store.example.com    64  D   5h ago     │
│ blog.example.com     91  A   1d ago     │
│ example.com          79  C   3d ago     │
│ store.example.com    61  D   4d ago     │
│                                         │
│ View all scans →                        │
└─────────────────────────────────────────┘
```

Five entries. Each links to `/scans/[scanId]`.

## 8.2 Running Scans Replace the Widget Header

```
┌─────────────────────────────────────────┐
│ Recent scans                            │
│                                         │
│ ┌─────────────────────────────────────┐ │
│ │ ⟳ Scanning store.example.com        │ │
│ │ ████████████░░░░░░░░  62%           │ │
│ │ Checking WordPress security          │ │
│ │ 29 of 47 rules · about 11s remaining │ │
│ └─────────────────────────────────────┘ │
│                                         │
│ example.com          82  B   2h ago     │
│ …                                       │
└─────────────────────────────────────────┘
```

Determinate progress from `progress_percent`, `current_stage`, `rules_executed`, and `estimated_remaining_seconds` (`../04_API/scans.md` §6.2).

`PERFORMANCE.md` §13.1 explains why this matters: a full scan targets 30 seconds, which is long enough that an indeterminate spinner reads as a hung page. The API supplies all four values so the interface can make the wait feel bounded.

Announcements are throttled to 25% intervals plus the terminal state, per `ACCESSIBILITY.md` §5.5 — fifteen announcements during a 30-second scan would make the page unusable with a screen reader.

## 8.3 Failed Scans Appear With Their Reason

```
store.example.com     ⚠ Failed   1h ago
Website did not respond
```

`../04_API/ERROR_HANDLING.md` §5.2 reports scan failure on the resource with `200 OK`. The dashboard shows it in the list rather than hiding it, because a user whose scan failed needs to know — and `../04_API/scans.md` §8.3 preserves failed scans in history permanently.

Clicking through shows the full `failure.guidance`, which `ERROR_BOUNDARIES.md` §10.2 renders in the scan view.

---

# 9. Quota

## 9.1 Composition

```
┌─────────────────────────────┐
│ This month                  │
│                             │
│ 18 of 25 scans used         │
│ ████████████████░░░░  72%   │
│                             │
│ Resets 1 August             │
└─────────────────────────────┘
```

## 9.2 Premium Shows Consumption Without a Limit

```
┌─────────────────────────────┐
│ This month                  │
│                             │
│ 312 scans                   │
│ Unlimited on your plan      │
│                             │
│ 2 of 5 running              │
└─────────────────────────────┘
```

`../04_API/users.md` §8.2 returns `limit: null` and `remaining: null` with `unlimited: true` rather than a sentinel integer. The interface must not compute a percentage from `null`, and shows consumption alone.

## 9.3 The Widget Exists to Prevent an Error

```
┌─────────────────────────────┐
│ This month                  │
│                             │
│ 25 of 25 scans used         │
│ ████████████████████  100%  │
│                             │
│ Resets 1 August             │
│ [ View plans ]              │
└─────────────────────────────┘
```

When the quota is exhausted, every scan control across the application is disabled with this reason and this upgrade path.

`STATE_MANAGEMENT.md` §12.3 states the principle: a `429 scan_quota_exceeded` reaching the user means the interface failed to prevent an action it knew would fail. `../04_API/users.md` §8 exposes `/users/me/quotas` specifically so the interface can disable the control instead, and `../04_API/scans.md` §5.2 returns quota headers on creation so the display stays current without a second request.

---

# 10. Quick Actions and Banners

## 10.1 Primary Action

```
Dashboard                        [ + Add website ]
```

One primary action, per `DESIGN_SYSTEM.md` §9.1. Adding a website is the entry point to every other workflow.

Gated on email verification (`../04_API/AUTHENTICATION.md` §10.3) and the plan website limit. When gated, the button is disabled with the reason in a tooltip and an accessible description, per `COMPONENT_GUIDELINES.md` §9.1 — a dimmed button with no explanation is indistinguishable from a defect.

## 10.2 Action Banner

At most one banner, chosen by priority:

| Priority | Condition | Banner |
|---------:|-----------|--------|
| 1 | Email unverified | Verify your email to add websites and run scans |
| 2 | Website awaiting verification | Verify {domain} to run its first scan |
| 3 | Verified website never scanned | Run your first scan on {domain} |
| 4 | Critical finding open | {n} critical findings need attention |
| 5 | Quota exhausted | Scan limit reached; resets {date} |

## 10.3 Only One Banner

Three stacked banners leave a user with no attention for the dashboard's content. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 calls for minimal distractions and `DESIGN_SYSTEM.md` §9.4 requires alerts to be used sparingly.

The highest-priority unmet condition wins, because the priorities are sequential dependencies: an unverified email blocks website creation, which blocks verification, which blocks scanning, which is what produces findings. Showing the second condition while the first blocks it would ask the user to do something they cannot yet do.

---

# 11. Most Common Issues

## 11.1 Composition

```
┌────────────────────────────────────────────────────┐
│ Most common issues                                 │
│                                                    │
│ Missing Content-Security-Policy    ⚠ High  3 sites │
│ Cookie missing SameSite            ⓘ Med   3 sites │
│ XML-RPC enabled                    ⓘ Med   2 sites │
│ Server version disclosed           ⓘ Low   2 sites │
└────────────────────────────────────────────────────┘
```

## 11.2 Why This Widget Exists

Findings recur across a portfolio. An agency running the same hosting configuration for six clients has the same missing header on all six.

Grouped by rule, one remediation fixes several sites. `../04_API/projects.md` §10.3 returns `top_rules` with an occurrence count for exactly this purpose, and it is the closest thing the dashboard has to a productivity feature.

## 11.3 Each Row Filters by Rule

```
Missing Content-Security-Policy  →  /findings?rule_id=HDR-002&is_open=true
```

Every affected website's instance of that finding, in one filtered view.

---

# 12. Empty and Onboarding States

## 12.1 The Progressive Sequence

```
No projects
      │
      ▼
No websites
      │
      ▼
Website unverified
      │
      ▼
Website never scanned
      │
      ▼
Full dashboard
```

Each state shows one action.

## 12.2 First Sign-In

```
┌──────────────────────────────────────────────────────┐
│                                                      │
│                        🌐                            │
│                                                      │
│              Welcome to InspectWP                    │
│                                                      │
│   Add a website to run your first security audit.    │
│   Scans are passive and never modify your site.      │
│                                                      │
│                 [ Add website ]                      │
│                                                      │
│   Or browse the Knowledge Base to see what we check  │
│                                                      │
└──────────────────────────────────────────────────────┘
```

Two sentences of reassurance. `../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits to passive analysis only, and a user about to point a security scanner at their production website reasonably wants to know that before they do it.

The Knowledge Base link is a genuine second option: it is public (`../04_API/knowledge_base.md` §3.1), so a user can read the rule catalog before committing.

## 12.3 Website Added, Not Verified

```
┌──────────────────────────────────────────────────────┐
│                        🛡                             │
│                                                      │
│              Verify example.com                      │
│                                                      │
│   Confirm you control this website before scanning   │
│   it. Add a meta tag or upload a file — it takes     │
│   about a minute.                                    │
│                                                      │
│                 [ Verify website ]                   │
└──────────────────────────────────────────────────────┘
```

Verification is a gate, not an obstacle, and `../04_API/websites.md` §8.1 explains why it exists: without it, anyone could direct scan traffic at a website they have no relationship with. Stating the time cost — about a minute — reduces the sense of friction.

## 12.4 Verified, Never Scanned

```
┌──────────────────────────────────────────────────────┐
│                        🔎                             │
│                                                      │
│           example.com is ready to scan               │
│                                                      │
│   A full scan runs 47 passive checks and takes       │
│   about 30 seconds.                                  │
│                                                      │
│                  [ Start scan ]                      │
└──────────────────────────────────────────────────────┘
```

The check count comes from the enabled rule catalog and the duration from `../02_SCANNER/RULE_ENGINE.md` §20. Concrete numbers set an accurate expectation, which is what makes the 30-second wait in §8.2 feel bounded rather than open-ended.

---

# 13. Loading and Error Behaviour

## 13.1 Streamed Widgets

```tsx
<div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 lg:gap-6">
  <ErrorBoundary fallback={<WidgetError context="portfolio score" />}>
    <Suspense fallback={<ScoreCardSkeleton />}><PortfolioScoreCard /></Suspense>
  </ErrorBoundary>

  <ErrorBoundary fallback={<WidgetError context="findings" />}>
    <Suspense fallback={<BreakdownSkeleton />}><RiskBreakdownCard /></Suspense>
  </ErrorBoundary>

  <ErrorBoundary fallback={<WidgetError context="quota" />}>
    <Suspense fallback={<QuotaSkeleton />}><QuotaCard /></Suspense>
  </ErrorBoundary>
</div>
```

Each widget has its own Suspense and error boundary. `PERFORMANCE.md` §7.2 shows the effect: independent boundaries turn a wait on the slowest widget into progressive appearance, which is what makes the 500 ms dashboard budget in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 a perceived reality rather than an average.

## 13.2 A Failed Widget Keeps Its Frame

```
┌─────────────────────────────┐
│ Open findings               │
│                             │
│            ⚠                │
│     Could not load          │
│      findings               │
│                             │
│      [ Try again ]          │
└─────────────────────────────┘
```

The card frame is preserved so the grid does not reflow. `ERROR_BOUNDARIES.md` §5.1 records the requirement — a widget that vanishes shifts every widget below it, which turns a partial failure into a page that appears broken.

## 13.3 Charts Are Lazily Loaded With Fixed Heights

```tsx
<div className="h-40">
  <Suspense fallback={<ChartSkeleton className="h-40" />}>
    <SeverityDonutChart data={data} />
  </Suspense>
</div>
```

The height is on the wrapper. `PERFORMANCE.md` §11.2 explains why: a lazily loaded chart resolving into an auto-height container shifts everything below it.

The dashboard is the only screen with charts, which is what makes the lazy-loading rule in `PERFORMANCE.md` §4.3 worth roughly 90 KB on every other route.

---

# 14. Responsive Behaviour

| Viewport | Layout |
|----------|--------|
| Under `sm` | Single column, all widgets stacked in priority order |
| `sm` to `lg` | Two columns; score, findings, quota paired |
| `lg` and above | Three-column top row, two-column middle, full-width bottom |

| Widget | Mobile Adaptation |
|--------|-------------------|
| Portfolio score | `text-3xl` rather than `text-5xl` |
| Risk breakdown | Donut above, counts below |
| Needs attention | Cards, three entries |
| Recent scans | Cards, three entries |
| Most common issues | List, three entries |
| Quota | Full width, bar retained |

`RESPONSIVE_DESIGN.md` §8 specifies the reflow. Lists shorten on mobile because a dashboard that requires extensive scrolling has stopped being a dashboard.

---

# 15. Dashboard Rules

| Rule | Rationale |
|------|-----------|
| The dashboard answers "what needs my attention?" | Not a data display |
| Six widgets, each answering a real question | More becomes a report |
| Every number comes from an endpoint that computes it | Client aggregation is slow and diverges from reports |
| Only running scans poll | Everything else changes on scan completion |
| Score is neutral, never colour-banded | A second scale competes with severity |
| Unweighted average, stated in a tooltip | Weighting would need data the platform lacks |
| Never-scanned websites excluded from the average | Counting them as zero is a false alarm |
| `null` renders as text, never as `0` | The same false alarm at the row level |
| Severity order, not magnitude order | Magnitude order inverts the priority signal |
| Counts are open findings only | Resolved findings would overstate current risk |
| Chart always paired with visible counts | Distribution and quantity are different questions |
| Clean state names the number of websites | An unqualified all-clear is ambiguous |
| At most one banner, by priority | Priorities are sequential dependencies |
| Quota widget prevents the quota error | The API exposes quotas so the client can disable |
| Failed scans shown with their reason | The user needs to know; history is permanent |
| Determinate scan progress | 30 seconds of spinner reads as hung |
| Progress announcements throttled | Fifteen per scan is unusable with a screen reader |
| Failed widgets keep their frame | Prevents grid reflow |
| Fixed-height chart containers | Lazily loaded charts shift the page |
| Mobile lists shorten | Endless scrolling is not a dashboard |

---

# 16. Summary

The dashboard answers one question — what needs my attention — and its six widgets are ordered as the answer: a single blocking action if one exists, then the portfolio score, the open findings, whether the user has capacity to act, where to start, what happened, and where one fix helps several sites.

Every number comes from an endpoint that already computed it. `../04_API/projects.md` §9.4 builds summaries from denormalized columns that workers maintain precisely so the dashboard does not aggregate scan history at request time, and assembling these figures client-side would make the screen both slow and liable to disagree with the reports generated from the same data.

Two rules protect the screen from making a false statement about security posture. Websites that have never been scanned are excluded from the portfolio average and reported separately, because counting them as zero would present an incompletely onboarded portfolio as a critically insecure one. And the clean state names how many websites are clean as of their latest scans, because an unqualified "no open findings" is ambiguous between thorough and unmeasured.

The quota widget exists to prevent an error rather than to display a number. `../04_API/users.md` §8 exposes quota consumption specifically so the interface can disable the scan control with an explanation and an upgrade path, and a `429 scan_quota_exceeded` reaching the user means the client failed to prevent an action it already knew would fail.

Finally, at most one banner appears, because the banner priorities are sequential dependencies: an unverified email blocks website creation, which blocks verification, which blocks scanning, which is what produces findings. Showing a lower-priority prompt while a higher one blocks it would ask the user to do something they cannot yet do.

---

# 17. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `DESIGN_SYSTEM.md`
- `THEMING.md`
- `TABLES.md`
- `ERROR_BOUNDARIES.md`
- `PERFORMANCE.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `WEBSITE_PAGE.md`
- `FINDINGS_PAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/projects.md`
- `../04_API/websites.md`
- `../04_API/scans.md`
- `../04_API/users.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Dashboard specification |
