"""Password hashing — Argon2id.

PURPOSE
    Turn a password into something a database disclosure cannot reverse, and
    verify a presented password against it. Nothing else in the codebase ever
    touches a plaintext password.

RESPONSIBILITIES
    `hash_password()`, `verify_password()`, and the transparent rehash that
    lets cost parameters be raised without asking anyone to reset anything.

SECURITY CONSIDERATIONS
    * ARGON2ID, NOT BCRYPT. docs/08_SECURITY/PASSWORD_POLICY.md §4.2 selects
      it, and §4.3 permits bcrypt only "where an Argon2id implementation is
      genuinely unavailable". Memory hardness is the decisive property: bcrypt
      works in ~4 KiB, which fits in on-chip memory, so an attacker runs
      thousands of instances per GPU. Argon2id at 64 MiB makes each instance
      bandwidth-limited, and memory bandwidth does not scale the way compute
      does.
    * `verify_password()` returns False for a malformed hash rather than
      raising. A stored hash that cannot be parsed must not authenticate, and
      an exception escaping the login path is an availability bug.
    * `dummy_verify()` exists so an unknown email costs the same as a wrong
      password. Without it, login response time is an account-existence
      oracle — AUTHENTICATION.md §7.4 requires "identical response with
      identical timing".
    * Passwords are NFKC-normalised before hashing (§6.2), so a password typed
      on a different keyboard layout still verifies.

BEST PRACTICES
    Parameters come from configuration with floors enforced at startup, so a
    deployment can raise cost for its hardware but cannot go below the
    documented minimum. The PHC string carries the parameters used, which is
    what makes `needs_rehash()` possible at all.

WHY THIS ARCHITECTURE
    A single module that imports nothing from the rest of the application. It
    can be reviewed in isolation, and there is exactly one place where hashing
    happens — so raising cost, or one day changing algorithm, is one edit
    rather than an audit.
"""

from __future__ import annotations

import contextlib
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type

from app.config.settings import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

#: Salt and digest sizes — PASSWORD_POLICY.md §4.1: 16-byte salt, 32-byte
#: output. Deliberately not configurable: unlike cost, there is no hardware
#: trade-off to tune here, and a shorter salt weakens the hash for no gain.
SALT_BYTES = 16
HASH_BYTES = 32

_hasher: PasswordHasher | None = None


def _build_hasher(settings: Settings) -> PasswordHasher:
    """Construct the hasher from configuration.

    `Type.ID` selects Argon2id EXPLICITLY rather than relying on the library
    default. §4.1 chooses it because it "combines Argon2i's side-channel
    resistance with Argon2d's resistance to time-memory trade-offs" — either
    variant alone gives up one of those, and depending on a library default
    for a security parameter means an upgrade can silently change it.
    """
    return PasswordHasher(
        time_cost=settings.ARGON2_TIME_COST,
        memory_cost=settings.ARGON2_MEMORY_COST,
        parallelism=settings.ARGON2_PARALLELISM,
        hash_len=HASH_BYTES,
        salt_len=SALT_BYTES,
        type=Type.ID,
    )


def get_hasher() -> PasswordHasher:
    """Return the process-wide hasher, building it on first use."""
    global _hasher
    if _hasher is None:
        _hasher = _build_hasher(get_settings())
    return _hasher


