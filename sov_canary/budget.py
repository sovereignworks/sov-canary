import hashlib
import json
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


class DiagnosticsTracker:
    """Count requests by route and HTTP status for one service instance."""

    def __init__(self) -> None:
        self._requests_total = 0
        self._by_route: dict[str, int] = {}
        self._by_status: dict[str, int] = {}
        self._rate_limited_total = 0
        self._lock = threading.Lock()

    def record(self, route: str, status: int) -> int:
        """Record one response and return its request count under the same lock."""
        code = str(status)
        with self._lock:
            self._requests_total += 1
            self._by_route[route] = self._by_route.get(route, 0) + 1
            self._by_status[code] = self._by_status.get(code, 0) + 1
            if status == 429:
                self._rate_limited_total += 1
            return self._requests_total

    def snapshot(self, service: str, sha: str) -> dict:
        with self._lock:
            payload = {
                "service": service,
                "sha": sha,
                "requests_total": self._requests_total,
                "by_route": self._by_route.copy(),
                "by_status": self._by_status.copy(),
                "rate_limited_total": self._rate_limited_total,
            }

        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        payload["snapshot_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return payload
