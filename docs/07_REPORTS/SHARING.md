# InspectWP - Report Sharing

**Project:** InspectWP  
**Document:** Report Sharing  
**Version:** 1.0  
**Status:** Approved — Phase 2 Capability  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how a report is shared with someone who has no InspectWP account.

Sharing is a **Phase 2** capability. `../03_DATABASE/reports.md` §15 lists public share links, expiring links, password protection, client portal sharing, and email delivery as future support, and `../04_API/reports.md` §13 fixes the design constraints in advance.

It is specified now for one reason: the constraints are not implementation details that can be decided later. `../04_API/reports.md` §13 closes with the reasoning — a shared report exposes a customer's security weaknesses to whoever holds the link, and mandatory expiry with immediate revocation is the minimum that makes the feature responsible rather than merely convenient. A sharing feature built without those constraints and hardened afterwards would ship with links that never expire, and those links would still exist years later.

Phase 1 has one sharing mechanism, and it is worth naming: a user downloads a report and emails it. `EXPORTS.md` §5.3 makes filenames descriptive precisely because that is how reports travel today.

---

# 2. Scope

## In Scope

- Why sharing needs its own controls
- The share link model
- Expiry
- Password protection
- Access control and what a recipient can see
- Revocation
- Email delivery
- Audit logging
- Enterprise and client portal sharing
- What is never shareable

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Authenticated download | `EXPORTS.md` §3 |
| Storage and retention | `STORAGE.md` |
| Report contents | The type documents |
| API contract for reports | `../04_API/reports.md` |
| Report presentation in the application | `../05_FRONTEND/REPORT_PAGE.md` §12 |
| Platform authentication | `../04_API/AUTHENTICATION.md` |

---

# 3. Why Sharing Needs Its Own Controls

## 3.1 A Shared Report Is Not a Shared Document

`SHARING.md` exists as a separate document from `EXPORTS.md` because the two operations have different risk profiles.

| Property | Authenticated Download | Shared Link |
|----------|------------------------|-------------|
| Recipient | An authenticated owner | Anyone holding a URL |
| Authorization | Ownership chain per request | Possession of the link |
| Revocable | The report can be deleted | The link must be revocable |
| Expiry | None needed | Mandatory |
| Audit subject | A known user | An unknown visitor |

## 3.2 What a Report Contains

`TECHNICAL_REPORT.md` §10 renders, per finding: the exact URL that returned an exposed file, the request that reproduced it, the response status and size, the matched pattern, and the specific configuration that would fix it.

That is a working set of instructions for exploiting the website, addressed to whoever reads it. `../04_API/findings.md` §6.5 redacts secret *values*, but the location and the reachability are the finding.

## 3.3 The Feature Is Still Necessary

An agency's client, a compliance officer, and a developer at a partner organization all legitimately need to read a report and none of them will create an InspectWP account.

`EXPORTS.md` §5.3 notes that reports travel by email today. A hosted link with expiry, optional password protection, revocation, and access logging is strictly safer than an unexpiring PDF attachment that lives in a mailbox indefinitely — which is the honest case for building it.

## 3.4 The Design Position

Sharing is a controlled exception to the ownership model, and every control exists because the recipient is unauthenticated.

---

# 4. The Share Link Model

## 4.1 Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/reports/{report_id}/share` | Create a link |
| `GET` | `/reports/{report_id}/shares` | List active links |
| `PATCH` | `/reports/{report_id}/shares/{share_id}` | Update expiry or password |
| `DELETE` | `/reports/{report_id}/shares/{share_id}` | Revoke |
| `GET` | `/reports/{report_id}/shares/{share_id}/access-log` | Access history |
| `GET` | `/shared/{share_token}` | Public retrieval |

From `../04_API/reports.md` §13.

## 4.2 Creation

```http
POST /api/v1/reports/e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e/share
Authorization: Bearer <access_token>

{
  "expires_in_days": 30,
  "password": "…",
  "label": "Client A quarterly review",
  "allow_download": true
}
```

```http
201 Created

{
  "share_id": "shr_3f7c2a915b6d4e8fa1b2c3d4e5f6a7b8",
  "share_url": "https://app.inspectwp.com/shared/7f9a2c4e6b8d0f1a3c5e7b9d1f3a5c7e9b1d3f5a",
  "expires_at": "2026-08-30T14:22:00Z",
  "password_protected": true,
  "allow_download": true,
  "label": "Client A quarterly review",
  "created_at": "2026-07-31T14:22:00Z",
  "access_count": 0,
  "last_accessed_at": null
}
```

