# InspectWP - Verification Report

**Project:** InspectWP  
**Document:** Verification Report  
**Report Type:** `verification`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the Verification Report — the document that answers "did the fix work, and what else changed?".

`../03_DATABASE/reports.md` §5 describes it as showing changes between two scan sessions, and §9 lists its sections: previous scan summary, current scan summary, fixed issues, remaining issues, newly introduced issues, and security score comparison.

Its defining property is that it renders a classification it does not compute. `../04_API/reports.md` §6.3 builds it from the same server-side comparison logic that drives the dashboard, and `REPORT_ENGINE.md` §5.3 loads the four groups rather than deriving them. That is what guarantees a report and the screen a user was just looking at cannot disagree — and disagreement here would be worse than in any other report, because the whole document is a claim about what changed.

---

# 2. Scope

## In Scope

- Audience and purpose
- The four comparison groups
- Score comparison
- Persistence and recurrence
- Timeline
- Verification-scan-specific behaviour
- Rule set change handling
- AI narrative
- Layout

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Comparison computation | `../04_API/scans.md` §11 |
| Generation pipeline | `REPORT_ENGINE.md` |
| Format rendering | `HTML_REPORT.md`, `PDF_REPORT.md`, `JSON_REPORT.md` |
| Other report types | `TECHNICAL_REPORT.md`, `EXECUTIVE_REPORT.md` |
| AI narrative content | `../06_AI/REPORT_GENERATION.md` §8 |

---

# 3. Audience

Whoever requested the verification, and whoever asked for the fix.

| Reader | Question |
|--------|----------|
| Developer who applied the fix | Did it take effect? |
| Agency reporting to a client | Can I show progress? |
| Stakeholder who authorized work | Was the work effective? |
| Auditor reviewing remediation | Is there a record of the change? |

## 3.1 It Serves Two Audiences at Once

Unlike the Technical and Executive reports, this one is read by both a developer and a stakeholder — because "did the fix work" is a question both ask.

The document resolves that by keeping the comparison groups readable without technical detail while retaining rule identifiers and enough specificity for a developer to act. It carries no evidence blocks, which is what keeps it short enough for both.

## 3.2 It Is Available in Every Format to Every Plan

`../04_API/reports.md` §6.4 makes it available as HTML, PDF, and JSON on any plan.

Unlike the Executive report, it is not gated. Verification is the closing step of the remediation loop that `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §6 describes, and gating the record of a completed fix behind a paid plan would break the loop the product is built around.

---

# 4. The Four Groups

`../04_API/scans.md` §11.4 defines the classification, comparing by `rule_id` rather than by `finding_id` because Finding Instances are per-scan and immutable — the same issue produces a different identifier on every scan.

| Group | Definition |
|-------|-----------|
| Resolved | Open in the baseline, absent in the current scan |
| Introduced | Absent in the baseline, present now, never seen before on this website |
| Reappeared | Present now, absent in the baseline, previously resolved on this website |
| Still present | Present in both |

## 4.1 Reappeared Is Its Own Group

`../04_API/scans.md` §11.4 keeps it separate from Introduced, and `../03_DATABASE/finding_instances.md` §9 treats "Reappeared" as a distinct verification outcome.

A reappearance means a fix was undone, which usually indicates a deployment or configuration process problem rather than an unknown weakness. Merging it into Introduced would hide a regression among new discoveries, and the regression is frequently the more actionable of the two.

## 4.2 The Groups Are Rendered, Not Derived

`REPORT_ENGINE.md` §7.4 forbids templates from filtering or sorting, and §5.3 loads the comparison rather than computing it.

`../04_API/reports.md` §6.3 states the reason: one implementation guarantees the report and the dashboard agree. A generator that classified findings itself would eventually diverge from `GET /scans/{scan_id}/comparison`, and a user seeing different numbers in a report and on screen has no way to tell which is correct.

---

# 5. Section Order

```
1.  Cover page
2.  Verification outcome
3.  Score comparison
4.  Resolved
5.  Reappeared                          if any
6.  Introduced                           if any
7.  Still present
8.  Remediation timeline
9.  Next steps
10. Report metadata
```

## 5.1 Resolved Comes First

The reader applied a fix and wants to know whether it worked.

Leading with what remains open would answer a question they did not ask, and would make a successful verification read as a failure. `../00_OVERVIEW/00_PROJECT_VISION.md` §4's accuracy requirement runs both ways: understating progress is as much a distortion as overstating security.

## 5.2 Reappeared Precedes Introduced

A regression is more urgent than a new discovery, because it means something that was working has stopped. Placing it above Introduced reflects that.

## 5.3 Empty Groups Are Omitted

A verification with no reappearances omits section 5 entirely. `REPORT_ENGINE.md` §6.5 decides presence at build time.

A section headed "Reappeared (0)" invites the reader to look for something that is not there. The summary in section 2 already states that none reappeared.

---

# 6. Cover Page

```
┌──────────────────────────────────────────────────────────────┐
│                                                              │
│                        [ InspectWP ]                         │
│                                                              │
│                                                              │
│                 Verification Report                          │
│                                                              │
│                      example.com                             │
│                                                              │
│              Scan #24  →  Scan #26                            │
│              30 July  →  31 July 2026                         │
│                                                              │
│                                                              │
│                  2 issues resolved                           │
│                  2 issues introduced                          │
│                 12 issues still present                       │
│                                                              │
│                  Score  79  →  82   ▲ +3                      │
│                                                              │
│                                                              │
│              Prepared by  Priya Sharma                       │
│                           Sharma Digital                      │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

