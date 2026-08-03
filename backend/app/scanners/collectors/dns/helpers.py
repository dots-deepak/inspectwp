"""SPF, DMARC and DKIM parsing, plus the selector list.

PURPOSE
    Turn a TXT record's text into a structure a rule can judge.

RESPONSIBILITIES
    Parsing and data. Nothing here decides severity.

ARCHITECTURE DECISIONS
    EVERY PARSER IS PURE AND TOTAL. A malformed record returns a structure that says
    it is malformed, never an exception. These parse text a third party publishes, and
    a parser that raised would become an ERROR result — the check silently stops
    working for that domain while the scan reports success.

    SPF'S TEN-LOOKUP LIMIT IS COUNTED, because it is the defect operators most often
    have without knowing. RFC 7208 §4.6.4 caps the number of mechanisms that require a
    DNS lookup at ten, and exceeding it is a `permerror` — which most receivers treat
    as "no SPF at all". So a domain can have a carefully written `-all` policy that
    does nothing, and nothing in its own configuration says so.

    Counting it needs no extra queries: the mechanisms that count are `include`, `a`,
    `mx`, `ptr`, `exists` and `redirect`, and they are visible in the record text.

    THE DKIM SELECTOR LIST IS SHORT AND EACH ENTRY NAMES A PROVIDER.
    DKIM selectors are not discoverable — DNS offers no way to enumerate names under
    `_domainkey`. Checking known selectors is the only passive approach, and it is what
    every mainstream DMARC checker does.

    That makes the list's shape important. Eight entries, each tied to a named provider
    that publishes it as a documented default, is checking known constants — the same
    reasoning as `known_files.py`. A hundred guessed strings would be brute force, which
    the Step 19 brief excludes.

    THE CONSEQUENCE IS STATED IN THE RULE, NOT HIDDEN HERE: if none of these resolves,
    DKIM may still be present under a custom selector. DNS-004 therefore reports at
    MEDIUM confidence and lists what was checked. Claiming High would be asserting
    something the method cannot establish.

SECURITY CONSIDERATIONS
    A DKIM public key is public by design — publishing it in DNS is the entire
    mechanism — so nothing here is redacted. `p=` in a DKIM record is a PUBLIC key,
    not a private one, and the parser records only its length rather than the material,
    because the length is what indicates a weak key and the material is noise in a
    report.

FUTURE INTEGRATION
    A BIMI or MTA-STS check would add a parser beside these. The selector list would
    not change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# ══════════════════════════════════════════════════════════════════════
# SPF — RFC 7208
# ══════════════════════════════════════════════════════════════════════

#: An SPF record begins with exactly this, case-insensitively.
SPF_PREFIX = "v=spf1"

#: Mechanisms that cost a DNS lookup against RFC 7208 §4.6.4's limit of ten.
#:
#: `ptr` is included because it costs a lookup even though the RFC discourages using it
#: at all. `redirect` is a modifier rather than a mechanism and still counts.
_LOOKUP_MECHANISMS = ("include:", "a:", "mx:", "ptr:", "exists:", "redirect=")

#: Bare `a` and `mx` also cost a lookup — they mean "the domain's own A/MX".
_BARE_LOOKUP = re.compile(r"(?:^|\s)[+\-~?]?(?:a|mx|ptr)(?=\s|$)", re.IGNORECASE)

#: The `all` mechanism and its qualifier.
_ALL_MECHANISM = re.compile(r"(?:^|\s)([+\-~?]?)all(?=\s|$)", re.IGNORECASE)

#: RFC 7208 §4.6.4.
SPF_MAX_LOOKUPS = 10


@dataclass(frozen=True, slots=True)
class SPFPolicy:
    """A parsed SPF record."""

    raw: str
    #: `-` fail, `~` softfail, `?` neutral, `+` pass, or `""` when `all` is absent.
    #: `None` when the record has no `all` mechanism at all.
    all_qualifier: str | None = None
    #: Mechanisms requiring a DNS lookup. Compared against `SPF_MAX_LOOKUPS`.
    lookup_count: int = 0
    includes: tuple[str, ...] = ()
    #: True when the record does not begin with `v=spf1`.
    malformed: bool = False

    @property
    def effective_all(self) -> str:
        """The qualifier, defaulting to `+` as RFC 7208 §4.6.2 specifies.

        A BARE `all` MEANS `+all`, which passes everything. That default is the trap:
        `v=spf1 include:_spf.example.com all` looks restrictive and permits the entire
        internet to send as the domain.
        """
        if self.all_qualifier is None:
            return ""
        return self.all_qualifier or "+"

    @property
    def permits_everything(self) -> bool:
        """`+all` or a bare `all` — the record authorises any sender."""
        return self.effective_all == "+"

    @property
    def is_neutral(self) -> bool:
        """`?all` — the record expresses no opinion, which receivers treat as none."""
        return self.effective_all == "?"

    @property
    def exceeds_lookup_limit(self) -> bool:
        """Over RFC 7208's ten — the record is a `permerror` and is ignored."""
        return self.lookup_count > SPF_MAX_LOOKUPS

    @property
    def authorises_no_sender(self) -> bool:
        """`v=spf1 -all` with no mechanisms — an explicit "this domain sends no mail".

        THE OPPOSITE OF EVIDENCE THAT THE DOMAIN SENDS MAIL, and the distinction is not
        academic: a live check against `example.com` reported "DKIM missing" on a domain
        that publishes a null MX AND `v=spf1 -all`, because the presence of an SPF record
        was read as the domain using email.

        It is the strongest possible declaration that it does not. `-all` with nothing
        else authorises no host at all, which is what IANA publishes on the reserved
        domains precisely to say so.

        `~all` alone is NOT included — softfail with no mechanisms is an ambiguous
        half-configuration rather than a declaration, and treating it as "no mail" would
        excuse a domain that has simply not finished.
        """
        return self.effective_all == "-" and self.lookup_count == 0 and not self.has_hosts

    @property
    def has_hosts(self) -> bool:
        """Whether the record names any host or address as authorised.

        Counts `ip4:`, `ip6:` and `exists:` alongside the lookup mechanisms, because a
        record can authorise senders without costing a DNS lookup.
        """
        lowered = self.raw.lower()
        return self.lookup_count > 0 or "ip4:" in lowered or "ip6:" in lowered