## 4.3 The Token Is Not the Report Identifier

`../04_API/reports.md` §13 fixes it: links carry a high-entropy token, never a report UUID.

| Property | Value |
|----------|-------|
| Length | 40 hexadecimal characters, 160 bits |
| Generation | Cryptographically secure random |
| Storage | SHA-256 hash; the plaintext is not retrievable |
| Scope | One report, one link |

## 4.4 Why a UUID Must Not Double as a Credential

`ADR-005` uses UUIDs as primary keys and cites unguessability among the reasons, so it is tempting to use the report identifier as a share token.

Three reasons not to. A report UUID appears in application URLs, in API logs, in error reports, and in `../05_FRONTEND/REPORT_PAGE.md`'s interface — so a value visible in ordinary operation would become a bearer credential. Sharing would become irrevocable, since the identifier cannot be rotated. And one report could have only one link, making per-recipient expiry and per-recipient revocation impossible.

`../04_API/AUTHENTICATION.md` §4.3 applies the same separation to refresh tokens: an identifier identifies, a credential authenticates, and conflating them removes the ability to revoke.

## 4.5 The Token Is Stored Hashed

Like a refresh token in `../04_API/AUTHENTICATION.md` §4.3 and an API key in `../04_API/AUTHENTICATION.md` §17.1.

A database disclosure yields no usable share links. The plaintext is returned once at creation and never again — `../05_FRONTEND/REPORT_PAGE.md` §12.1 shows it with a copy control, and a lost link is replaced rather than recovered.

## 4.6 Several Links per Report

A report may have several active links with different expiry, different passwords, and different labels.

That is what makes per-recipient control possible: an agency can share with a client for 30 days and with an auditor for 90, and revoke either without affecting the other.

---

# 5. Expiry

## 5.1 Mandatory

`../04_API/reports.md` §13 fixes it: expiry is mandatory, default 30 days, maximum 1 year.

| Setting | Value |
|---------|------:|
| Minimum | 1 day |
| Default | 30 days |
| Maximum | 365 days |
| Unexpiring | Not available |

## 5.2 There Is No Permanent Link

Not a configuration option, not an administrator override, not an enterprise exception.

A permanent public link to a document describing a website's exploitable weaknesses is a liability that accumulates. A user who creates one during a project will not remember it two years later, and the website will have changed while the report has not — so the link becomes an indefinitely available, out-of-date map of weaknesses that may or may not still exist.

The maximum of one year is itself generous. It exists so an annual compliance cycle can hold one link.

## 5.3 Expiry Is Enforced per Request

```
GET /shared/{token}
      │
      ▼
Hash and look up
      │
      ▼
Revoked?  ──── yes ──►  410 Gone
      │
      ▼
expires_at passed?  ──── yes ──►  410 Gone
      │
      ▼
Report still exists and is completed?  ──── no ──►  410 Gone
      │
      ▼
Serve
```

Not by a scheduled job. A link is dead the instant its expiry passes, without waiting for cleanup.

## 5.4 Expiry Is Extendable, Within the Maximum

`PATCH` on the share can extend expiry up to one year from the original creation date — not from the extension.

Otherwise repeated extension would produce a permanent link by increments, which is the outcome §5.2 forecloses.

## 5.5 The Report's Own Retention Applies

`STORAGE.md` §7.2 expires a Free-plan artifact after 90 days.

A 180-day share link on a report whose artifact expires at 90 days stops working at 90 days, returning `410 Gone`. The share cannot outlive what it points at, and the interface warns at creation when the requested expiry exceeds the artifact's.

---

# 6. What a Recipient Sees

## 6.1 A Rendered View, Not a Download by Default

```
GET /shared/{token}
      │
      ▼
Password required?  ──── yes ──►  password form
      │
      ▼
Rendered report view
      │
      ▼
Download control, if allow_download
```

## 6.2 The View Renders From API Data

`../05_FRONTEND/REPORT_PAGE.md` §6.2 has the application's report viewer render from API resources rather than from the generated HTML artifact, because a report contains values reflected from a scanned website and rendering it inline would be a stored cross-site scripting risk.