## 6.1 The Cover States the Delta

Both scan numbers, both dates, all four counts, and the score change.

A reader who sees only the cover has the answer. `TECHNICAL_REPORT.md` §5.1 applies the same principle for a different question — a report forwarded by email should be triageable from its first page.

## 6.2 Both Scan Numbers Appear

Unlike `EXECUTIVE_REPORT.md` §5.3, which omits the scan number as irrelevant to its reader.

Here the two scan numbers are the subject. `Scan #24 → Scan #26` tells a reader that scan 25 also occurred and was not the baseline, which is information they may want to ask about.

## 6.3 The Score Change Is Neutral in Colour

`▲ +3` with a neutral arrow.

`../05_FRONTEND/DESIGN_SYSTEM.md` §10.3 keeps scores neutral, and `../05_FRONTEND/ACCESSIBILITY.md` §8.2 makes trend direction carried by the arrow and the sign rather than by colour. A green improvement indicator would be a non-severity colour, and `BRANDING.md` §4 applies the same restriction throughout the report.

---

# 7. Verification Outcome

```
┌──────────────────────────────────────────────────────────────┐
│  Verification Outcome                             ✨ AI       │
│                                                               │
│  Two of the issues from the previous scan have been resolved,    │
│  including the missing Secure cookie attribute. The security    │
│  score improved from 79 to 82. One critical issue remains        │
│  open and has now been present across four consecutive scans.    │
│                                                               │
│  ⚠ Two new high-severity issues appeared since the previous      │
│    scan: an insecure CORS configuration and an enabled TRACE     │
│    method. Both relate to server configuration and may have      │
│    been introduced by a recent deployment.                       │
│                                                               │
│  Generated by llama3.1:8b from the comparison in this report      │
└──────────────────────────────────────────────────────────────┘
```

## 7.1 The Regression Note Is a Distinct Block

`../06_AI/AI_SUMMARIES.md` §8.2 makes `regression_note` a separate field, and §8.4 of that document explains why: a Verification Report exists to answer "did the fix work", and a report that answered yes while two new high-severity issues appeared would be technically accurate and practically misleading.

Rendering it as a visually distinct block with a warning marker means it cannot be skimmed past.

## 7.2 It Is Null When Nothing Regressed

A verification with no introduced or reappeared findings renders the outcome statement alone. The block is absent rather than saying "no regressions".

## 7.3 The Narrative Describes Groups It Was Given

`../06_AI/AI_SUMMARIES.md` §8.5 and `../06_AI/CONTEXT_ENGINE.md` §6.3 both supply the comparison to the AI rather than the underlying findings.

The model states what changed; it does not decide what changed. `../06_AI/HALLUCINATION_PREVENTION.md` §6.5 validates that the numbers in the narrative match the supplied comparison.

## 7.4 Deterministic Fallback

Without AI, the section renders assembled counts:

```
Comparing scan #24 (30 July 2026) with scan #26 (31 July 2026):

2 issues resolved
2 issues introduced
0 issues reappeared
12 issues still present

The security score changed from 79 to 82.
```

`../04_API/RATE_LIMITING.md` §9.2 requires that AI failure never block a report, and this type's fallback is straightforward because the substance is numeric.

---

