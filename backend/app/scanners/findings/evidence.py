"""Evidence — the reusable payload every finding carries.

PURPOSE
    Turn a rule's `list[Evidence]` into the one JSONB object
    `docs/04_API/findings.md` §6 documents, classified by type, bounded in size,
    and with the secrets taken out.

RESPONSIBILITIES
    Shaping, typing, bounding and redacting. It judges nothing and observes
    nothing — every fact in the payload was observed by a rule.

ARCHITECTURE DECISIONS

    ONE SHAPE WITH A `type` DISCRIMINATOR, NOT ONE MODEL PER KIND.
    §6.4 enumerates nine evidence types produced by different packs, and
    `DATABASE_SCHEMA.md` §15 names exactly this as JSONB's purpose. A relational
    evidence model would need nine tables, or one wide table of mostly-null
    columns, to store data nothing ever joins on: evidence is fetched with its
    finding and rendered, never queried across findings. `FILTERING_AND_SORTING.md`
    §6.1 makes it non-filterable for the same reason — "no index can serve
    arbitrary predicates across nine heterogeneous shapes."

    THE TYPE IS DERIVED FROM `Evidence.method`, NOT DECLARED BY THE RULE.
    Fifty-six rules already exist and every one of them sets `method` because
    §Evidence requires it. Adding a second, parallel `evidence_type` field to
    every rule would let the two disagree — and a payload whose `type` says
    `dns_record` while its items are header observations is worse than no type at
    all. Deriving it means there is one source and it cannot drift.

    AN ABSENCE IS A TYPE OF ITS OWN.
    §6.6: "For missing-header findings, the evidence is an absence." A header rule
    that observed nothing produces `http_header_absent` and lists the headers that
    WERE present, because that is what proves the response was examined rather
    than the check having silently failed. An item with `observed is None` is
    therefore classified differently from one with a value, from the same method.

    REDACTION HAPPENS HERE EVEN THOUGH IT ALREADY HAPPENED AT CAPTURE.
    `collectors/artifacts.py` redacts a file snippet when it is read, and
    `rules/disclosure/base.py` only ever passes the redacted form. This is the
    second gate, and it is not redundant: `Evidence.raw` is a free-text field that
    fifty-six rules fill in, a future rule will put a response line in it, and one
    of those lines will contain a credential. §6.5 is a property of what
    InspectWP STORES, so it has to be enforced where storing happens.

    A ROW IS WRITTEN ONCE AND NEVER EDITED (`finding_instances.md` §5, §20), so
    this is the only opportunity.

SECURITY CONSIDERATIONS
    * §6.5's ceiling: no excerpt beyond `MAX_EXCERPT_LENGTH`, no response body in
      full, key names preserved so `DB_PASSWORD=[REDACTED]` still proves what was
      exposed.
    * Values are stored RAW-but-redacted, never HTML-escaped.
      `docs/08_SECURITY/OUTPUT_ENCODING.md` §4.2: escaping at capture would make
      the stored value differ from the observed one, which misrepresents the
      evidence. Each consumer encodes for its own context.

FUTURE INTEGRATION
    `EvidenceType.SCREENSHOT` is declared and never produced. The Step 21 brief
    lists it as future, and declaring the member now means the day a screenshot
    exists it is a new producer rather than a change to the discriminator every
    stored payload was written against.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.scanners.collectors.artifacts import redact
from app.scanners.rule_engine.result import Evidence, RuleResult

#: §6.5 — "Excerpt length: maximum 512 characters."
#:
#: Applied to every free-text field in the payload, not only to file excerpts. A
#: rule that puts a 40 KB response body in `raw` would otherwise put 40 KB into
#: the largest table in the schema, once per finding, forever.
MAX_EXCERPT_LENGTH = 512

#: The one-line summary stored in `finding_instances.evidence_summary`.
#: Shorter than an excerpt because it is rendered in a list row, not a detail view.
MAX_SUMMARY_LENGTH = 300


class EvidenceType(StrEnum):
    """`docs/04_API/findings.md` §6.4's discriminator.

    The nine documented values, plus one declared for the future. A client
    switches on this to choose a renderer, so the set is a published contract —
    `VERSIONING.md` §4 makes adding a member additive and renaming one breaking.
    """

    HTTP_HEADER_ABSENT = "http_header_absent"
    HTTP_HEADER_VALUE = "http_header_value"
    HTTP_RESPONSE = "http_response"
    COOKIE_ATTRIBUTES = "cookie_attributes"
    TLS_CONFIGURATION = "tls_configuration"
    DNS_RECORD = "dns_record"
    HTML_CONTENT = "html_content"
    REDIRECT_CHAIN = "redirect_chain"
    SERVER_BANNER = "server_banner"

    #: DECLARED, NEVER PRODUCED — see FUTURE INTEGRATION.
    SCREENSHOT = "screenshot"


#: `Evidence.method` -> `EvidenceType`.
#:
#: Every method string the fifty-six shipped rules use is present, and the three
#: that no rule sets yet are present too, so Steps 15 and 16 classify correctly
#: without editing this file. `test_every_method_in_use_has_a_type` asserts the
#: first half against the actual rule source, so a new method cannot slip in
#: unclassified.
_METHOD_TO_TYPE: dict[str, EvidenceType] = {
    # HTTP headers — the value case. The absence case is decided per item below.
    "response_header": EvidenceType.HTTP_HEADER_VALUE,
    # A probe of a path or a directory: the observation is a whole response.
    "file_probe": EvidenceType.HTTP_RESPONSE,
    "directory_probe": EvidenceType.HTTP_RESPONSE,
    "options_request": EvidenceType.HTTP_RESPONSE,
    "scheme_probe": EvidenceType.HTTP_RESPONSE,
    "redirect_chain": EvidenceType.REDIRECT_CHAIN,
    # Something read out of the returned document.
    "response_body": EvidenceType.HTML_CONTENT,
    "html_meta": EvidenceType.HTML_CONTENT,
    # DNS.
    "dns_query": EvidenceType.DNS_RECORD,
    # Not yet produced — Steps 15 and 16.
    "cookie_attribute": EvidenceType.COOKIE_ATTRIBUTES,
    "tls_handshake": EvidenceType.TLS_CONFIGURATION,
    "certificate": EvidenceType.TLS_CONFIGURATION,
    "server_banner": EvidenceType.SERVER_BANNER,
}

#: Header names whose ABSENCE is the finding, expressed as a method + no value.
#:
#: Not a list of header names: a rule that observed nothing sets `observed=None`,
#: which §6.6 treats as the evidence itself. Keeping the test structural rather
#: than name-based means a new header rule needs no entry anywhere.
_ABSENT_TYPES = {
    EvidenceType.HTTP_HEADER_VALUE: EvidenceType.HTTP_HEADER_ABSENT,
}


def _clip(value: str | None, limit: int = MAX_EXCERPT_LENGTH) -> str | None:
    """Redact, then bound. NEVER the other way round.

    Truncating first can cut a secret in half and leave the first 400 characters
    of a private key in the database — the redactor recognises
    `-----BEGIN PRIVATE KEY-----` and a truncated block still contains key
    material. Redacting first means the bound is applied to text that is already
    safe to store.
    """
    if value is None:
        return None
    cleaned = redact(value)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


def _classify_item(item: Evidence) -> EvidenceType:
    """The type of one observation.

    An unknown method becomes `HTTP_RESPONSE` rather than raising. A rule that
    invents a method string is a defect worth a test failure, not worth losing a
    real finding at scan time — and `HTTP_RESPONSE` is the least specific claim
    the payload can make, so a mis-typed item under-promises rather than lying.
    """
    base = _METHOD_TO_TYPE.get(item.method, EvidenceType.HTTP_RESPONSE)
    if item.observed is None and base in _ABSENT_TYPES:
        return _ABSENT_TYPES[base]
    return base


def classify(result: RuleResult) -> EvidenceType:
    """The type of the payload as a whole.

    THE FIRST ITEM DECIDES, and the ordering is not incidental: every rule pack
    puts the observation it is reporting first and its explanatory notes after,
    because that is the order a reader needs them in. So the first item is the
    one the finding is about.

    A rule with no evidence cannot reach here — `FindingBuilder` refuses it — so
    there is no empty case to default.
    """
    return _classify_item(result.evidence[0])


@dataclass(frozen=True, slots=True)
class EvidenceBundle:
    """Everything the evidence stage contributes to a finding row."""

    #: `finding_instances.evidence` — the JSONB object of §6.3.
    payload: dict[str, object]
    #: `finding_instances.evidence_summary` — §3.1's one-line form.
    summary: str | None
    #: §3.1's `detected_value`: the concise observed value, for a list row.
    detected_value: str | None
    #: `finding_instances.affected_url` — §4 Evidence, "where it was observed".
    affected_url: str | None
    evidence_type: EvidenceType

    @property
    def identity_items(self) -> tuple[tuple[str, str], ...]:
        """`(subject, location)` for every item, sorted — the fingerprint input.

        Exposed here rather than recomputed by the deduplicator so that the
        fingerprint of a LIVE candidate and the fingerprint of a PERSISTED row are
        read out of the same shape. Two implementations of "what identifies this
        finding" would eventually disagree, and the symptom would be a finding
        that resolves and reappears on every scan.
        """
        items = self.payload.get("items", [])
        if not isinstance(items, list):  # pragma: no cover - payload is built here
            return ()
        pairs = {
            (str(entry.get("subject") or ""), str(entry.get("location") or ""))
            for entry in items
            if isinstance(entry, dict)
        }
        return tuple(sorted(pairs))


def build_evidence(result: RuleResult, *, target_url: str) -> EvidenceBundle:
    """Assemble the stored evidence for one failed rule result.

    `target_url` is the fallback location: a rule that reports something about the
    site as a whole — a missing DMARC record, a redirect policy — has no single
    URL, and leaving `affected_url` null would make the finding unreproducible for
    the reader §6.1 exists to serve.
    """
    evidence_type = classify(result)
    items = [_item_payload(item) for item in result.evidence]

    payload: dict[str, object] = {
        # §6.3's envelope. `type` first because it is what a client switches on.
        "type": evidence_type.value,
        "rule_id": result.rule_id,
        "detail_code": result.detail_code,
        "confidence": result.confidence.value,
        "collected_at": result.evaluated_at.isoformat(),
        "items": items,
        # §6.5 — stated in the payload, not inferred by the reader. A client
        # showing an excerpt has to be able to say it was redacted.
        "redacted": True,
        "excerpt_limit": MAX_EXCERPT_LENGTH,
    }

    primary = result.evidence[0]
    location = primary.location or target_url

    steps = _verification_steps(evidence_type, primary, location)
    if steps:
        # §6.7: instance-specific, containing the actual URL or record observed.
        # "Generic steps are what make security reports feel like form letters."
        payload["verification_steps"] = steps
    payload["reproducible"] = bool(steps)

    if evidence_type is EvidenceType.HTTP_HEADER_ABSENT:
        # §6.6 — listing what WAS present proves the response was examined.
        observed_headers = _observed_headers(result)
        if observed_headers:
            payload["observed_headers"] = observed_headers

    return EvidenceBundle(
        payload=payload,
        summary=_summary(primary),
        detected_value=_detected_value(primary),
        affected_url=_clip(location, 2048),
        evidence_type=evidence_type,
    )


def _item_payload(item: Evidence) -> dict[str, object]:
    """One observation, redacted and bounded.

    Built here rather than through `Evidence.to_dict()` because that method is the
    rule engine's in-memory representation and applies no bound. The two are
    deliberately different: what a rule holds and what the database keeps are not
    the same thing, and only the second is a durable liability.
    """
    return {
        "subject": _clip(item.subject, 200),
        "observed": _clip(item.observed),
        "expected": _clip(item.expected),
        "location": _clip(item.location, 2048),
        "raw": _clip(item.raw),
        "method": item.method,
        "type": _classify_item(item).value,
        "observed_at": item.observed_at.isoformat(),
    }


def _observed_headers(result: RuleResult) -> list[str]:
    """Header names the rule recorded as present — §6.6.

    Collected from the SUBJECTS of items that carry a value, which is how a header
    rule reports what it saw beside what it did not.
    """
    return sorted(
        {
            item.subject
            for item in result.evidence
            if item.observed is not None and item.method == "response_header"
        }
    )


def _summary(item: Evidence) -> str | None:
    """§3.1's `evidence_summary` — one line, human-readable.

    Deliberately NOT an explanation. `finding_instances.md` §1: "A finding does not
    contain the security explanation itself." This says what was seen; the article
    says why it matters.
    """
    if item.observed is None:
        return _clip(f"{item.subject} not present", MAX_SUMMARY_LENGTH)
    return _clip(f"{item.subject}: {item.observed}", MAX_SUMMARY_LENGTH)


def _detected_value(item: Evidence) -> str | None:
    """§3.1's `detected_value` — the concise observed value alone.

    Separate from the summary because a client renders them differently: the
    summary is a sentence in a list row, this is a value in a labelled field.
    """
    return _clip(item.observed, MAX_SUMMARY_LENGTH)


def _verification_steps(
    evidence_type: EvidenceType, item: Evidence, location: str
) -> list[str]:
    """§6.7's independent-verification steps, containing the real observation.

    ONE SET PER EVIDENCE TYPE, PARAMETERISED BY THE INSTANCE. A per-rule set would
    be fifty-six near-identical lists that drift; a single generic set would be the
    form letter §6.7 rejects. The type is what determines HOW you check something,
    and the instance supplies WHAT to check — which is exactly the split.

    The remediation steps are NOT here. §7.3 puts those in the article, and
    duplicating them onto the finding is what `ADR-008` forbids.
    """
    subject = item.subject
    match evidence_type:
        case EvidenceType.HTTP_HEADER_ABSENT:
            return [
                f"Run: curl -sI {location}",
                f"Confirm no {subject} header appears in the response.",
                "Re-run a scan after adding the header to confirm the fix.",
            ]
        case EvidenceType.HTTP_HEADER_VALUE | EvidenceType.SERVER_BANNER:
            return [
                f"Run: curl -sI {location}",
                f"Confirm the {subject} header still reads {item.observed!r}.",
                "Re-run a scan after changing it to confirm the fix.",
            ]
        case EvidenceType.HTTP_RESPONSE:
            return [
                f"Request {location} in a browser or with curl.",
                "Confirm the server returns content rather than 403 or 404.",
                "Re-run a scan after blocking access to confirm the fix.",
            ]
        case EvidenceType.REDIRECT_CHAIN:
            return [
                f"Run: curl -sIL {location}",
                "Confirm the redirect chain matches the one reported here.",
            ]
        case EvidenceType.DNS_RECORD:
            return [
                f"Run: dig +short {subject}",
                "Compare the answer with the value reported here. A caching "
                "resolver may still be serving the previous value.",
                "Re-run a scan after the TTL has elapsed to confirm the fix.",
            ]
        case EvidenceType.HTML_CONTENT:
            return [
                f"View the source of {location}.",
                f"Search for {subject} and confirm the value reported here.",
            ]
        case EvidenceType.COOKIE_ATTRIBUTES:
            return [
                f"Run: curl -sI {location}",
                f"Read the Set-Cookie header for {subject} and confirm the "
                "attributes reported here.",
            ]
        case EvidenceType.TLS_CONFIGURATION:
            return [
                f"Run: openssl s_client -connect {location}",
                "Confirm the protocol and cipher reported here.",
            ]
        case _:
            # `SCREENSHOT` — no producer, so no steps. `reproducible` becomes
            # false, which is honest: nothing here tells a user how to check it.
            return []


__all__ = [
    "MAX_EXCERPT_LENGTH",
    "MAX_SUMMARY_LENGTH",
    "EvidenceBundle",
    "EvidenceType",
    "build_evidence",
    "classify",
]
