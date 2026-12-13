import hashlib
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection

from sov_canary.budget import DiagnosticsTracker, TokenBucketRateLimiter
from sov_canary.server import make_server


class BudgetTests(unittest.TestCase):
    def test_exhaustion_fractional_refill_and_capacity_per_ip(self):
        now = 0.0
        limiter = TokenBucketRateLimiter(30, 2, lambda: now)
        for _ in range(2):
            self.assertEqual(limiter.allow("192.0.2.1"), (True, 0.0))
        self.assertEqual(limiter.allow("192.0.2.1"), (False, 2.0))
        self.assertEqual(limiter.allow("192.0.2.2"), (True, 0.0))
        now = 0.75
        self.assertEqual(limiter.allow("192.0.2.1"), (False, 1.25))
        now = 2.0
        self.assertEqual(limiter.allow("192.0.2.1"), (True, 0.0))
        self.assertEqual(limiter.allow("192.0.2.1"), (False, 2.0))
        now = 200.0
        self.assertEqual([limiter.allow("192.0.2.1")[0] for _ in range(3)], [True, True, False])

    def test_reset_restores_all_clients(self):
        limiter = TokenBucketRateLimiter(60, 1, lambda: 0.0)
        clients = ("192.0.2.1", "192.0.2.2")
        for client in clients:
            self.assertTrue(limiter.allow(client)[0])
            self.assertFalse(limiter.allow(client)[0])
        limiter.reset()
        for client in clients:
            self.assertTrue(limiter.allow(client)[0])

    def test_invalid_budgets(self):
        for rpm, burst in [(0, 1), (-1, 1), (1, 0), (1, -1)]:
            with self.subTest(rpm=rpm, burst=burst), self.assertRaises(ValueError):
                TokenBucketRateLimiter(rpm, burst)

    def test_snapshot_is_detached_and_independent_of_record_order(self):
        first = DiagnosticsTracker()
        second = DiagnosticsTracker()
        events = [("/version", 200), ("/ping", 429)]
        for event in events:
            first.record(*event)
        for event in reversed(events):
            second.record(*event)
        snapshot = first.snapshot("service", "sha")
        self.assertEqual(snapshot, second.snapshot("service", "sha"))
        snapshot["by_route"].clear()
        snapshot["by_status"].clear()
        self.assertEqual(first.snapshot("service", "sha"), second.snapshot("service", "sha"))

    def test_concurrent_budget_and_snapshots(self):
        limiter = TokenBucketRateLimiter(60, 13, lambda: 0.0)
        tracker = DiagnosticsTracker()
        start = threading.Barrier(12, timeout=5)

        def worker():
            start.wait()
            for _ in range(100):
                allowed, _ = limiter.allow("192.0.2.1")
                tracker.record("/ping", 200 if allowed else 429)
                snapshot = tracker.snapshot("service", "sha")
                total = snapshot["requests_total"]
                self.assertEqual(sum(snapshot["by_status"].values()), total)
                self.assertEqual(snapshot["by_route"], {"/ping": total})
                limited = snapshot["by_status"].get("429", 0)
                self.assertEqual(snapshot["rate_limited_total"], limited)

        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(worker) for _ in range(12)]
            for future in futures:
                future.result()
        self.assertEqual(tracker.snapshot("service", "sha")["by_status"], {"200": 13, "429": 1187})


class BudgetHTTPTests(unittest.TestCase):
    def start_server(self, **options):
        self.now = 0.0
        server = make_server(port=0, sha="abc", clock=lambda: self.now, **options)
        self.addCleanup(server.server_close)
        self.address = server.server_address
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def get(self, path, status=200):
        return self.request("GET", path, status, {})

    def reset(self, token, status=200):
        headers = {} if token is None else {"X-Canary-Reset-Token": token}
        _, payload = self.request("POST", "/admin/reset-diagnostics", status, headers)
        return payload

    def request(self, method, path, status, headers):
        connection = HTTPConnection(*self.address, timeout=5)
        try:
            connection.request(method, path, headers=headers)
            with connection.getresponse() as response:
                self.assertEqual(response.status, status)
                self.assertEqual(response.headers["Content-Type"], "application/json")
                return response.headers, json.load(response)
        finally:
            connection.close()

    def test_reset_disabled_by_default(self):
        self.start_server()
        self.assertEqual(self.reset("secret", 403), {"error": "forbidden"})

    def test_empty_reset_token_disables_reset(self):
        self.start_server(reset_token="")
        self.assertEqual(self.reset("", 403), {"error": "forbidden"})

    def test_reset_with_exhausted_budget(self):
        self.start_server(rate_limit_rpm=1, burst=1, reset_token="secret")
        self.get("/ping")
        for token in (None, "wrong"):
            self.assertEqual(self.reset(token, 403), {"error": "forbidden"})
            self.get("/version", 429)

        self.assertEqual(
            self.reset("secret"), {"reset": True, "previous_total": 3, "sha": "abc"}
        )
        _, snapshot = self.get("/diagnostics")
        self.assertEqual(snapshot["requests_total"], 1)
        self.assertEqual(snapshot["by_route"], {"/diagnostics": 1})
        self.assertEqual(snapshot["by_status"], {"200": 1})
        self.assertEqual(snapshot["rate_limited_total"], 0)
        self.get("/ping", 429)

    def test_concurrent_resets_claim_previous_total_once_without_limiter(self):
        self.start_server(reset_token="secret")
        self.get("/health")
        self.get("/version")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = pool.map(self.reset, ["secret"] * 4)
            self.assertCountEqual([r["previous_total"] for r in results], [2, 0, 0, 0])
        _, metrics = self.get("/metrics")
        self.assertEqual(metrics["requests_total"], 1)

    def test_only_probes_bypass_exhausted_budget(self):
        self.start_server(rate_limit_rpm=45, burst=1)
        self.get("/health")
        self.get("/ready")
        self.get("/version")
        self.get("/health")
        self.get("/ready")
        paths = ("/version", "/ping", "/status", "/info", "/metrics", "/diagnostics", "/missing")
        for path in paths:
            with self.subTest(path=path):
                headers, payload = self.get(path, 429)
                self.assertEqual(headers["Retry-After"], "2")
                self.assertEqual(payload, {"error": "rate_limited", "retry_after_s": 1.333})
        self.now = 1.5
        headers, metrics = self.get("/metrics")
        self.assertNotIn("Retry-After", headers)
        self.assertEqual(metrics["requests_total"], 13)

    def test_exact_diagnostics_and_canonical_digest(self):
        self.start_server(rate_limit_rpm=2)
        self.get("/health")
        self.get("/missing", 404)
        self.get("/ping")
        self.get("/diagnostics", 429)
        self.now = 30.0
        _, actual = self.get("/diagnostics")
        expected = {
            "service": "sov-canary",
            "sha": "abc",
            "requests_total": 5,
            "by_route": {"/health": 1, "<unmatched>": 1, "/ping": 1, "/diagnostics": 2},
            "by_status": {"200": 3, "404": 1, "429": 1},
            "rate_limited_total": 1,
        }
        canonical = json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()
        expected["snapshot_sha256"] = hashlib.sha256(canonical).hexdigest()
        self.assertEqual(actual, expected)