# 8. Score Comparison

```
┌──────────────────────────────────────────────────────────────┐
│  Score Comparison                                             │
│                                                               │
│                  Scan #24        Scan #26      Change          │
│  ──────────────────────────────────────────────────────       │
│  Score              79              82           +3            │
│  Grade               C               B            ▲            │
│  Risk level      Medium          Medium            —            │
│                                                               │
│  Critical            1               1             0            │
│  High                3               4            +1            │
│  Medium              6               6             0            │
│  Low                 5               4            −1            │
│  Info                0               0             0            │
│  ──────────────────────────────────────────────────────       │
│  Total              15              14            −1            │
│                                                               │
│  Checks executed    47              47                          │
│  Rule set     2026.07.1       2026.07.1                         │
└──────────────────────────────────────────────────────────────┘
```

## 8.1 Severity Counts Are Compared per Level

An aggregate improvement can conceal a severity increase. This scan resolved one low finding and gained one high finding — a net decrease in count and a worse security position.

`../04_API/scans.md` §11.3 returns `severity_delta` per level for exactly this reason, and presenting only totals would hide the movement that matters.

## 8.2 The Rule Set Version Is Shown for Both Scans

Because a difference changes how the comparison should be read. §11 below covers it.

## 8.3 Check Counts Are Shown for Both

A verification scan runs fewer checks than a full scan — `../02_SCANNER/RULE_ENGINE.md` §18 runs only the rules associated with selected findings.

Showing both counts prevents a misreading. §10 covers the case in full.

---

# 9. The Group Sections

## 9.1 Resolved

```
┌──────────────────────────────────────────────────────────────┐
│  Resolved  (2)                                                │
│                                                               │
│  ✓  Missing Secure Flag on Cookie                              │
│     COK-001  ·  High                                            │
│     First detected 24 July 2026  ·  open across 3 scans          │
│     Confirmed resolved by scan #26                              │
│                                                               │
│  ✓  Readme File Accessible                                     │
│     WP-006  ·  Low                                              │
│     First detected 30 July 2026  ·  open across 1 scan           │
│     Confirmed resolved by scan #26                              │
└──────────────────────────────────────────────────────────────┘
```

### 9.1.1 "Confirmed Resolved By" Names the Scan

`../04_API/findings.md` §8.5 makes resolution reachable only through a Verification Scan, and `../05_FRONTEND/FINDINGS_PAGE.md` §10.2 calls the absence of a manual resolve control the most important omission in the interface.

Naming the scan that confirmed it makes the report a record of observed resolution rather than of claimed resolution. That distinction is the product's central commitment, and this line is where the report expresses it.

### 9.1.2 Persistence History Is Included

"Open across 3 scans" tells the reader how long the issue existed, which is the measure of remediation responsiveness a stakeholder or auditor is actually looking for.

`../04_API/findings.md` §3.1 provides `occurrence_count` and `first_detected_at`.

## 9.2 Reappeared

```
┌──────────────────────────────────────────────────────────────┐
│  ⚠ Reappeared  (1)                                            │
│                                                               │
│  ↻  Missing HSTS Header                                        │
│     HDR-001  ·  High                                            │
│     First detected   14 July 2026                               │
│     Resolved         22 July 2026  ·  confirmed by scan #18      │
│     Detected again   31 July 2026  ·  scan #26                   │
│                                                                │
│     This issue was previously confirmed resolved. Its return     │
│     suggests a configuration change was reverted or a            │
│     deployment overwrote the fix.                                │
└──────────────────────────────────────────────────────────────┘
```

### 9.2.1 The Full History Is Shown

First detected, resolved, and detected again — with the scan that confirmed each transition.

A reappearance is only meaningful with its history. Without the dates a reader cannot tell whether the fix survived a week or a day, which is the difference between a process problem and a botched deployment.

### 9.2.2 The Explanatory Sentence Is Deterministic

Not AI-generated. It is a fixed sentence rendered whenever the group is non-empty, because the inference — a resolved finding returning means the fix was undone — is certain rather than a judgement.

`../06_AI/RISK_PRIORITIZATION.md` §5.5 assigns reappearance the highest recurrence factor for the same reason.

## 9.3 Introduced