def parse_spf(value: str | None) -> SPFPolicy | None:
    """Parse an SPF record. `None` in, `None` out."""
    if value is None:
        return None

    text = value.strip()
    if not text.lower().startswith(SPF_PREFIX):
        return SPFPolicy(raw=text, malformed=True)

    lookups = sum(text.lower().count(mechanism) for mechanism in _LOOKUP_MECHANISMS)
    lookups += len(_BARE_LOOKUP.findall(text))

    match = _ALL_MECHANISM.search(text)
    qualifier = match.group(1) if match else None

    includes = tuple(
        part.split(":", 1)[1]
        for part in text.split()
        if part.lower().startswith("include:") and ":" in part
    )

    return SPFPolicy(
        raw=text,
        all_qualifier=qualifier,
        lookup_count=lookups,
        includes=includes,
    )


def find_spf(values: tuple[str, ...]) -> str | None:
    """The SPF record among a name's TXT records.

    RETURNS THE FIRST, AND THE COUNT MATTERS TO THE CALLER. RFC 7208 §3.2 makes two
    SPF records a `permerror` — the domain has no working SPF at all — so DNS-005
    checks `spf_record_count` separately rather than this function hiding it.
    """
    for value in values:
        if value.strip().lower().startswith(SPF_PREFIX):
            return value.strip()
    return None


def count_spf_records(values: tuple[str, ...]) -> int:
    return sum(1 for value in values if value.strip().lower().startswith(SPF_PREFIX))


# ══════════════════════════════════════════════════════════════════════
# DMARC — RFC 7489
# ══════════════════════════════════════════════════════════════════════

DMARC_PREFIX = "v=dmarc1"

#: Where a DMARC record lives.
DMARC_PREFIX_LABEL = "_dmarc"


@dataclass(frozen=True, slots=True)
class DMARCPolicy:
    """A parsed DMARC record."""

    raw: str
    #: `none`, `quarantine`, or `reject`. `None` when `p=` is absent, which makes the
    #: record invalid — RFC 7489 §6.3 requires it.
    policy: str | None = None
    #: Subdomain policy. Falls back to `policy` when absent.
    subdomain_policy: str | None = None
    #: Percentage of mail the policy applies to. Defaults to 100.
    percentage: int = 100
    #: Aggregate and forensic report destinations.
    rua: tuple[str, ...] = ()
    ruf: tuple[str, ...] = ()
    malformed: bool = False

    @property
    def effective_subdomain_policy(self) -> str | None:
        return self.subdomain_policy or self.policy

    @property
    def is_monitor_only(self) -> bool:
        """`p=none` — receivers are asked to do nothing.

        Legitimate as a first step, and the finding says so. It becomes a problem when
        it is left in place for years, which is the common case.
        """
        return self.policy == "none"

    @property
    def is_partially_applied(self) -> bool:
        """`pct` below 100 — the policy applies to a sample of mail.

        Also a legitimate rollout step, and also frequently forgotten. A `p=reject`
        with `pct=10` rejects a tenth of forgeries and lets nine tenths through.
        """
        return self.percentage < 100

    @property
    def has_reporting(self) -> bool:
        """Whether aggregate reports go anywhere.

        `p=none` WITHOUT `rua` is the configuration worth naming: monitoring mode with
        nobody receiving the monitoring. It cannot progress to enforcement, because
        nobody can see what enforcement would break.
        """
        return bool(self.rua)


