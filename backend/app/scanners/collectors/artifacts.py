"""`FetchedArtifact` and `ArtifactSet` — what a probe found.

PURPOSE
    Carry the outcome of fetching one known path, in a form a rule can judge
    without knowing how it was fetched.

RESPONSIBILITIES
    Representation. It judges nothing: whether a readable `.env` is Critical is
    FIL-006's decision.

ARCHITECTURE DECISIONS
    A MISSING FILE IS A RESULT, NOT AN ABSENCE.
    Every probed path produces an artifact, including the 404s. A rule needs to
    distinguish three states that a `None` cannot express:

      * probed, and the file is there      -> a finding
      * probed, and it is not there        -> a pass
      * NOT PROBED (budget, error, timeout) -> a SKIP

    The third is the one that matters. Treating "not probed" as "not there"
    turns an unspent budget into a clean bill of health, which is the single
    most dangerous bug this layer could have.

    `confirmed` IS A SEPARATE FIELD FROM `status_code`.
    A 200 does not mean the file exists. Sites routinely serve a styled HTML
    error page with status 200 for any unknown path — a "soft 404" — and a rule
    that trusted the status would report a `.env` on every such site.

    So a probe is only `confirmed` when its CONTENT matches what the file should
    look like, and `known_files.py` carries the signature for each path. The
    status is recorded as evidence; the signature is what decides.

SECURITY CONSIDERATIONS
    `body_snippet` IS BOUNDED AND IT IS EVIDENCE THE CUSTOMER WILL READ.
    It exists so a finding can show the first line of the file that was
    readable, which is what makes "your `.env` is public" believable rather than
    assertable.

    It is also the most dangerous field in this module. A `.env` snippet
    contains credentials, and this text reaches a report, a PDF, and the AI
    layer's context. `redacted_snippet()` is what a rule must use; `body_snippet`
    is the raw text and is deliberately awkward to reach for.

FUTURE INTEGRATION
    A WordPress collector produces the same artifacts for its endpoint set, so
    WP rules read `context.artifacts` exactly as INF and FIL rules do.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

#: Fragments that look like a secret assignment, whatever the file format.
#:
#: Matches `KEY=value`, `KEY: value` and `"key": "value"` where the key names
#: something sensitive. Deliberately broad on the key and total on the value:
#: over-redacting an evidence snippet costs a little clarity, and under-redacting
#: it publishes a credential into a report and into the AI layer's context.
_SECRET_ASSIGNMENT = re.compile(
    r"""(?ix)
    (
      [\"']?
      [A-Z0-9_\-\.]*
      (?: PASS(?:WORD)? | SECRET | TOKEN | API[_\-]?KEY | PRIVATE[_\-]?KEY
        | ACCESS[_\-]?KEY | AUTH | CREDENTIAL | SALT | HASH | DSN | DB_[A-Z_]*
        | SESSION | COOKIE | NONCE )
      [A-Z0-9_\-\.]*
      [\"']?
      \s* [:=] \s*
    )
    ( [^\r\n,}]* )
    """
)

#: A PHP `define()` of a sensitive constant.
#:
#: SEPARATE FROM `_SECRET_ASSIGNMENT` BECAUSE IT IS NOT AN ASSIGNMENT. PHP
#: configuration uses `define('DB_PASSWORD', 'value')` — a function call with the
#: key and value as arguments — and an assignment pattern looking for `=` or `:`
#: does not see it.
#:
#: This is the `wp-config.php.bak` case, which is the single most common way a live
#: database password reaches this layer. Missing it meant the credential travelled
#: into the finding, the report and the AI context.
_PHP_DEFINE = re.compile(
    r"""(?ix)
    ( define \s* \( \s* [\"']
      [A-Z0-9_]*
      (?: PASS(?:WORD)? | SECRET | TOKEN | KEY | AUTH | SALT | USER | HOST | NAME
        | CREDENTIAL | NONCE )
      [A-Z0-9_]*
      [\"'] \s* , \s* )
    ( [^)]* )
    """
)

#: A PEM block. Never quoted, in any form.
_PEM_BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", re.IGNORECASE)

#: Anything that looks like a connection URI with inline credentials.
_URI_CREDENTIALS = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)([^:/\s]+):([^@/\s]+)@")


def redact(text: str) -> str:
    """Remove credential-shaped content from a snippet.

    APPLIED BEFORE ANY SNIPPET LEAVES THIS LAYER. The value of the finding is
    that the file was readable, not what was in it — a customer who is told
    their `.env` is public does not need us to quote their database password
    back at them in a PDF to be convinced.

    Conservative by design: a whole line is dropped rather than partially
    masked when the key looks sensitive, because a partially masked secret is
    still a hint about a secret.
    """
    if _PEM_BLOCK.search(text):
        return "[redacted: response contains a PEM private key block]"

    redacted = _SECRET_ASSIGNMENT.sub(r"\1[REDACTED]", text)
    redacted = _PHP_DEFINE.sub(r"\1[REDACTED]", redacted)
    return _URI_CREDENTIALS.sub(r"\1\2:[REDACTED]@", redacted)


@dataclass(slots=True)
class FetchedArtifact:
    """The outcome of probing one path.

    `path` is the request-relative path (`/.env`); `url` is the absolute URL
    actually requested, which is what a customer reproduces with `curl`.
    """

    path: str
    url: str

    #: None when the request never completed — a timeout, a connection refusal,
    #: or a budget refusal. Distinguishes "not there" from "not checked".
    status_code: int | None = None
    content_type: str | None = None
    content_length: int | None = None

    #: Bounded and RAW. Use `redacted_snippet()` for anything customer-facing.
    body_snippet: str = field(default="", repr=False)

    #: Whether the CONTENT matched the expected signature. See ARCHITECTURE
    #: DECISIONS — a 200 is not confirmation.
    confirmed: bool = False

    #: Why the probe did not happen, when it did not: `budget_exhausted`,
    #: `request_failed`, `not_attempted`.
    skip_reason: str | None = None

    #: The error type when the request failed. The TYPE, never the message —
    #: an exception string can carry response content.
    error: str | None = None

    truncated: bool = False
    fetched_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def was_probed(self) -> bool:
        """Whether the request actually reached the target and returned."""
        return self.status_code is not None

    @property
    def is_readable(self) -> bool:
        """Whether the file is present AND its content confirms what it is.

        THE ONLY PROPERTY A RULE SHOULD BRANCH ON for "does this file exist".
        Requires both a success status and a content match, so a soft 404 that
        returns 200 with an HTML error page is not readable.
        """
        return self.status_code is not None and 200 <= self.status_code < 300 and self.confirmed

    def redacted_snippet(self, limit: int = 200) -> str:
        """A short, credential-free excerpt, for evidence.

        Whitespace is collapsed so a multi-line file reads as one line in a
        report table, and the result is truncated — a customer needs to
        recognise the file, not to read it.
        """
        cleaned = " ".join(redact(self.body_snippet).split())
        if len(cleaned) <= limit:
            return cleaned
        return cleaned[:limit] + "..."

    def to_evidence(self) -> dict[str, object]:
        """The evidence payload. REDACTED — never `body_snippet`."""
        return {
            "path": self.path,
            "url": self.url,
            "status_code": self.status_code,
            "content_type": self.content_type,
            "content_length": self.content_length,
            "confirmed": self.confirmed,
            "snippet": self.redacted_snippet(),
            "fetched_at": self.fetched_at.isoformat(),
        }


@dataclass(slots=True)
class ArtifactSet:
    """Every artifact a scan's collectors produced, keyed by path.

    A MAPPING RATHER THAN A LIST, because rules look paths up by name and a
    linear search repeated across fifteen rules is both slower and easier to get
    subtly wrong.
    """

    items: dict[str, FetchedArtifact] = field(default_factory=dict)

    #: Paths a collector intended to probe and did not reach.
    #:
    #: Carried separately from `items` so a rule can tell "the collector never
    #: ran" from "the collector ran and this path was fine". Without it, an
    #: empty `items` is ambiguous in the worst direction.
    not_probed: list[str] = field(default_factory=list)

    def add(self, artifact: FetchedArtifact) -> None:
        self.items[artifact.path] = artifact
        if not artifact.was_probed:
            self.not_probed.append(artifact.path)

    def get(self, path: str) -> FetchedArtifact | None:
        return self.items.get(path)

    def readable(self, *paths: str) -> list[FetchedArtifact]:
        """Artifacts among `paths` that are present and content-confirmed."""
        return [
            artifact
            for path in paths
            if (artifact := self.items.get(path)) is not None and artifact.is_readable
        ]

    def any_probed(self, *paths: str) -> bool:
        """Whether ANY of `paths` was actually reached.

        A RULE MUST CHECK THIS BEFORE PASSING. If none of its paths was probed,
        the rule has no evidence either way and must SKIP — reporting a pass
        would convert an unspent budget into a clean result.
        """
        return any(
            (artifact := self.items.get(path)) is not None and artifact.was_probed for path in paths
        )

    def __len__(self) -> int:
        return len(self.items)

    def __contains__(self, path: object) -> bool:
        return path in self.items


__all__ = ["ArtifactSet", "FetchedArtifact", "redact"]
