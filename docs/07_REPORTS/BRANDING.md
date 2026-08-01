# InspectWP - Report Branding

**Project:** InspectWP  
**Document:** Report Branding  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the visual identity of InspectWP reports: logo placement, colour, typography, cover pages, footers, and the Phase 2 white-label capability.

The report palette is the application palette. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 restricts colour to severity and keeps the default identity monochrome, and `../05_FRONTEND/DESIGN_SYSTEM.md` §3.1 applies that to the interface. A report that introduced its own colour language would break the continuity a user experiences moving from screen to document — and would spend the colour channel that severity depends on.

One constraint governs the Phase 2 work and is worth stating first: brand colour may never override a severity token. `../04_API/reports.md` §13 and `../05_FRONTEND/THEMING.md` §11.2 both fix it, and §10.4 below explains why it is not negotiable.

---

# 2. Scope

## In Scope

- The report palette
- Logo and mark placement
- Typography per format
- Cover pages per report type
- Headers and footers
- Attribution
- Themes
- Phase 2 white-label
- Phase 2 client branding

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Application design system | `../05_FRONTEND/DESIGN_SYSTEM.md` |
| Application theming | `../05_FRONTEND/THEMING.md` |
| Report structure | The type documents |
| Format rendering | `HTML_REPORT.md`, `PDF_REPORT.md` |
| Sharing controls | `SHARING.md` |

---

# 3. Principles

## 3.1 The Report Looks Like the Application

A user who reads findings on screen and then in a PDF should recognize one product. Same severity badges, same neutral surfaces, same typographic hierarchy, same spacing rhythm.

## 3.2 Colour Communicates Severity and Nothing Else

`../05_FRONTEND/DESIGN_SYSTEM.md` §3.2 states it, and it applies with more force in a report than on screen: a 40-page monochrome document where the only colour is a severity badge lets a reader find critical findings by flipping pages.

## 3.3 The Document Is the Content, Not the Brand

`../00_OVERVIEW/00_PROJECT_VISION.md` §9 prioritizes usability over visual effects and calls for minimal distractions.

A report is read by someone with a security problem. Branding identifies who produced the document and then gets out of the way.

## 3.4 Print Is the Constraint

Every branding decision is evaluated on paper first. A tinted header that looks refined on screen prints as a grey band; a coloured cover consumes ink and looks worse monochrome.

`PDF_REPORT.md` §11.2 removes background fills in print, and §5 below chooses fonts on print legibility rather than screen character.

---

# 4. The Palette

## 4.1 Neutral Surfaces

| Token | Value | Use |
|-------|-------|-----|
| `--report-bg` | `#ffffff` | Page |
| `--report-fg` | `#18181b` | Body text |
| `--report-muted` | `#71717a` | Metadata, captions |
| `--report-border` | `#e4e4e7` | Hairline rules |
| `--report-border-strong` | `#d4d4d8` | Table borders |
| `--report-subtle` | `#fafafa` | Table header, code block |

Aligned with the light-mode tokens in `../05_FRONTEND/DESIGN_SYSTEM.md` §4.1.

## 4.2 Severity

| Severity | Foreground | Background |
|----------|-----------|------------|
| `critical` | `#b91c1c` | `#fef2f2` |
| `high` | `#c2410c` | `#fff7ed` |
| `medium` | `#b45309` | `#fffbeb` |
| `low` | `#1d4ed8` | `#eff6ff` |
| `info` | `#52525b` | `#f4f4f5` |

## 4.3 The `low` Break Is Preserved

`../05_FRONTEND/DESIGN_SYSTEM.md` §4.3 breaks the severity ramp at `low` with a cool hue rather than continuing a five-step warm gradient, because the two lowest levels are the ones a user most needs to distinguish from actionable ones and a warm ramp collapses exactly there.

That reasoning is stronger in print. A five-step warm ramp reproduced on an office inkjet, or photocopied, becomes four indistinguishable oranges — and `HTML_REPORT.md` §11.3 makes greyscale a release test precisely because reports are printed monochrome routinely.

## 4.4 Outcome Colours

| Token | Value | Use |
|-------|-------|-----|
| `--report-resolved` | `#15803d` | Resolved findings in a Verification report |
| `--report-destructive` | `#b91c1c` | Reappeared findings |

The two enumerated exceptions from `../05_FRONTEND/DESIGN_SYSTEM.md` §4.6, adapted. `VERIFICATION_REPORT.md` §9.1 and §9.2 are the only sections that use them.

`--report-destructive` shares the `critical` hue, because both mean consequences.

## 4.5 Nothing Else Is Coloured