```
┌──────────────────────────────────────────────────────────────┐
│  Introduced  (2)                                              │
│                                                               │
│  +  Insecure CORS Configuration                                │
│     HDR-008  ·  High  ·  CVSS 7.1                               │
│     First detected 31 July 2026  ·  scan #26                     │
│                                                                │
│     Access-Control-Allow-Origin returns a wildcard alongside    │
│     credentialed requests.                                       │
│                                                                │
│  +  TRACE Method Enabled                                       │
│     SRV-002  ·  High  ·  CVSS 5.3                               │
│     First detected 31 July 2026  ·  scan #26                     │
│                                                                │
│     The server responds to TRACE requests, which can echo        │
│     request headers back to a client.                            │
└──────────────────────────────────────────────────────────────┘
```

### 9.3.1 A One-Line Description, Not Full Guidance

Each introduced finding carries a sentence from the Knowledge Base `summary`, not the full explanation or remediation.

`TECHNICAL_REPORT.md` §10 carries those. This report's job is to identify what changed; a reader who needs to fix a newly introduced finding generates a Technical report or opens the finding.

Including full remediation for two findings would also make the document's length unpredictable — a verification producing eight introduced findings would balloon.

### 9.3.2 New High-Severity Findings Are Emphasized

Introduced findings at high or critical severity render with severity colour and appear first within the group. `../05_FRONTEND/DESIGN_SYSTEM.md` §4.2 restricts colour to severity, so the emphasis is the same mechanism used everywhere else.

## 9.4 Still Present

```
┌──────────────────────────────────────────────────────────────┐
│  Still Present  (12)                                          │
│                                                               │
│  Severity  Finding                        Rule      Scans      │
│  ────────────────────────────────────────────────────────     │
│  ⬢ Crit    Environment File Exposure      FIL-006      4       │
│  ⚠ High    Missing Content-Security-Policy HDR-002      4       │
│  ⓘ Med     Cookie Missing SameSite        COK-003      2       │
│  ⓘ Med     XML-RPC Enabled                WP-003       4       │
│  ⓘ Med     WordPress Version Exposed      WP-002       4       │
│  …                                                            │
│                                                               │
│  4 issues have been open across 4 or more scans.               │
└──────────────────────────────────────────────────────────────┘
```

### 9.4.1 A Table, Because the Count Is Higher

Resolved, reappeared, and introduced groups are typically small and render as blocks. Still-present can be large and renders as a table.

### 9.4.2 The Scan Count Column Is the Point

Ordered by severity then descending scan count, so the oldest unaddressed critical issue is first.

The summary line beneath — "4 issues have been open across 4 or more scans" — is the sentence a stakeholder reads. `../06_AI/RISK_PRIORITIZATION.md` §5.5 raises priority for recurrence because an issue reported four times and not addressed needs surfacing, and this is where the report surfaces it.

---

# 10. Verification Scan Scope

## 10.1 A Verification Scan Runs Fewer Checks

`ADR-012` defines two scan types, and `../02_SCANNER/RULE_ENGINE.md` §18 runs only the rules associated with selected findings during a verification scan.

## 10.2 The Report Must Say So

```
┌──────────────────────────────────────────────────────────────┐
│  ⓘ  Scan #26 was a verification scan and re-checked 3 of 47    │
│     available checks: FIL-006, HDR-002, COK-001.                │
│                                                                │
│     Findings from other checks are shown as recorded in         │
│     scan #24 and were not re-tested.                            │
└──────────────────────────────────────────────────────────────┘
```

## 10.3 This Is the Most Important Qualification in the Document

Without it, a Verification Report from a targeted scan reads as a full re-assessment.

A user who verified one finding, received a report showing twelve still present, and concluded those twelve had been re-confirmed would be wrong — eleven of them were carried forward from the baseline, untested. `../04_API/scans.md` §11.5 applies the same principle to rule set changes, and `../05_FRONTEND/TABLES.md` §9.4 to qualified all-clears: an unqualified statement about scope is a misleading statement.

## 10.4 Untested Findings Are Marked in the Table

```
│ ⬢ Crit    Environment File Exposure      FIL-006      4   ✓    │
│ ⚠ High    Missing Content-Security-Policy HDR-002      4   ✓    │
│ ⓘ Med     XML-RPC Enabled                WP-003       4   —    │
```

A checkmark marks re-tested findings; a dash marks carried-forward ones. The legend accompanies the table.

## 10.5 Full Scans Carry No Qualification

When both scans are full scans, section 10 is omitted — every check ran in both, and the comparison is complete.

`../04_API/scans.md` §5.1 makes `full_scan` the default, so this is the common case.