def normalize_password(password: str) -> str:
    """Apply Unicode NFKC — AUTHENTICATION.md §6.2.

    WHY IT MATTERS. The same visible character can have several byte
    representations: `é` may be one code point, or `e` followed by a combining
    accent. Those hash differently, so a user who sets a password on one
    platform and types it on another is locked out of their own account with
    an entirely correct password.

    Normalising at BOTH hash time and verify time is what keeps the two
    consistent. Doing it in only one of the two is worse than doing it in
    neither, because it fails for a subset of users rather than none.
    """
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str) -> str:
    """Hash a password, returning a PHC string.

        $argon2id$v=19$m=65536,t=3,p=4$<base64 salt>$<base64 hash>

    A fresh salt is generated per call and embedded in the output, so two
    identical passwords produce different hashes — which is what stops a
    stolen database revealing which accounts share a password.

    THE COST PARAMETERS TRAVEL WITH THE HASH, and that is not a leak: §5.3
    notes their secrecy contributes nothing while their correctness
    contributes everything. Storing them is exactly what lets `needs_rehash()`
    detect a hash made under weaker settings.
    """
    return get_hasher().hash(normalize_password(password))


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against a stored hash. Never raises.

    RETURNS FALSE FOR EVERY FAILURE MODE — wrong password, malformed hash,
    unsupported algorithm.

    The reasoning differs per case but reaches the same answer. A wrong
    password is an expected outcome rather than an error. A malformed hash is
    a data problem, and the only safe reading of "I cannot check this" is
    "this does not authenticate" — raising would turn one corrupted row into a
    500 on the login path.

    argon2-cffi's comparison is constant-time, so this does not leak how much
    of the hash matched (§15).
    """
    try:
        get_hasher().verify(password_hash, normalize_password(password))
        return True
    except VerifyMismatchError:
        # The ordinary wrong-password case. Deliberately NOT logged here: it
        # happens constantly, and the audit event belongs at the service layer
        # where the user and source IP are known.
        return False
    except (InvalidHashError, VerificationError) as exc:
        # A stored hash that cannot be parsed. This one IS worth logging — it
        # means a row was corrupted or written by something other than this
        # module, and the affected user cannot log in until someone notices.
        #
        # The hash itself is never logged. It is not directly reversible, but
        # it is still credential material.
        logger.error("password.hash_unusable", error_class=type(exc).__name__)
        return False


def needs_rehash(password_hash: str) -> bool:
    """Whether a hash was made with weaker parameters than current config.

    PASSWORD_POLICY.md §5.1 upgrades a hash transparently on next login, and
    this is the check that drives it: the caller verifies the password, and if
    this returns True, re-hashes the plaintext it already holds.

    THAT IS THE ONLY MOMENT A REHASH IS POSSIBLE, because it is the only moment
    the plaintext exists. There is no offline migration for password hashes —
    an account that never logs in keeps its old parameters indefinitely, which
    is unavoidable rather than an oversight.
    """
    try:
        return get_hasher().check_needs_rehash(password_hash)
    except (InvalidHashError, VerificationError):
        # Unparseable. False rather than True: the caller only rehashes after a
        # SUCCESSFUL verify, and an unparseable hash never verifies, so True
        # would imply an action that cannot happen.
        return False


#: Precomputed hash of a value no user can supply, for `dummy_verify()`.
#:
#: Built lazily rather than at import, because hashing at import time adds
#: ~100 ms to process startup and to every test collection.
_DUMMY_HASH: str | None = None


def dummy_verify() -> None:
    """Burn the time a real verification costs.

    AUTHENTICATION.md §7.4: "Unknown email and wrong password return an
    identical response with identical timing. The verification path executes a
    dummy hash comparison when no user is found, so response time does not
    reveal whether the address exists."

    THE TIMING DIFFERENCE IS NOT SUBTLE WITHOUT THIS. A real verify costs
    100–150 ms by design; returning early on an unknown email costs a database
    round trip, perhaps 2 ms. That gap is measurable over a handful of
    requests with no statistical care at all, which turns the login endpoint
    into a bulk account-existence oracle — precisely what an attacker
    validating a harvested address list is looking for.

    The two paths are only APPROXIMATELY equal in cost, and that suffices: the
    attack needs a reliably measurable difference, not a theoretical one.
    """
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = get_hasher().hash("dummy-password-for-constant-time-verification")
    # The exception is ALWAYS raised — the point is the work performed, not
    # the result. `suppress` says that more plainly than an empty except.
    with contextlib.suppress(VerifyMismatchError, VerificationError, InvalidHashError):
        get_hasher().verify(_DUMMY_HASH, "definitely-not-the-dummy-password")


def reset_hasher() -> None:
    """Discard the cached hasher. For tests that vary cost parameters."""
    global _hasher, _DUMMY_HASH
    _hasher = None
    _DUMMY_HASH = None


__all__ = [
    "HASH_BYTES",
    "SALT_BYTES",
    "dummy_verify",
    "get_hasher",
    "hash_password",
    "needs_rehash",
    "normalize_password",
    "reset_hasher",
    "verify_password",
]