| Element | Treatment |
|---------|-----------|
| Section headings | Neutral |
| Table headers | Neutral on `--report-subtle` |
| Links | Neutral, underlined |
| Code blocks | Neutral text, bordered |
| Score and grade | Neutral |
| Trend arrows | Neutral |
| Cover | Neutral, except severity counts |
| Footer | Neutral |

## 4.6 Scores Are Neutral

`../05_FRONTEND/DESIGN_SYSTEM.md` §10.3 keeps them uncoloured, and the report follows.

A green 82 and a red 34 would introduce a second colour scale competing with severity, and would imply a mapping between score bands and severity levels that does not exist. `EXECUTIVE_REPORT.md` §5.1 prints the grade scale instead, which conveys the interpretation without a second palette.

## 4.7 Contrast

| Pair | Ratio |
|------|------:|
| `--report-fg` on `--report-bg` | 15.9:1 |
| `--report-muted` on `--report-bg` | 4.9:1 |
| Critical fg on critical bg | 6.8:1 |
| High fg on high bg | 6.2:1 |
| Medium fg on medium bg | 5.9:1 |
| Low fg on low bg | 6.4:1 |
| Info fg on info bg | 7.2:1 |

All meet WCAG AA. `../05_FRONTEND/ACCESSIBILITY.md` §12.2 asserts these in CI, and the report palette is included in that suite.

---

# 5. Typography

## 5.1 Per Format

| Format | Sans | Mono |
|--------|------|------|
| HTML | System stack | System mono stack |
| PDF | DejaVu Sans, embedded | DejaVu Sans Mono, embedded |

## 5.2 The Divergence From the Application Is Deliberate

`../05_FRONTEND/DESIGN_SYSTEM.md` §5.1 uses Inter and JetBrains Mono.

| Format | Why Not Inter |
|--------|---------------|
| HTML | `HTML_REPORT.md` §3.3 — embedding bloats every file; referencing breaks self-containment |
| PDF | `PDF_REPORT.md` §9.3 — DejaVu covers Latin Extended, Cyrillic, and Greek |

A report may render a website name in a non-Latin script or an internationalized domain, and a font substitution mid-document is worse than a font that is not the brand face.

## 5.3 Scale

| Element | HTML | PDF |
|---------|-----:|----:|
| Body | 15px | 11pt |
| Small | 13px | 9pt |
| Code | 14px | 9.5pt |
| Heading 3 | 17px | 12pt |
| Heading 2 | 20px | 14pt |
| Heading 1 | 26px | 18pt |
| Report title | 32px | 22pt |
| Cover score | 64px | 42pt |

## 5.4 Monospace Marks Verbatim Content

Rule identifiers, Knowledge Base identifiers, header names, URLs, configuration, evidence excerpts, checksums, and versions.

`../05_FRONTEND/DESIGN_SYSTEM.md` §5.4 gives the reasoning: monospace signals "this is the literal value" and makes character-level differences visible. In a report a reader may be transcribing a configuration directive, and `PDF_REPORT.md` §9.6 sets code half a point larger for that reason.

## 5.5 Tabular Numerals in Tables

Scores, counts, durations, and file sizes use `font-variant-numeric: tabular-nums`.

A ragged column of proportional digits is slow to compare, which defeats the purpose of a table.

---

# 6. Logo and Mark

## 6.1 Placement

| Location | Mark | Size |
|----------|------|-----:|
| Cover | Full wordmark | 32mm wide, PDF |
| PDF footer | Text mark | 9pt |
| HTML footer | Text mark | 13px |
| Metadata section | None | — |

## 6.2 Monochrome, Drawn With `currentColor`

```svg
<svg viewBox="0 0 240 40" fill="currentColor" role="img" aria-label="InspectWP">
  <!-- wordmark paths -->
</svg>
```

`../05_FRONTEND/THEMING.md` §11.1 uses the same approach in the application.

A monochrome mark drawn with `currentColor` needs no colour variant, prints cleanly, photocopies, and cannot clash with a severity badge. It is also consistent with the monochrome identity rather than an exception to it.

## 6.3 Inline SVG, Never a Raster

`HTML_REPORT.md` §3.1 forbids remote images, and a base64 raster would add weight and blur at print resolution.

## 6.4 The Mark Appears Twice, Not Throughout

Cover and footer. No watermark, no per-section mark, no repeated header logo.

`../00_OVERVIEW/00_PROJECT_VISION.md` §9's call for minimal distraction applies, and a watermark behind body text reduces legibility for no benefit.

---

# 7. Headers and Footers

## 7.1 PDF Running Elements

