from dataclasses import dataclass, field


@dataclass
class HttpResponse:
    """The result of a single HTTP fetch.

    ``get()`` returns one of these on EVERY call — success or failure —
    so callers always receive the same, predictable shape.
    """

    url: str
    success: bool
    status_code: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    text: str = ""
    elapsed_ms: float | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        """True when the request succeeded with a 2xx status code."""
        return self.success and self.status_code is not None and 200 <= self.status_code < 300
