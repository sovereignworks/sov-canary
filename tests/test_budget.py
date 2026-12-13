import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from sov_canary.budget import RateLimiter


IP = "192.0.2.1"


class RateLimiterTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.limiter = RateLimiter(rate_limit_rpm=60, burst=2, clock=lambda: self.now)

    def test_exhaustion_and_fractional_refill(self):
        self.assertEqual(self.limiter.allow(IP), (True, 0.0))
        self.assertEqual(self.limiter.allow(IP), (True, 0.0))
        self.assertEqual(self.limiter.allow(IP), (False, 1.0))
        self.now += 0.5
        self.assertEqual(self.limiter.allow(IP), (False, 0.5))
        self.now += 0.5
        self.assertEqual(self.limiter.allow(IP), (True, 0.0))
        self.assertEqual(self.limiter.allow(IP), (False, 1.0))

    def test_success_preserves_fractional_balance(self):
        limiter = RateLimiter(30, 2, clock=lambda: self.now)
        self.assertEqual(limiter.allow(IP), (True, 0.0))
        self.now += 0.5
        self.assertEqual(limiter.allow(IP), (True, 0.0))
        self.assertEqual(limiter.allow(IP), (False, 1.5))

    def test_long_idle_period_caps_refill_at_burst(self):
        self.assertEqual(self.limiter.allow(IP), (True, 0.0))
        self.now += 600
        self.assertEqual(self.limiter.allow(IP), (True, 0.0))
        self.assertEqual(self.limiter.allow(IP), (True, 0.0))
        self.assertEqual(self.limiter.allow(IP), (False, 1.0))

    def test_ips_have_independent_buckets(self):
        other = "192.0.2.2"
        for ip in (IP, other):
            self.assertEqual(self.limiter.allow(ip), (True, 0.0))
            self.assertEqual(self.limiter.allow(ip), (True, 0.0))
            self.assertEqual(self.limiter.allow(ip), (False, 1.0))
        self.assertEqual(self.limiter.allow(IP), (False, 1.0))

    def test_concurrent_consumption_of_fresh_bucket(self):
        workers = 16
        start = threading.Barrier(workers, timeout=5)

        def attempt():
            start.wait()
            return self.limiter.allow(IP)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(attempt) for _ in range(workers)]
            results = [future.result() for future in futures]
        self.assertCountEqual(results, [(True, 0.0)] * 2 + [(False, 1.0)] * (workers - 2))

    def test_nonpositive_limits_are_invalid(self):
        for rpm, burst in ((0, 1), (-1, 1), (60, 0), (60, -1)):
            with self.subTest(rpm=rpm, burst=burst), self.assertRaises(ValueError):
                RateLimiter(rpm, burst)