```
example.com · Technical Security Report                    31 July 2026
─────────────────────────────────────────────────────────────────────

[ content ]

─────────────────────────────────────────────────────────────────────
InspectWP · Scan #26                                     Page 8 of 34
```

`PDF_REPORT.md` §6 specifies the contents and the two-pass render that resolves `Page N of M`.

## 7.2 Every Page Identifies the Report

`PDF_REPORT.md` §6.2 gives the reason: a printed report is photocopied, filed, and separated, and a loose page must be attributable to a specific assessment of a specific website.

## 7.3 HTML Footer

```
┌──────────────────────────────────────────────────────────────┐
│  InspectWP  ·  Technical Security Report                       │
│  example.com  ·  Scan #26  ·  31 July 2026                     │
│                                                               │
│  Report 1.0  ·  generator 1.0.3  ·  scanner 1.0.0              │
│  sha256:9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c…                       │
└──────────────────────────────────────────────────────────────┘
```

HTML has no running footer, so the document footer carries the identifying information once.

## 7.4 The Footer Is the White-Label Surface

Phase 2 replaces the mark here and on the cover. `../03_DATABASE/reports.md` §19 lists white-label branding among Phase 2 report extensions, and §10 below specifies it.

---

# 8. Attribution

## 8.1 The Block

```
Prepared by    Priya Sharma
               Sharma Digital
Generated      31 July 2026 11:43 UTC
```

## 8.2 Fields

| Field | Source | Fallback |
|-------|--------|----------|
| Name | `profile.identity.display_name` | Omitted |
| Organization | `profile.identity.company_name` | Omitted |
| Role | `profile.identity.job_title` | Omitted |
| Timestamp | Generation time in the profile's zone | UTC |

`../04_API/profile.md` §4.2 notes that `job_title` and `company_name` exist for report attribution, and `../05_FRONTEND/SETTINGS_PAGE.md` §4.2 explains that helper text in the settings form so a user asked for their job title understands why.

## 8.3 Missing Fields Are Omitted, Not Labelled

A profile with no company name produces a block with no organization line.

`Company: —` adds a row conveying nothing. `../05_FRONTEND/WEBSITE_PAGE.md` §4.5 applies the same rule to undetected infrastructure.

## 8.4 No Email, No Identifier

`JSON_REPORT.md` §6.4 makes the same choice: the export attributes without exposing an account.

A report leaves the organization. An email address in a footer is contact information the author may not have intended to publish, and `../06_AI/PRIVACY.md` §4.2 classifies it as identifying.

## 8.5 The Timestamp Is Labelled With Its Zone

`31 July 2026 11:43 UTC` rather than a bare time.

`TECHNICAL_REPORT.md` §6.2 notes that a report read in another zone must be unambiguous, and `STORAGE.md` §5 records the consequence: two reports of one scan generated by users in different zones legitimately differ in bytes and therefore in checksum.

---

# 9. Cover Pages

## 9.1 One Layout, Three Variants

