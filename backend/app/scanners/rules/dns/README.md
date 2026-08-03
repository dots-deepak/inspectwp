# DNS Security Rule Pack

**Rule IDs:** DNS-001 – DNS-012
**Category:** `RuleCategory.DNS`
**Status:** Production
**Implemented:** Step 19
**Library:** dnspython 2.8.0 (async resolver)

Satisfies `SCANNER_CATALOG.md` §9's `README.md` requirement.

---

## 1. Mapping from the Step 19 brief

Four IDs already exist in `SCANNER_CATALOG.md` §7 with different meanings. Documented
IDs keep documented meanings; new checks are numbered above the range. Six map
one-to-one by coincidence.

| Brief | Implemented as | Severity | Confidence | New? |
|---|---|---|---|:---:|
| DNS-006 DNSSEC | **DNS-001** DNSSEC Not Enabled | Low | High | |
| DNS-001 Missing SPF | **DNS-002** SPF Missing | Medium | High | |
| DNS-004 Missing DMARC | **DNS-003** DMARC Missing | Medium | High | |
| DNS-003 Missing DKIM | **DNS-004** DKIM Missing | Medium | **Medium** | |
| DNS-002 Weak SPF | **DNS-005** Weak SPF Policy | Medium | High | ✓ |
| DNS-005 Weak DMARC | **DNS-006** Weak DMARC Policy | Medium | High | ✓ |
| DNS-007 CAA | **DNS-007** | Low | High | ✓ |
| DNS-008 Wildcard | **DNS-008** | Low | High | ✓ |
| DNS-009 Long TTL | **DNS-009** | Info | High | ✓ |
| DNS-010 MX config | **DNS-010** | Medium | High | ✓ |
| DNS-011 Deprecated | **DNS-011** | Low | High | ✓ |
| DNS-012 Open resolver | **DNS-012** | Info | **Medium** | ✓ |

---

## 2. The distinction the whole pack rests on

A DNS lookup has **five** outcomes, and two of them mean *we do not know*:

| Outcome | Meaning |
|---|---|
| `NOERROR` with answers | the record exists |
| `NOERROR`, no answers | the name exists, this type does not — **real absence** |
| `NXDOMAIN` | the name does not exist — **real absence** |
| `SERVFAIL` | broken zone, or DNSSEC did not verify — **UNKNOWN** |
| `TIMEOUT` | no answer arrived — **UNKNOWN** |

A rule that read `SERVFAIL` as absence would report *"SPF missing"* at High confidence
on a correctly configured domain — where the owner can see their own record. That is the
most damaging false positive this pack could produce.

`DNSLookup.conclusive` is the guard. `DNSRule.applies_to` turns each rule's
`required_lookups` into a **SKIP**, so a rule cannot forget it, and `rules_skipped` says
honestly that a check did not run. `test_absence_rules_skip_on_an_inconclusive_lookup`
drives all four absence rules against both `SERVFAIL` and `TIMEOUT`.

`SERVFAIL` also *carries information*: a validating resolver returns it for a zone whose
signatures do not verify, so `DNSKEY` present **plus** `SERVFAIL` means the zone is
signed and broken — an outage rather than a missing control. DNS-001 escalates that to
High.

---

## 3. What the brief excludes, and how

Each exclusion holds **by construction**, not by review:

| Excluded | Why it is unreachable |
|---|---|
| Zone transfers | `dns.zone` and `dns.query.xfr` are never imported; `ALLOWED_TYPES` omits `AXFR`/`IXFR`. `test_no_zone_transfer_machinery_is_imported` asserts it against the code |
| Amplification testing | `ALLOWED_TYPES` omits `ANY` — the amplification primitive. Nothing measures response size |
| Subdomain enumeration | Every name queried is the apex, a fixed label (`_dmarc`, `_domainkey`), or a name the domain's own records pointed at |
| Brute force | Two probes needed arguing for; both are argued for below |
| Poisoning tests | Nothing writes, and nothing forges a source address |