---

# 11. Rule Set Changes

## 11.1 The Notice

```
┌──────────────────────────────────────────────────────────────┐
│  ⓘ  These scans used different rule sets.                      │
│                                                                │
│     Scan #24    2026.06.1                                       │
│     Scan #26    2026.07.1                                       │
│                                                                │
│     2 checks present in the earlier scan are no longer          │
│     available and are not counted as resolved:                   │
│     INF-006, DNS-005                                            │
│                                                                │
│     1 check is new in this rule set and had no baseline:         │
│     HDR-009                                                      │
└──────────────────────────────────────────────────────────────┘
```

## 11.2 Removed Rules Are Not Resolutions

`../04_API/scans.md` §11.5 sets `rule_set_changed` and populates `rules_no_longer_available` rather than counting removed rules as resolved.

Silently reporting a removed check as a fix would tell the user they solved a problem they never touched — and in a document whose purpose is to record remediation, a false resolution is the worst available error.

## 11.3 New Rules Are Not Regressions

A check introduced in the current rule set has no baseline, so a finding from it is neither introduced nor reappeared in a meaningful sense. It is disclosed in the notice and listed under Introduced with a marker, because it *is* newly reported even though it may have existed all along.

`../05_FRONTEND/WEBSITE_PAGE.md` §8.6 surfaces the same distinction in the application.

---

# 12. Remediation Timeline

```
┌──────────────────────────────────────────────────────────────┐
│  Remediation Timeline                                         │
│                                                               │
│  14 Jul   Scan #18   Score 71   C   ●─────────────────────    │
│  22 Jul   Scan #21   Score 74   C   ────●────────────────     │
│  30 Jul   Scan #24   Score 79   C   ─────────●───────────     │
│  31 Jul   Scan #26   Score 82   B   ───────────────●─────     │
│                                                               │
│           Findings   18 → 16 → 15 → 14                         │
│           Critical    2 →  1 →  1 →  1                         │
└──────────────────────────────────────────────────────────────┘
```

## 12.1 More Than Two Scans

The timeline shows up to six recent completed scans, so a reader sees trajectory rather than a single step.

`../04_API/projects.md` §10.3 provides a `score_timeline`, and `../05_FRONTEND/WEBSITE_PAGE.md` §6.2 renders the equivalent chart in the application.

## 12.2 The Critical Row Is Included Separately

Total findings falling from 18 to 14 while critical stays at 1 is the story the timeline tells.

`EXECUTIVE_REPORT.md` §11.2 makes the same point in prose. A count improving while a critical issue persists is a common pattern, and a timeline showing only totals would present it as steady progress.

## 12.3 Omitted With Fewer Than Three Scans

With only a baseline and a current scan, the timeline adds nothing the score comparison does not already show.

---

# 13. Next Steps

```
┌──────────────────────────────────────────────────────────────┐
│  Next Steps                                       ✨ AI       │
│                                                               │
│  Address the remaining critical environment file exposure,      │
│  which has been open across four scans, then investigate        │
│  whether the recent server configuration change introduced      │
│  the two new issues.                                            │
│                                                               │
│  Generated by llama3.1:8b from the comparison in this report      │
└──────────────────────────────────────────────────────────────┘
```

## 13.1 One Paragraph

`../06_AI/AI_SUMMARIES.md` §8.2 bounds `next_step` at 250 characters.

A Verification Report is a status document. A full prioritized action list belongs in the Technical or Executive report, and duplicating it here would make the document longer without making it more useful.

## 13.2 Deterministic Fallback

```
Next steps

1 critical and 4 high-severity issues remain open. The highest
priority is the environment file exposure (FIL-006), open across
4 scans.

Run a further verification scan once additional changes are
deployed.
```

Assembled from the priority ranking and counts. `../06_AI/RISK_PRIORITIZATION.md` §5 supplies the order.

---

# 14. Report Metadata

```
┌──────────────────────────────────────────────────────────────┐
│  Report Information                                           │
│                                                               │
│  Report              Verification  ·  PDF                       │
│  Report definition   1.0  ·  generator 1.0.3                    │
│  Generated           31 July 2026 11:45:02 UTC                  │
│                                                               │
│  Baseline scan       #24  ·  full scan  ·  30 July 2026          │
│  Current scan        #26  ·  verification scan  ·  31 July 2026  │
│                                                               │
│  Scanner             1.0.0                                      │
│  Rule set            2026.06.1  →  2026.07.1                    │
│  Scoring algorithm   1.0                                        │
│  AI narrative        llama3.1:8b  ·  prompt v1                  │
│                                                               │
│  Checksum            sha256:9b3f1e7c…                            │
└──────────────────────────────────────────────────────────────┘
```

