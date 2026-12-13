"""Per-server request budgets and diagnostic counters."""

import hashlib
import json
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Callable


class TokenBucketRateLimiter:
    def __init__(
        self,
        rate_limit_rpm: int,
        burst: int,
        clock: Callable[[], float] = time.monotonic,
    ):
        if rate_limit_rpm <= 0 or burst <= 0:
            raise ValueError("rate_limit_rpm and burst must be positive")
        self._rate = rate_limit_rpm / 60.0
        self._burst = burst
        self._clock = clock
        self.lock = threading.RLock()
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def allow(self, client_ip: str) -> tuple[bool, float]:
        """Spend one token or return the seconds until one is available."""
        with self.lock:
            now = self._clock()
            self._expire_full_buckets(now)
            tokens, last = self._buckets.pop(client_ip, (self._burst, now))
            tokens = min(self._burst, tokens + (now - last) * self._rate)
            if tokens < 1:
                self._buckets[client_ip] = (tokens, now)
                return False, (1 - tokens) / self._rate
            self._buckets[client_ip] = (tokens - 1, now)
            return True, 0.0

    def clear(self) -> None:
        with self.lock:
            self._buckets.clear()

    def _expire_full_buckets(self, now: float) -> None:
        # Oldest first. After a full refill interval even an empty bucket
        # is indistinguishable from a new one.
        while self._buckets:
            _, last = next(iter(self._buckets.values()))
            if (now - last) * self._rate < self._burst:
                break
            self._buckets.popitem(last=False)


class DiagnosticsTracker:
    def __init__(self, limiter: TokenBucketRateLimiter | None = None):
        self.limiter = limiter
        # A request holds this lock across admission, recording and any snapshot.
        self.lock = limiter.lock if limiter is not None else threading.RLock()
        self._requests_total = 0
        self._by_route: Counter[str] = Counter()
        self._by_status: Counter[str] = Counter()

    def reset(self) -> int:
        """Clear counters and all client budgets, returning the previous total."""
        with self.lock:
            total = self._requests_total
            self._requests_total = 0
            self._by_route.clear()
            self._by_status.clear()
            if self.limiter is not None:
                self.limiter.clear()
            return total

    def record(self, route: str, status: int) -> int:
        """Record one response and return the inclusive request count."""
        with self.lock:
            self._requests_total += 1
            self._by_route[route] += 1
            self._by_status[str(status)] += 1
            return self._requests_total

    def snapshot(self, service: str, sha: str) -> dict:
        with self.lock:
            data = {
                "service": service,
                "sha": sha,
                "requests_total": self._requests_total,
                "by_route": dict(self._by_route),
                "by_status": dict(self._by_status),
                "rate_limited_total": self._by_status["429"],
            }
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        data["snapshot_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return data