`UnsupportedRecordType` is raised for a type outside the list — a *programming* error,
not something a domain can cause, and unreachable from a rule because only
`collector.py` chooses types.

### The two probes that needed arguing for

**Eight DKIM selectors.** DNS offers no way to enumerate names under `_domainkey`, so
checking documented provider defaults is the only passive approach — the same reasoning
as `known_files.py`. Each entry names its provider.

What follows is stated in the finding rather than hidden: if none resolves, DKIM may
still exist under a custom selector. **DNS-004 therefore reports at Medium confidence**
and lists what it checked. Claiming High would assert something the method cannot
establish — and a live run against `google.com`, which signs with a custom selector,
confirmed the rule reports exactly that.

**One wildcard probe**, a fixed synthetic label. One query, deterministic so two scans of
one domain ask the identical question and a difference in findings is attributable to the
domain. Asking several would *be* enumeration.

### DNS-012 is the passive form of an open-resolver check

An open resolver is a property of a nameserver, so observing it requires talking to that
nameserver. What makes this passive:

- the query is for the domain's **own `SOA`** — the most ordinary transaction that server
  exists to handle
- `RD` is **cleared**. We do not ask for recursion; we read whether the server volunteers
  it via `RA`
- nothing about an unrelated domain is asked, which is what an actual abuse test does
- no `ANY`, no EDNS buffer stuffing, no size measurement

The finding **never claims recursion is open to the internet** — many operators run one
process authoritative for their zones and recursive for their own network, with access
controls that refuse outsiders, and that correct setup still sets `RA`. It reports the
flag and names what it cannot know.

---

## 4. False positive prevention

| Case | Naive result | What the pack does |
|---|---|---|
| `SERVFAIL` on `_dmarc` | "DMARC missing" | **Skips.** See §2 |
| `~all` in SPF | DNS-005 fires | Passes — the recommended rollout setting and a legitimate permanent choice |
| A null MX alone | DNS-010 "target does not resolve" | Passes — RFC 7505's correct way to say "no mail" |
| `v=spf1 -all` with no mechanisms | DNS-004 "DKIM missing" | **Skips** — see §5 |
| `v=DKIM1; p=` (revoked) | "DKIM configured" | Treated as absent — RFC 6376 §3.6.1 |
| `p=quarantine` at `pct=100` | DNS-006 fires | Passes — legitimate permanent choice |
| `pct=abc` | `pct=0`, invents a finding | Treated as 100, which is what receivers do |
| `HINFO: RFC8482` | "OS disclosure" | Passes — a correct anti-amplification measure |
| `issue ";"` in CAA | "no CA restriction" | Passes — a deliberate "never issue" policy |
| `iodef`-only CAA | "CAA configured" | Reported — `iodef` restricts nothing |
| Equal MX priorities | "misconfigured" | **Low**, and says load balancing is a valid reading |
| A stale `SPF` RR beside a working TXT | "SPF broken" | Reported as cleanup, and says SPF *is* working |

Each has a test.

---

## 5. Three bugs the live run found that the unit tests did not

Recorded because each was invisible to review and to fixture-based testing.

**`v=spf1 -all` was read as evidence the domain sends mail.** `example.com` publishes a
null MX *and* `-all` — the two strongest available declarations that it neither sends nor
receives — and DNS-004 reported DKIM missing. Presence of an SPF record is not evidence
of sending; `-all` with no mechanisms authorises no host at all.
`SPFPolicy.authorises_no_sender` is the fix.

**The query ceiling was one query from silently skipping DNS-012.** The arithmetic behind
the figure of 30 omitted the second lookup per MX target and the address lookup each
nameserver needs before it can be probed directly — 25 counted, 29 actual. A run against
`paypal.com` spent 29. Raised to 35, and
`test_the_query_plan_fits_inside_the_ceiling` now counts the worst case in full so it
cannot drift again.

**DNS-004's evidence did not name the resolver**, which the brief lists as required. It
built per-selector `Evidence` by hand instead of through `dns_evidence`. DNS-012 labelled
the same field `server` rather than `resolver`, making payloads inconsistent within one
pack. `test_every_finding_names_the_resolver` now drives every rule and inspects the
payload.

