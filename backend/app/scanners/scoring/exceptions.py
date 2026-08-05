"""Scoring failures.

PURPOSE
    Give each way scoring can refuse its own type, so a caller can tell a
    configuration mistake from a missing historical algorithm.

RESPONSIBILITIES
    Classification. No HTTP concern — scoring runs in a worker.

ARCHITECTURE DECISIONS
    SCORING NEVER FAILS A SCAN. Every exception here is raised at CONFIGURATION
    time — a weight table that does not sum, an algorithm version that was never
    published — and none of them is reachable from the shape of a customer's
    findings. A site with fifty critical findings scores zero; it does not raise.

    That matters because the score is the last stage of the scan. An exception
    reachable from scan data would mean a customer's unusual site left their scan
    without a score, or worse, at `running` forever.

    `UnknownScoreVersionError` IS THE ONE THAT WILL BE SEEN IN PRODUCTION, and it
    is deliberately loud. A scan stamped `score_algorithm_version = "1.0.0"` whose
    algorithm has been deleted cannot be re-explained, and `scan_sessions.md` §8
    versions the algorithm precisely so that never happens. Refusing is how the
    deletion is noticed; silently falling back to the current algorithm would
    rewrite a historical score, which `finding_instances.md` §11 forbids.
"""

from __future__ import annotations


class ScoringError(Exception):
    """Base class for every deliberate scoring failure."""


class UnknownScoreVersionError(ScoringError):
    """A scan cites a scoring algorithm version that is not registered.

    See ARCHITECTURE DECISIONS. The remedy is to restore the version, never to
    recompute with a newer one.
    """

    def __init__(self, version: str, available: tuple[str, ...]) -> None:
        self.version = version
        self.available = available
        super().__init__(
            f"Score algorithm version {version!r} is not registered "
            f"(available: {', '.join(available) or 'none'}). A historical score must be "
            "explained by the algorithm that produced it, never by a newer one."
        )


class InvalidWeightsError(ScoringError):
    """A weight table is unusable.

    Raised for a negative weight, a severity missing from the table, or a category
    weight set that is entirely zero. Checked when a `ScoringConfig` is built, so a
    deployment with a broken override fails at import rather than producing scores
    nobody can defend.
    """


__all__ = ["InvalidWeightsError", "ScoringError", "UnknownScoreVersionError"]