The shared view uses the same components. `HTML_REPORT.md` §10.5 makes the point explicitly: the three protection layers make a downloaded HTML file safe to *open*, and deliberately do not make it safe to render inside an application origin.

That reasoning applies more strongly here. A shared view is served to an unauthenticated visitor from an InspectWP origin, and an injection succeeding there would execute in a context serving other customers' shared reports.

## 6.3 The Recipient Sees the Report and Nothing Else

| Visible | Not Visible |
|---------|-------------|
| The report content | Any other report |
| The website domain | Other websites |
| The scan date and number | Scan history |
| Findings, evidence, remediation | The application |
| The generating organization's attribution | The owner's account or email |
| A download control, if permitted | Any mutation control |

## 6.4 No Navigation Into the Application

The shared view is a leaf. No links to `/dashboard`, no sign-in prompt in the content, no breadcrumb.

`../05_FRONTEND/ROUTING.md` §4.1 omits navigation from the authentication route group for the same reason: offering links a visitor cannot use reads as a broken application.

## 6.5 `allow_download` Is Advisory, Not a Control

When `false`, the download control is hidden.

It is not a restriction. A recipient can print to PDF, screenshot, or select and copy the content. `PDF_REPORT.md` §12.4 declines PDF permission restrictions on the same basis — a restriction is an obstacle to the legitimate reader and no obstacle at all to anyone else.

The option exists because a sharer may prefer the recipient read rather than archive, and stating it as advisory prevents anyone treating it as a security control.

## 6.6 The View Carries `noindex`

```
X-Robots-Tag: noindex, nofollow, noarchive
```

Plus the meta tag from `HTML_REPORT.md` §4.1.

`../04_API/reports.md` §13 fixes it. A shared report indexed by a search engine would make a customer's security weaknesses discoverable by search, which is the single worst outcome this feature could produce.

## 6.7 `Referrer-Policy: no-referrer`

`HTML_REPORT.md` §4.2 applies it to the artifact; the shared view applies it to the page.

Every external link in a report is a Knowledge Base citation. Without this, clicking one sends the share URL — a live credential — to a third party.

---

# 7. Password Protection

## 7.1 Optional but Recommended

`../04_API/reports.md` §13 makes it optional.

## 7.2 When It Matters

| Sharing Context | Password |
|-----------------|----------|
| A link pasted into an email to a known client | Optional |
| A link in a shared document or ticket | Recommended |
| A report with critical findings | Recommended |
| A link with a long expiry | Recommended |

## 7.3 Handling

| Property | Value |
|----------|-------|
| Minimum length | 8 characters |
| Storage | Salted memory-hard hash, as for account passwords |
| Verification | Constant-time comparison |
| Attempts | 10 per hour per share, per source address |
| Session | A verified session cookie scoped to the share, 2 hours |
| Recovery | None — the sharer communicates it or replaces the link |

`../04_API/AUTHENTICATION.md` §15 and `../08_SECURITY/` own hashing parameters.

## 7.4 No Recovery Flow

There is no "forgot password" for a share link.

A recovery flow needs an address to send to, and a share link has no associated identity. The sharer knows the password and can communicate it, or can revoke the link and create a new one.

## 7.5 Rate Limiting Is per Share and per Address

Ten attempts per hour per share, and per source address.

Without the per-share dimension, an attacker could distribute attempts across addresses. Without the per-address dimension, one attacker could lock out a legitimate recipient. `../04_API/RATE_LIMITING.md` §6.1 applies the same two-dimensional approach to authentication.

## 7.6 The Password Is Not the Only Control

A password does not replace expiry, and expiry is mandatory regardless.

A password-protected link with no expiry would still be a permanent credential in a mailbox, and §5.2's reasoning applies unchanged.

---

# 8. Revocation

## 8.1 Immediate

`../04_API/reports.md` §13 fixes it, and §5.3 above enforces it per request.

```
DELETE /api/v1/reports/{report_id}/shares/{share_id}
```

```
204 No Content
```

The next request to the token returns `410 Gone`. There is no cache, no grace period, and no propagation delay.

## 8.2 Revocation Cascades