The common thread: the unit tests asserted on detail codes and severities, which are what
a rule *decides*. None asserted on the payload being *complete*, or on preconditions
matching reality. Fixture-based tests cannot catch a fixture that encodes the same wrong
assumption as the code.

---

## 6. Live results

Four real domains, real UDP, system resolver:

| Domain | Findings | Notes |
|---|---|---|
| `example.com` | DNS-007 | No false positive on six correct configurations. DNS-004 correctly **skipped** |
| `google.com` | DNS-001, DNS-004 | Not DNSSEC-signed. DKIM at Medium confidence — a custom selector |
| `gov.uk` | DNS-006, DNS-007 | `sp=none` under an enforcing policy |
| `paypal.com` | DNS-010 | Equal MX priorities, correctly Low |

No rule errored on any of them, and every finding named the resolver.

---

## 7. Performance — `SCANNER_CATALOG.md` §14

**No rule issues a query.** The collector makes at most 29 under a ceiling of 35,
memoised per scan so a lookup several rules want is asked once.

| | |
|---|---|
| Per-query timeout | 5 s |
| Whole-phase ceiling | 20 s — a domain with dead nameservers costs 20 s, not the scan |
| Cache | per **scan**, never per process |
| Resolver | the deployment's own, not a public one |

The per-scan cache is a correctness decision, not a memory one. A process-wide cache
would serve one customer's answer to another's scan — and a verification re-scan exists
precisely to confirm a fix, so it must be able to see a record change.

**The DNS ceiling is separate from the HTTP probe budget.** They bound different things
asked of different parties: HTTP requests hit the customer's web server, DNS queries hit
a resolver. Counting one against the other would mean a domain with many DKIM selectors
got fewer file probes — a trade nobody chose.

The system resolver is used rather than `8.8.8.8`: a public resolver would give more
consistent answers and would send every scanned customer's domain to a third party.
`DNSLookup.resolver` records which one answered, so a finding is reproducible.

---

## 8. Layout

Five collector files, as the brief specifies:

```
collectors/dns/
├── records.py     the models, and the five outcomes that must not be collapsed
├── resolver.py    one query, every failure mapped to an outcome
├── cache.py       one answer per question per scan, and the ceiling
├── helpers.py     SPF, DMARC and DKIM parsing, and the selector list
└── collector.py   the query plan

rules/dns/
├── README.md      this file
├── base.py        DNSRule — the conclusiveness guard and evidence shape
└── dns_0NN_*.py   twelve rules
```

Same §9 deviation as Steps 13, 17 and 18 — one module per rule rather than a directory
with `manifest.yaml` — recorded in `ROADMAP.md`.

`requires_response = False` for this pack alone: a domain whose web server is down still
has SPF, DMARC and DNSSEC records. Inheriting the default would silently drop twelve
rules for every site having a bad day, and
`test_unreachable_target_still_runs_the_rules` pins it.

---

## 9. Tests

`backend/tests/test_rules_dns.py` — 165 tests covering the brief's eleven named cases
and §13's four required kinds, plus:

- **`test_healthy_domain_produces_no_finding`** — all twelve against a correctly
  configured domain
- **`test_absence_rules_skip_on_an_inconclusive_lookup`** — `SERVFAIL` × `TIMEOUT` ×
  four rules
- **`test_nxdomain_is_a_conclusive_absence`** — the mirror, so the guard cannot make a
  rule unable to fire
- **`test_no_zone_transfer_machinery_is_imported`** / **`test_any_queries_are_refused`**
- **`test_no_dns_rule_can_resolve_anything`**
- **`test_the_query_plan_fits_inside_the_ceiling`** — the worst case, counted in full
- **`test_every_finding_names_the_resolver`**
- **`test_catalog_parity`** and **`test_every_rule_has_a_published_article`**

Verified additionally **outside pytest** against four real domains — see §6.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 3 August 2026 | Initial pack — 12 rules, DNS collector |
