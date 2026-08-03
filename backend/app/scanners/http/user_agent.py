"""Scanner user agent, and the rotation framework.

PURPOSE
    Identify the scanner, and provide the rotation mechanism the Step 10 brief
    asks for — as a framework, deliberately unused.

WHY THE SCANNER ANNOUNCES ITSELF
    SCANNER_MODULES.md §3 requires passive analysis, and
    PROJECT_VISION.md §13 commits to operating within ethical boundaries.
    Identifying the agent is part of that: a site operator who sees
    `InspectWP-Scanner/1.0` in their logs can allowlist it, and scans.md §8.2's
    `guidance` tells users to do exactly that when a WAF blocks a scan.

    An anonymous or browser-spoofing agent would make that impossible and would
    misrepresent what InspectWP is doing to someone whose server is being asked
    to do work.

WHY ROTATION EXISTS BUT IS OFF
    The brief asks for "User-Agent Rotation (framework only)", and the
    parenthetical is doing real work.

    Rotation has ONE legitimate use here: some CDNs and WAFs serve materially
    different responses to different clients, so a scanner reporting on
    security headers may need to know whether a header is present for
    everybody or only for one agent string. That is a comparison a future rule
    could make honestly, WITH the scanner still identifying itself in every
    variant.

    Rotation has an ILLEGITIMATE use that looks identical in code: cycling
    through browser user agents to evade detection. `docs/08_SECURITY/` treats
    detection evasion as out of scope, and a scanner that hides from a WAF is
    behaving like the thing the WAF exists to stop.

    So the mechanism is built and the pool contains ONLY self-identifying
    variants. There is no browser string in this file, and adding one would be
    a visible, reviewable change rather than a configuration tweak.

FUTURE MODULES THAT WILL USE IT
    A Phase 2 rule comparing responses across agents would call
    `rotation_pool()`. No Phase 1 module rotates.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator

#: The default agent. Version tracks the scanner engine.
SCANNER_USER_AGENT = "InspectWP-Scanner/1.0 (+https://inspectwp.com/bot)"

#: The verification agent, kept distinct so a site operator can allowlist one
#: without the other — websites.md §8.6 makes it identifiable for that reason.
VERIFICATION_USER_AGENT = "InspectWP-Verification/1.0 (+https://inspectwp.com/bot)"

#: EVERY variant identifies InspectWP. See the module docstring for why there
#: is no browser string here and why adding one must be a deliberate change.
_ROTATION_POOL: tuple[str, ...] = (
    SCANNER_USER_AGENT,
    "InspectWP-Scanner/1.0 (compatible; +https://inspectwp.com/bot)",
    "Mozilla/5.0 (compatible; InspectWP-Scanner/1.0; +https://inspectwp.com/bot)",
)


def rotation_pool() -> tuple[str, ...]:
    """The agents available for rotation.

    The third entry begins `Mozilla/5.0 (compatible; ...)`, which is the
    conventional form for a well-behaved bot and is how many servers decide to
    return HTML rather than a minimal response. It still names InspectWP and a
    contact URL — the compatibility token is about being SERVED correctly, not
    about passing as a browser.
    """
    return _ROTATION_POOL


def rotate() -> Iterator[str]:
    """An endless cycle over the pool.

    NOT USED BY ANY PHASE 1 MODULE. Provided so a future comparison rule has a
    mechanism rather than inventing one — and so that if rotation is ever
    wanted, it is reached for here, where the constraint above is written down.
    """
    return itertools.cycle(_ROTATION_POOL)


__all__ = [
    "SCANNER_USER_AGENT",
    "VERIFICATION_USER_AGENT",
    "rotate",
    "rotation_pool",
]
