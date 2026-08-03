"""Password policy — docs/04_API/AUTHENTICATION.md §6.2.

PURPOSE
    Decide whether a proposed password is acceptable, and say precisely which
    rule it failed so the client can show it (§16 requires the specific rule).

RESPONSIBILITIES
    Policy only. It does not hash, store, or compare anything.

SECURITY CONSIDERATIONS — WHY THERE ARE NO COMPOSITION RULES
    §6.2 mandates length and explicitly sets "Character requirements: None",
    noting the policy "prioritizes length over composition rules, which is
    current guidance and produces passwords users can actually remember".

    This is worth stating plainly because it looks like a weaker policy and is
    not. Composition rules do not produce unpredictable passwords; they
    produce PREDICTABLE TRANSFORMATIONS. Requiring an uppercase, a digit, and
    a symbol turns `password` into `Password1!` — which every cracking
    ruleset generates in its first few thousand candidates. Meanwhile
    `correct-horse-battery-staple-7` is rejected for lacking a capital letter,
    despite being vastly stronger.

    The entropy comes from length. Twelve characters minimum, combined with
    Argon2id's cost (PASSWORD_POLICY.md §4) and breach-list rejection (§6),
    are multiplicative rather than alternative controls.

    A maximum exists because unbounded input to a password hash is a
    denial-of-service vector: hashing is deliberately expensive, so an
    unauthenticated request must not be able to choose how expensive.

BEST PRACTICES
    Every rejection names one rule. Reporting "password too weak" without
    saying why makes users guess, and guessing converges on weaker passwords
    than being told the requirement.

WHY THIS ARCHITECTURE
    Separate from the Pydantic schema so the same policy applies to
    registration, password reset, and any future password change, without
    three schemas drifting apart. The schema calls this; it does not reimplement
    it.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

#: §6.2. Twelve, not eight — PASSWORD_POLICY.md §5 notes twelve "puts offline
#: cracking of a stolen hash out of reach of an opportunistic attacker" when
#: combined with Argon2id's cost and breach rejection.
MIN_LENGTH = 12

#: §6.2. Bounds the work an unauthenticated request can impose. Argon2id's
#: cost is dominated by memory and time parameters rather than input length,
#: but an unbounded input still means an unbounded request body.
#:
#: This is a REAL maximum, unlike under bcrypt — PASSWORD_POLICY.md §4.1 notes
#: bcrypt silently truncates at 72 bytes, "which means a 128-character maximum
#: under bcrypt is a lie". Argon2id has no such limit.
MAX_LENGTH = 128


@dataclass(frozen=True, slots=True)
class PolicyViolation:
    """One failed rule.

    `rule` is stable and machine-readable so a frontend can localise the
    message; `message` is human-readable and may be reworded in any release.
    The same split ERROR_HANDLING.md §3.2 applies to error codes.
    """

    rule: str
    message: str


def _normalize(password: str) -> str:
    """NFKC, matching `core/security.py`.

    Length is measured AFTER normalisation because that is the string that
    gets hashed. Measuring before would let a decomposed sequence pass a
    length check and then hash as something shorter.
    """
    return unicodedata.normalize("NFKC", password)


def validate_password(
    password: str,
    *,
    email: str | None = None,
    display_name: str | None = None,
) -> list[PolicyViolation]:
    """Check a password against the policy. Returns every violation found.

    RETURNS ALL VIOLATIONS RATHER THAN THE FIRST. A user whose password fails
    two rules should be told both at once; reporting them one at a time turns
    a single correction into several round trips, and users respond to that by
    choosing something trivially compliant.
    """
    violations: list[PolicyViolation] = []
    normalized = _normalize(password)

    if len(normalized) < MIN_LENGTH:
        violations.append(
            PolicyViolation(
                rule="min_length",
                message=f"Password must be at least {MIN_LENGTH} characters.",
            )
        )

    if len(normalized) > MAX_LENGTH:
        violations.append(
            PolicyViolation(
                rule="max_length",
                message=f"Password must be at most {MAX_LENGTH} characters.",
            )
        )

    # §6.2 similarity check. A password containing the email local part or the
    # display name is trivially guessable BY SOMEONE WHO KNOWS THE TARGET —
    # which, for a B2B product whose users are named on their own websites, is
    # everyone. Generic strength metrics do not catch it, because
    # `priya-agency-2026` looks strong until you know the user is Priya.
    violations.extend(_check_similarity(normalized, email=email, display_name=display_name))

    return violations


def _check_similarity(
    normalized: str,
    *,
    email: str | None,
    display_name: str | None,
) -> list[PolicyViolation]:
    """Reject passwords derived from the user's own identifiers."""
    violations: list[PolicyViolation] = []
    lowered = normalized.lower()

    if email:
        local_part = email.split("@", 1)[0].strip().lower()
        # Guarded at 3 characters: a two-letter local part like `jo` appears
        # inside enormous numbers of legitimate passwords, so enforcing it
        # would reject good passwords without preventing a guessable one.
        if len(local_part) >= 3 and local_part in lowered:
            violations.append(
                PolicyViolation(
                    rule="contains_email",
                    message="Password must not contain your email address.",
                )
            )

    if display_name:
        name = display_name.strip().lower()
        if len(name) >= 3 and name in lowered:
            violations.append(
                PolicyViolation(
                    rule="contains_display_name",
                    message="Password must not contain your display name.",
                )
            )

    return violations


def is_breached(password: str) -> bool:
    """Whether the password appears in a known-breached list — §6.2.

    NOT IMPLEMENTED IN STEP 5, and deliberately returns False rather than
    raising or being omitted.

    §6.2 requires the check, and it is genuinely valuable: a breached password
    is compromised regardless of how long or unusual it is, because it is
    already in the wordlist an attacker uses first.

    It is not implemented here because doing it properly requires a decision
    Step 5 has no basis to make: a bundled list (tens of megabytes in the
    container image, updated by redeployment) or the k-anonymity range API at
    api.pwnedpasswords.com (an outbound request on the registration path,
    which has availability and privacy consequences — a five-character prefix
    of a SHA-1 leaves the origin, and PRIVACY.md governs what may leave).

    Returning False means the check is a no-op, which is honest. Silently
    dropping the requirement without a named seam would leave §6.2 looking
    satisfied when nothing verifies it.
    """
    return False


def describe_policy() -> dict[str, object]:
    """Machine-readable policy, for the frontend to render requirements.

    Showing the rules BEFORE submission is what turns a rejection into a
    non-event. A user who learns the minimum length only after having a
    password rejected tends to make the smallest change that passes.
    """
    return {
        "min_length": MIN_LENGTH,
        "max_length": MAX_LENGTH,
        # Named explicitly rather than omitted, so a frontend does not invent
        # composition hints the backend will not enforce.
        "requires_uppercase": False,
        "requires_lowercase": False,
        "requires_digit": False,
        "requires_special": False,
        "rejects_email_similarity": True,
        "rejects_display_name_similarity": True,
    }


__all__ = [
    "MAX_LENGTH",
    "MIN_LENGTH",
    "PolicyViolation",
    "describe_policy",
    "is_breached",
    "validate_password",
]