def parse_dmarc(value: str | None) -> DMARCPolicy | None:
    """Parse a DMARC record. Total — a malformed record is reported as malformed."""
    if value is None:
        return None

    text = value.strip()
    if not text.lower().startswith(DMARC_PREFIX):
        return DMARCPolicy(raw=text, malformed=True)

    tags: dict[str, str] = {}
    for part in text.split(";"):
        if "=" not in part:
            continue
        key, _, raw_value = part.partition("=")
        tags[key.strip().lower()] = raw_value.strip()

    percentage = 100
    if "pct" in tags:
        try:
            percentage = max(0, min(100, int(tags["pct"])))
        except ValueError:
            # A non-numeric pct is malformed; RFC 7489 says ignore the tag, which
            # leaves the default of 100. Recording 100 matches receiver behaviour.
            percentage = 100

    return DMARCPolicy(
        raw=text,
        policy=tags.get("p", "").lower() or None,
        subdomain_policy=tags.get("sp", "").lower() or None,
        percentage=percentage,
        rua=_addresses(tags.get("rua")),
        ruf=_addresses(tags.get("ruf")),
    )


def _addresses(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


def find_dmarc(values: tuple[str, ...]) -> str | None:
    for value in values:
        if value.strip().lower().startswith(DMARC_PREFIX):
            return value.strip()
    return None


# ══════════════════════════════════════════════════════════════════════
# DKIM — RFC 6376
# ══════════════════════════════════════════════════════════════════════

DKIM_LABEL = "_domainkey"

#: Selectors checked, each published by a named provider as a documented default.
#:
#: EIGHT, AND EACH ONE IS ARGUED FOR — see ARCHITECTURE DECISIONS for why a longer
#: list would be brute force rather than a constant lookup.
DKIM_SELECTORS: tuple[tuple[str, str], ...] = (
    ("default", "the generic default, used by many self-hosted setups and plugins"),
    ("google", "Google Workspace's documented selector"),
    ("selector1", "Microsoft 365's first selector"),
    ("selector2", "Microsoft 365's second selector"),
    ("k1", "Mailchimp and Mandrill"),
    ("k2", "Mailchimp's rotated selector"),
    ("s1", "SendGrid and several ESPs"),
    ("dkim", "the generic alternative to `default`, used by Zoho and others"),
)

#: A DKIM key record begins with this, though the tag is optional in RFC 6376.
DKIM_PREFIX = "v=dkim1"

#: RSA keys below this are considered weak. RFC 8301 §3.2 requires at least 1024 and
#: recommends 2048; a 512-bit key has been factorable for years.
DKIM_MIN_KEY_BITS = 1024


@dataclass(frozen=True, slots=True)
class DKIMKey:
    """A parsed DKIM key record."""

    selector: str
    raw: str
    key_type: str = "rsa"
    #: Length of the base64 public key material, NOT the material itself.
    #:
    #: A DKIM public key is public by design, so this is not redaction — it is that
    #: the material is noise in a report and its LENGTH is the thing that indicates a
    #: weak key.
    key_length: int = 0
    #: `y` means testing mode: receivers are asked to ignore verification results.
    testing: bool = False
    revoked: bool = False

    @property
    def is_present(self) -> bool:
        """Whether the record carries key material at all.

        An empty `p=` means the key is REVOKED per RFC 6376 §3.6.1, which is a
        deliberate act and not a missing record.
        """
        return self.key_length > 0


def parse_dkim(selector: str, value: str | None) -> DKIMKey | None:
    """Parse a DKIM key record. Total."""
    if value is None:
        return None

    text = value.strip()
    tags: dict[str, str] = {}
    for part in text.split(";"):
        if "=" not in part:
            continue
        key, _, raw_value = part.partition("=")
        tags[key.strip().lower()] = raw_value.strip()

    public_key = tags.get("p", "")

    return DKIMKey(
        selector=selector,
        raw=text,
        key_type=tags.get("k", "rsa").lower(),
        key_length=len(public_key),
        testing="y" in tags.get("t", "").lower(),
        revoked=public_key == "",
    )


def dkim_name(selector: str, domain: str) -> str:
    """`default._domainkey.example.com`."""
    return f"{selector}.{DKIM_LABEL}.{domain}"


__all__ = [
    "DKIM_LABEL",
    "DKIM_MIN_KEY_BITS",
    "DKIM_PREFIX",
    "DKIM_SELECTORS",
    "DMARC_PREFIX",
    "DMARC_PREFIX_LABEL",
    "SPF_MAX_LOOKUPS",
    "SPF_PREFIX",
    "DKIMKey",
    "DMARCPolicy",
    "SPFPolicy",
    "count_spf_records",
    "dkim_name",
    "find_dmarc",
    "find_spf",
    "parse_dkim",
    "parse_dmarc",
    "parse_spf",
]