| Event | Effect on Links |
|-------|-----------------|
| A share is revoked | That link dies |
| The report is deleted | All its links die |
| The report's artifact expires | All its links return `410` |
| The website is archived | Links continue to work |
| The website is deleted | All its reports' links die |
| The owner's account is closed | All their links die |

## 8.3 Website Archival Does Not Revoke

Deliberate. `../04_API/websites.md` §10.1 keeps archived websites' history readable, and an agency that has finished an engagement and archived the website may still have a live client link to the final report.

Website *deletion* revokes, because `../04_API/websites.md` §10.3 removes the website from the account.

## 8.4 Account Closure Revokes Everything

`../04_API/users.md` §9.3 archives projects and websites and preserves scan history.

Share links are the one thing that must not survive, because a link outliving its owner's account would be an unrevocable public URL with nobody able to remove it.

## 8.5 Revoked Links Are Retained as Records

A revoked share keeps its record: label, creation date, expiry, access count, and access log.

`STORAGE.md` §5.4 applies the same reasoning to expired artifacts. The historical fact that a report was shared, with whom it was accessed by, and when, is audit information the owner may need after revocation.

---

# 9. Audit Logging

## 9.1 Events

`../04_API/reports.md` §15 lists the sharing events:

| Event | Recorded |
|-------|----------|
| `report.shared` | Owner, report, expiry, password flag, label |
| `report.share_accessed` | Share, timestamp, source address, user agent, outcome |
| `report.share_revoked` | Owner, share, timestamp |
| `report.share_updated` | Owner, share, changed fields |
| `report.share_password_failed` | Share, timestamp, source address |

## 9.2 The Access Log Is Visible to the Owner

```
┌──────────────────────────────────────────────────────────────┐
│  Access log — Client A quarterly review                       │
│                                                               │
│  31 Jul 15:04   198.51.100.42   Chrome / macOS    Viewed       │
│  31 Jul 15:06   198.51.100.42   Chrome / macOS    Downloaded   │
│  02 Aug 09:11   203.0.113.77    Safari / iOS      Viewed       │
│  04 Aug 22:40   192.0.2.15      —                 Password ✕   │
└──────────────────────────────────────────────────────────────┘
```

## 9.3 Access Logging Is the Point, Not a Byproduct

`../04_API/reports.md` §15 notes that `report.downloaded` and `report.share_accessed` are the events that matter most, because they mark the moments the artifact left the platform.

For a shared link the log is the only visibility the owner has. An emailed PDF attachment offers none — the sender cannot tell whether it was opened, forwarded, or read by someone they did not intend. A hosted link with an access log is the security argument for the feature, not a compliance addition to it.

## 9.4 A Failed Password Attempt Is Logged and Surfaced

The fourth row above.

An owner seeing repeated failures from an unfamiliar address learns their link has been found by someone who was not given the password, and can revoke it. That signal does not exist for any other sharing mechanism.

## 9.5 Source Addresses Are Shown to the Owner Only

`../04_API/AUTHENTICATION.md` §11.3 shows session IP addresses to the account owner only and truncates them in application logs.

Share access addresses follow the same rule. The owner needs them to recognize unexpected access; platform logs do not.

## 9.6 Retention

| Record | Retention |
|--------|-----------|
| Share record | Indefinite, including after revocation |
| Access log entries | 12 months |

Twelve months covers an annual audit cycle, and the log grows with access rather than with reports.

---

# 10. Email Delivery

`../03_DATABASE/reports.md` §15 lists email delivery among future sharing support, and `EXPORTS.md` §11 covers scheduled delivery. This section covers ad-hoc sending.

## 10.1 The Capability

```http
POST /api/v1/reports/{report_id}/send
{
  "recipients": ["client@example.com"],
  "message": "Attached is the July security assessment for example.com.",
  "delivery": "link",
  "expires_in_days": 30
}
```

## 10.2 Link Rather Than Attachment, by Default

| Method | Default | Reason |
|--------|:-------:|--------|
| `link` | ✔ | Expiring, revocable, logged |
| `attachment` | ✖ | Permanent, unrevocable, unlogged |

An attachment in a mailbox is a permanent copy with no expiry, no revocation, and no access log. A link has all three, and `EXPORTS.md` §11.3 caps attachments at 10 MB in any case.

## 10.3 Recipients Must Be Confirmed