## 14.1 Both Scan Types Are Recorded

The metadata states that the baseline was a full scan and the current scan was a verification scan.

That pairing is what §10 qualifies, and recording it here means the qualification is verifiable from the metadata even if a reader skips section 10.

## 14.2 Rule Set Transition Is Shown

`2026.06.1 → 2026.07.1` rather than a single value, because the comparison spans two.

---

# 15. Verification Report Rules

| Rule | Rationale |
|------|-----------|
| The classification is loaded, never derived | Report and dashboard must agree |
| Reappeared is a distinct group | A regression is not a discovery |
| Reappeared precedes Introduced | Something that was working has stopped |
| Resolved comes first | The reader asked whether the fix worked |
| Empty groups are omitted | A "(0)" heading invites a search |
| The cover states all four counts and the delta | Triageable from the first page |
| Both scan numbers appear | They are the subject |
| Score change is neutral in colour | Colour is reserved for severity |
| The regression note is a distinct block | It must not be skimmed past |
| Severity counts compared per level | A net decrease can hide a severity increase |
| "Confirmed resolved by" names the scan | A record of observed, not claimed, resolution |
| Persistence history is included | The measure of remediation responsiveness |
| Reappearance shows its full history | Distinguishes a process problem from a botched deploy |
| The reappearance explanation is deterministic | The inference is certain, not a judgement |
| Introduced findings carry one sentence, not full guidance | Length must stay predictable |
| Still-present is a table ordered by severity then scan count | Surfaces the oldest unaddressed issue |
| Verification scan scope is qualified prominently | Untested findings must not read as re-confirmed |
| Untested findings are marked in the table | Per-row clarity |
| Removed rules are not counted as resolved | A false resolution is the worst error here |
| New rules are disclosed as having no baseline | Newly reported is not newly introduced |
| The timeline includes a separate critical row | Totals improving while critical persists is common |
| Next steps is one paragraph | This is a status document |
| Deterministic fallbacks for both AI sections | AI failure never blocks a report |
| Both scan types recorded in metadata | Makes the scope qualification verifiable |
| Available in every format to every plan | Verification closes the remediation loop |

---

# 16. Summary

The Verification Report answers whether a fix worked, and it renders a classification it does not compute. `../04_API/reports.md` §6.3 builds it from the same server-side comparison that drives the dashboard, so the document and the screen the user was just looking at cannot disagree — which matters more here than in any other report, because the entire document is a claim about what changed.

Four groups are presented, and keeping Reappeared separate from Introduced is the classification's most useful distinction. A finding that was confirmed resolved and has returned means a fix was undone, which points at a deployment or configuration process rather than at an unknown weakness — and merging the two would bury the more actionable of them among new discoveries. Each reappearance shows its full history, because without the dates a reader cannot tell whether the fix survived a week or a day.

The most important qualification in the document concerns scope. A verification scan re-checks only the rules associated with selected findings, so a report from one shows twelve findings still present while having re-tested three. Without saying so plainly — and marking which rows were re-tested — a reader would conclude that eleven untested findings had been re-confirmed. The same principle governs rule set changes: a check removed from the rule set is disclosed rather than counted as resolved, because in a document whose purpose is to record remediation, telling a user they fixed something they never touched is the worst error available.

Resolution lines name the scan that confirmed them. `../04_API/findings.md` §8.5 makes resolution reachable only through a Verification Scan, and this report is where that commitment becomes a written record: it documents observed resolution rather than claimed resolution, which is the distinction the product's value rests on.

---

# 17. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `TECHNICAL_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `BRANDING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/reports.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/projects.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/DESIGN_SYSTEM.md`
- `../05_FRONTEND/ACCESSIBILITY.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/WEBSITE_PAGE.md`
- `../05_FRONTEND/TABLES.md`
- `../06_AI/REPORT_GENERATION.md`
- `../06_AI/AI_SUMMARIES.md`
- `../06_AI/RISK_PRIORITIZATION.md`
- `../06_AI/CONTEXT_ENGINE.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/finding_instances.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Verification Report specification |
