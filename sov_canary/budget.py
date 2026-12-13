import threading
import time
from collections.abc import Callable


class RateLimiter:
    """Maintain a separate token bucket for each client IP."""

    def __init__(
        self,
        rate_limit_rpm: int,
        burst: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if rate_limit_rpm <= 0 or burst <= 0:
            raise ValueError("rate_limit_rpm and burst must be positive")
        self._rate = rate_limit_rpm / 60.0
        self._burst = burst
        self._clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_ip: str) -> tuple[bool, float]:
        """Consume one token if available and return admission and retry delay in seconds."""
        with self._lock:
            now = self._clock()
            tokens, updated = self._buckets.get(client_ip, (self._burst, now))
            tokens = min(self._burst, tokens + (now - updated) * self._rate)
            if tokens < 1:
                self._buckets[client_ip] = (tokens, now)
                return False, (1 - tokens) / self._rate

            self._buckets[client_ip] = (tokens - 1, now)
            return True, 0.0