`EXPORTS.md` §11.4 requires it for scheduled delivery, and it applies here.

A first send to a new address requires the recipient to confirm before the report is delivered. Without it, a user could send security reports describing exploitable weaknesses to an arbitrary third party — and the report would carry the sender's organizational attribution, per `BRANDING.md` §8.

## 10.4 The Email States What It Is

```
Subject: Security report — example.com

Sharma Digital has shared a security assessment report with you.

Website     example.com
Assessment  31 July 2026
Grade       B (82 / 100)

This report describes security issues found on the website. It is
confidential and the link expires on 30 August 2026.

[ View report ]

Prepared by Sharma Digital using InspectWP.
```

`EXPORTS.md` §11.5 requires the email to name its contents plainly, and `BRANDING.md` §11.2 requires truthful attribution.

The confidentiality note and the expiry date are both material to a recipient deciding how to handle the link.

## 10.5 The Password Is Never in the Same Email

If the link is password-protected, the email does not contain the password.

A password in the same message as the link protects nothing. The sharer communicates it separately, and the interface says so at creation.

---

# 11. Enterprise and Client Portal Sharing

`../03_DATABASE/reports.md` §15 lists client portal sharing, and `../00_OVERVIEW/02_ROADMAP.md` Phase 3 introduces client management and client portals.

## 11.1 The Difference From a Share Link

| Property | Share Link | Client Portal |
|----------|-----------|---------------|
| Recipient | Anyone with the URL | An authenticated portal user |
| Scope | One report | A project's reports over time |
| Authentication | Possession, plus optional password | Credentials |
| Expiry | Mandatory | Account lifecycle |
| Revocation | Per link | Per account |
| Audit subject | An address | A named user |

## 11.2 A Portal Removes the Reason for Mandatory Expiry

An authenticated portal user has an identity that can be deactivated, so a permanent access path is acceptable in a way a permanent URL is not.

That is why §5.2's prohibition is specific to share links: the constraint exists because possession is the only credential, and a portal replaces possession with identity.

## 11.3 It Requires the Organization Model

Client portals need organizations, projects with client associations, and a role model — all Phase 3 per `../00_OVERVIEW/02_ROADMAP.md`.

`../04_API/projects.md` §15 anticipates organization and client fields, and `../04_API/AUTHENTICATION.md` §12 anticipates the role extension.

## 11.4 Portal Users See Reports, Not the Application

A portal user reads reports for their own websites. They do not run scans, edit websites, or see other clients.

`../04_API/AUTHENTICATION.md` §12.1's capability matrix would extend with a `client_user` role holding read-only report access scoped to specific projects.

## 11.5 Share Links Remain, and Remain Constrained

A portal does not replace share links. An auditor who will read one report once does not need an account, and mandatory expiry continues to apply to every link regardless of what else exists.

---

# 12. What Is Never Shareable

| Never Shareable | Reason |
|-----------------|--------|
| A report that is `generating` | Incomplete |
| A report that `failed` | Nothing to share |
| A JSON report | See §12.1 |
| A Scan Artifact directly | Not a report; no presentation layer |
| A raw evidence object | Same |
| A findings list outside a report | Sharing is report-scoped |
| Another user's report | Ownership resolves per creation |

## 12.1 JSON Reports Are Not Shareable

`JSON_REPORT.md` §1 makes JSON data for a program rather than a document for a reader.

A shared JSON link would be a public, unauthenticated API endpoint returning a customer's complete findings with evidence and every hosting-specific remediation — which is a data feed rather than a shared document, and `EXPORTS.md` §13.2 keeps programmatic access on the authenticated path for exactly that reason.

A recipient who needs the data has a relationship that warrants an account or an API key.

## 12.2 Sharing Is Report-Scoped

There is no share link for a website, a scan, a project, or a finding.

Each would expose an evolving surface: a website link would show future scans, a project link would show websites added later. A report is immutable, so a link to one exposes a fixed, known quantity — which is what makes bounding the risk possible at all.

---

# 13. Limits

| Limit | Free | Premium |
|-------|-----:|--------:|
| Active links per report | 0 | 5 |
| Active links per account | 0 | 100 |
| Share creations per hour | — | 20 |
| Sends per hour | — | 20 |
| Public retrievals per link per hour | — | 200 |

