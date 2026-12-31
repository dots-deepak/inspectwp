"""Small validated runtime configuration for the common core."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    request_timeout_seconds: float = 8.0
    max_response_bytes: int = 1_000_000
    max_redirects: int = 5

    @classmethod
    def from_environment(cls) -> "Settings":
        settings = cls(
            request_timeout_seconds=float(os.getenv("INSPECT_WP_REQUEST_TIMEOUT", "8")),
            max_response_bytes=int(os.getenv("INSPECT_WP_MAX_RESPONSE_BYTES", "1000000")),
            max_redirects=int(os.getenv("INSPECT_WP_MAX_REDIRECTS", "5")),
        )
        if settings.request_timeout_seconds <= 0:
            raise ValueError("INSPECT_WP_REQUEST_TIMEOUT must be positive")
        if settings.max_response_bytes < 1 or settings.max_redirects < 0:
            raise ValueError("response and redirect limits are invalid")
        return settings