```
┌──────────────────────────────────────────────────────────────┐
│                                                              │
│                     [ mark, 32mm ]                            │
│                                                              │
│                                                              │
│                    [ report title ]                           │
│                                                              │
│                       [ domain ]                              │
│                                                              │
│                    [ scan context ]                           │
│                                                              │
│                                                              │
│                  [ headline metric ]                          │
│                                                              │
│                   [ severity line ]                           │
│                                                              │
│                                                              │
│                   [ attribution ]                             │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

## 9.2 Per Type

| Slot | Technical | Executive | Verification |
|------|-----------|-----------|--------------|
| Title | Technical Security Report | Security Assessment Summary | Verification Report |
| Scan context | Scan #26 · 31 July 2026 | 31 July 2026 | Scan #24 → #26 |
| Headline metric | Score 82 · B | Grade B | Score 79 → 82 ▲ +3 |
| Severity line | 14 findings · 1 critical · 3 high | Medium risk · Action required | 2 resolved · 2 introduced · 12 still present |

## 9.3 Each Cover Answers Its Own Question

| Type | Question |
|------|----------|
| Technical | How bad, and how much work? |
| Executive | Should we act? |
| Verification | Did the fix work? |

`EXECUTIVE_REPORT.md` §5.1 leads with the grade because a letter is immediately interpretable. `TECHNICAL_REPORT.md` §5.1 shows the score because a developer is oriented by it. `VERIFICATION_REPORT.md` §6.1 shows the delta because the change is the subject.

## 9.4 Executive Covers Carry No Scan Number

`EXECUTIVE_REPORT.md` §5.3 omits it: an executive reader has no use for a sequence number, and its presence invites a question about scans 1 through 25.

## 9.5 The Cover Is Neutral Except for Severity

The score, grade, and title are neutral. Severity counts carry colour.

On a Verification cover the score change uses a neutral arrow, per `VERIFICATION_REPORT.md` §6.3 — a green improvement indicator would be a non-severity colour.

## 9.6 No Decorative Graphics

No background image, no gradient, no illustration.

A security report cover with a stock photograph of a padlock is the visual language of a product that has nothing to say. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 names Stripe, Vercel, GitHub, and Linear as references, and none of them decorate a document.

---

# 10. Phase 2 — White-Label

**Not implemented.** `../03_DATABASE/reports.md` §19 lists it among Phase 2 report extensions, and `../04_API/profile.md` §13 anticipates a `branding` preference group.

## 10.1 What It Replaces

| Element | Phase 1 | White-Label |
|---------|---------|-------------|
| Cover mark | InspectWP wordmark | Customer logo |
| PDF footer mark | InspectWP | Customer name |
| HTML footer mark | InspectWP | Customer name |
| Accent | None | Customer accent, within limits |
| Attribution | Profile fields | Profile fields, unchanged |

## 10.2 It Applies to Reports, Not the Application

`../05_FRONTEND/THEMING.md` §11.2 fixes this: branding applies to reports, never to the application.

A client-branded report is a legitimate agency requirement. A client-branded application would mean an agency's customer believes InspectWP is the agency's own tool, which is a different product decision entirely and one nobody has made.

## 10.3 Logo Constraints

| Constraint | Value |
|------------|------:|
| Formats | SVG, PNG |
| Maximum file size | 200 KB |
| Aspect ratio | Between 1:1 and 6:1 |
| Minimum height | 40px |
| Monochrome variant | Recommended, not required |

`../04_API/reports.md` §13 requires the logo to be constrained in aspect ratio and file size so report layout remains predictable. A 12:1 banner logo would break the cover; a 2 MB PNG would inflate every artifact.

## 10.4 Brand Colour Cannot Override Severity

The single non-negotiable constraint.

`../04_API/reports.md` §13 and `../05_FRONTEND/THEMING.md` §11.2 both fix it. A brand accent may appear on the cover rule, on section dividers, and in the footer. It may never be applied to a severity badge, a severity count, a score, or a risk indicator.

`../05_FRONTEND/THEMING.md` §9.2 makes the same restriction on the application's accent colour, and gives the concrete failure: the `amber` accent overlaps the medium-severity hue, so an accent-coloured badge would be indistinguishable from a severity badge.

A brand palette is arbitrary — a customer's brand red would collide with critical. Excluding severity from branding is what keeps the risk signal readable in a branded document.

## 10.5 Brand Colour Is Contrast-Validated on Upload

A brand colour used for text must meet AA against the report background, and one used as a background must meet AA with the report foreground.

`../05_FRONTEND/THEMING.md` §11.2 requires validation on upload. A branded report that is unreadable is worse than an unbranded one, and the customer who uploaded the colour is not the person who will read the document.

## 10.6 A Neutral Fallback

A customer who supplies a logo and no colour gets the Phase 1 neutral palette with their logo. That is the expected common case, and it is a complete result rather than a degraded one.

---

# 11. Phase 2 — Client Branding

**Not implemented.** A step beyond white-label: an agency branding a report for *their client* rather than for themselves.

## 11.1 The Distinction

| Mode | Mark | Attribution |
|------|------|-------------|
| Phase 1 | InspectWP | The generating user |
| White-label | The agency | The generating user |
| Client branding | The agency's client | The agency, as preparer |

## 11.2 Attribution Must Remain Truthful

A report branded with a client's logo must still state who prepared it.

```
Prepared by    Sharma Digital
For            Client A
```

A document carrying only the client's mark would imply the client performed the assessment. `../00_OVERVIEW/00_PROJECT_VISION.md` §4's requirement that findings never be exaggerated extends to provenance: a report should not misrepresent who produced it.

## 11.3 It Requires the Team Model

Client branding is per-website or per-project rather than per-user, which requires the project-level branding that arrives with Team Workspaces in `../00_OVERVIEW/02_ROADMAP.md` Phase 2.

`../04_API/projects.md` §15 anticipates a project `branding` object.

---

# 12. Themes

## 12.1 Reports Have One Theme

Light only. No dark mode, no theme selection.

`HTML_REPORT.md` §6.6 gives the reasons: `prefers-color-scheme` would produce a document that looks different for sender and recipient, and a dark-background report printed on paper wastes ink and reads badly.

`../05_FRONTEND/THEMING.md` §11.1 makes the same choice for email templates.

## 12.2 The Profile Theme Does Not Apply

A user with dark mode set in `../04_API/profile.md` §3.2 still generates light reports.

`../04_API/profile.md` §9 makes preferences presentational, and a report is an artifact rather than a view. A dark PDF handed to a client would be a surprising deliverable.

## 12.3 High Contrast Is Not a Report Mode

`../05_FRONTEND/THEMING.md` §8 offers high contrast in the application as an accessibility modifier.

The report palette already meets AA throughout (§4.7), and a second palette would double the verification matrix for a document that is frequently printed — where paper contrast is fixed regardless.

A reader needing higher contrast prints, zooms, or uses the application, where the modifier exists.

## 12.4 The Profile's Font Scale Does Not Apply

`../05_FRONTEND/THEMING.md` §7.3 scales the application's root font size.

A report's typography is chosen for print legibility at a fixed page size, and scaling it would change pagination — invalidating the contents page numbers that `PDF_REPORT.md` §3.2 resolves in a second render pass.

A reader zooms the PDF, which is the correct mechanism for a fixed-layout document.

---

# 13. Branding Rules

| Rule | Rationale |
|------|-----------|
| The report palette is the application palette | One product across screen and paper |
| Colour communicates severity only | A monochrome document makes a badge findable |
| The `low` cool-hue break is preserved | A warm ramp collapses in print and greyscale |
| Scores are neutral | A second scale would compete with severity |
| Contrast meets AA and is asserted in CI | Manual verification decays |
| Typography diverges from the application per format | Self-containment and script coverage |
| Monospace marks verbatim content | Readers transcribe configuration |
| The mark appears on cover and footer only | No watermark, no per-section repetition |
| The mark is monochrome inline SVG | Prints, photocopies, cannot clash |
| Every PDF page identifies the report | Loose pages must be attributable |
| Attribution omits missing fields | A labelled blank conveys nothing |
| Attribution carries no email or identifier | The report leaves the organization |
| Timestamps are labelled with their zone | Readers are in other zones |
| Each cover answers its own type's question | Different readers, different first need |
| No decorative graphics | A padlock photograph says nothing |
| White-label applies to reports, never the application | Otherwise the product identity is wrong |
| Logo constrained in ratio and size | Layout must stay predictable |
| **Brand colour never overrides severity** | An arbitrary brand palette would collide |
| Brand colour is contrast-validated on upload | The uploader is not the reader |
| Client branding must keep truthful attribution | A report must not misrepresent its author |
| Reports are light only | Sender and recipient must see one document |
| Profile theme, contrast, and font scale do not apply | An artifact is not a view; scaling breaks pagination |

---

# 14. Summary

Report branding is the application's design system applied to a document that will be printed. Neutral surfaces, hairline rules, whitespace-driven hierarchy, and colour reserved exclusively for severity — which pays off more in a 40-page document than on a screen, because a reader can find critical findings by flipping pages.

Typography deliberately diverges from the application's Inter and JetBrains Mono, for a different reason in each format. HTML uses a system stack because embedding a font would bloat every file while referencing one would break the self-containment that lets a report open offline. PDF embeds DejaVu because it covers the Latin Extended, Cyrillic, and Greek ranges a website name may need, and because an unembedded font is substituted by the reader's viewer — which shifts pagination and leaves the contents page numbers pointing at the wrong pages.

The Phase 2 white-label constraint that matters is that brand colour may never override a severity token. A customer's brand palette is arbitrary and a brand red would collide with critical — and `../05_FRONTEND/THEMING.md` §9.2 already demonstrates the failure with the application's `amber` accent overlapping medium severity. Excluding severity from branding entirely is what keeps the risk signal readable in a branded document, and brand colours are contrast-validated on upload because the person choosing the colour is not the person who will read the report.

Reports have one theme, and the profile's theme, contrast mode, and font scale do not apply to them. A report is an artifact rather than a view: a dark PDF handed to a client is a surprising deliverable, and a scaled font would change pagination and invalidate the contents page numbers that `PDF_REPORT.md` resolves in a second render pass.

---

# 15. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `TECHNICAL_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `VERIFICATION_REPORT.md`
- `STORAGE.md`
- `SHARING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../04_API/reports.md`
- `../04_API/profile.md`
- `../04_API/projects.md`
- `../05_FRONTEND/DESIGN_SYSTEM.md`
- `../05_FRONTEND/THEMING.md`
- `../05_FRONTEND/ACCESSIBILITY.md`
- `../05_FRONTEND/SETTINGS_PAGE.md`
- `../05_FRONTEND/WEBSITE_PAGE.md`
- `../06_AI/PRIVACY.md`
- `../03_DATABASE/reports.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Report Branding specification |