## 13.1 Sharing Is a Premium Capability

Consistent with `../04_API/reports.md` §14.1 gating Executive reports and `../04_API/AUTHENTICATION.md` §12.1 placing integrations above the free tier.

## 13.2 Public Retrieval Is Rate Limited per Link

Two hundred per hour is generous for legitimate reading and bounds the cost of a link that becomes widely circulated.

`../04_API/RATE_LIMITING.md` §4 limits unauthenticated requests by source address; this adds a per-link dimension, because a widely shared link generates traffic from many addresses.

---

# 14. Sharing Rules

| Rule | Rationale |
|------|-----------|
| Expiry is mandatory, with no permanent option | A permanent link to exploitable weaknesses accumulates as a liability |
| Maximum expiry is one year | Covers an annual cycle; nothing longer is justified |
| Extension is capped from the creation date | Otherwise increments produce a permanent link |
| The token is high-entropy, never the report UUID | An identifier visible in normal operation must not be a credential |
| Tokens are stored hashed | A database disclosure yields no usable links |
| The plaintext is shown once | A lost link is replaced, not recovered |
| Several links per report | Per-recipient expiry and revocation |
| Expiry is enforced per request | A link dies at its expiry, not at cleanup |
| The shared view renders from API data | The artifact contains scanned-site content |
| The recipient sees one report and no navigation | Links a visitor cannot use read as broken |
| `allow_download` is advisory and stated as such | Print and copy remain available |
| `noindex` on every shared view | An indexed report is the worst outcome |
| `no-referrer` on the page | A share URL is a live credential |
| Password is optional; expiry is not | A password does not make a permanent link acceptable |
| No password recovery flow | There is no identity to recover to |
| Password attempts limited per share and per address | Distributed attempts, and legitimate lockout |
| Revocation is immediate with no grace period | Withdrawing access must be effective at once |
| Website archival does not revoke; deletion does | Archived history stays readable |
| Account closure revokes everything | An unrevocable orphan URL is unacceptable |
| Revoked shares retain their records | The fact of sharing is audit information |
| Access is logged and shown to the owner | The security argument for the feature |
| Failed password attempts are surfaced | An owner learns the link was found |
| Email defaults to a link, not an attachment | An attachment is permanent and unlogged |
| Recipients must be confirmed | Reports describe exploitable weaknesses |
| The password never travels with the link | It would protect nothing |
| JSON reports are not shareable | It would be a public data feed |
| Sharing is report-scoped only | A report is immutable; a website is not |

---

# 15. Summary

Sharing lets a report reach a client, an auditor, or a partner developer who will never create an InspectWP account, and every control on it exists because possession of a URL is the only credential the recipient holds.

The feature is genuinely safer than the alternative it replaces. Reports travel by email attachment today, and an attachment in a mailbox is permanent, unrevocable, and invisible to the sender — who cannot tell whether it was opened, forwarded, or read by someone they did not intend. A hosted link with mandatory expiry, optional password protection, immediate revocation, and an access log is strictly better on every one of those dimensions, and the access log in particular is the security argument for building it rather than a compliance addition to it.

Two constraints are absolute. Expiry is mandatory with no permanent option, no configuration flag, and no enterprise exception — because a permanent public URL describing a website's exploitable weaknesses becomes an out-of-date map that outlives everyone's memory of creating it. And the token is a high-entropy value stored hashed rather than the report's UUID, because a report identifier appears in application URLs, API logs, and error reports, and a value visible in ordinary operation must never double as a bearer credential.

The shared view renders from API data rather than from the generated HTML artifact, for the reason `HTML_REPORT.md` §10.5 gives: the artifact's protection layers make it safe to *open* as a file and deliberately do not make it safe to render inside an application origin. That reasoning is stronger here than anywhere, because a shared view is served to an unauthenticated visitor from an origin that also serves other customers' shared reports.

---

# 16. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `STORAGE.md`
- `EXPORTS.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `TECHNICAL_REPORT.md`
- `BRANDING.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../04_API/reports.md`
- `../04_API/websites.md`
- `../04_API/users.md`
- `../04_API/projects.md`
- `../04_API/findings.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/ROUTING.md`
- `../03_DATABASE/reports.md`
- `../08_SECURITY/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Report Sharing specification (Phase 2 capability) |
