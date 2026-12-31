"""Per-request state and bounded request accounting."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class ScanContext:
    max_requests: int = 10
    max_concurrency: int = 4
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    _requests_used: int = field(default=0, init=False, repr=False)
    _request_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)
    semaphore: asyncio.Semaphore = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if self.max_requests < 1 or self.max_concurrency < 1:
            raise ValueError("scan limits must be positive")
        self.semaphore = asyncio.Semaphore(self.max_concurrency)

    @property
    def requests_used(self) -> int:
        """Return the number of SafeFetch network attempts consumed so far."""
        return self._requests_used

    async def consume_request(self) -> None:
        async with self._request_lock:
            if self._requests_used >= self.max_requests:
                raise RequestBudgetExceeded
            self._requests_used += 1


class RequestBudgetExceeded(Exception):
    """The per-scan HTTP request allowance is exhausted."""
