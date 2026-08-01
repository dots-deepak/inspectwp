import logging
import sys


def configure_logging(level: int = logging.INFO) -> None:
    """Configure application-wide logging.

    Call this ONCE, at application startup. Every module then gets its
    own logger via ``logging.getLogger(__name__)`` and inherits this setup.
    """
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
