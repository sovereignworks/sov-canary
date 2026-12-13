import hashlib
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection

from sov_canary.budget import DiagnosticsTracker, TokenBucketRateLimiter
from sov_canary.server import _CanaryApp, make_server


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

    def test_reset_restores_every_budget_and_preserves_refill(self):
        now = 0.0
        app = _CanaryApp("abc", "nonce", TokenBucketRateLimiter(30, 2, lambda: now))
        clients = ("192.0.2.1", "192.0.2.2")
        for ip in clients:
            self.assertEqual(app.get("/ping", ip)[0], 200)
            self.assertEqual(app.get("/missing", ip)[0], 404)
            self.assertEqual(app.get("/ping", ip)[0], 429)
        before = app.tracker.snapshot("service", "abc")
        self.assertEqual(before["by_status"], {"200": 2, "404": 2, "429": 2})
        self.assertEqual(before["rate_limited_total"], 2)
        self.assertEqual(app.tracker.reset(), 6)
        self.assertEqual(app.tracker.snapshot("service", "abc"),
                         DiagnosticsTracker().snapshot("service", "abc"))
        self.assertEqual(app.tracker.reset(), 0)
        for ip in clients:
            self.assertEqual([app.get("/ping", ip)[0] for _ in range(3)], [200, 200, 429])
        now = 1.0
        self.assertEqual(app.get("/ping", clients[0])[1]["retry_after_s"], 1.0)
        now = 2.0
        self.assertEqual(app.get("/ping", clients[0])[0], 200)

    def test_reset_waits_for_admitted_request_and_its_snapshot(self):
        admitted = threading.Event()
        resume = threading.Event()

        class PausingLimiter(TokenBucketRateLimiter):
            def allow(self, client_ip):
                result = super().allow(client_ip)
                admitted.set()
                if not resume.wait(5):
                    raise TimeoutError("request did not resume")
                return result

        app = _CanaryApp("abc", "nonce", PausingLimiter(60, 1, lambda: 0.0))
        contended = threading.Event()

        def reset_during_request():
            if app.tracker.lock.acquire(blocking=False):
                app.tracker.lock.release()
                self.fail("request released the lock before recording")
            contended.set()
            return app.tracker.reset()

        with ThreadPoolExecutor(max_workers=2) as pool:
            request = pool.submit(app.get, "/diagnostics", "192.0.2.1")
            try:
                self.assertTrue(admitted.wait(5))
                reset = pool.submit(reset_during_request)
                self.assertTrue(contended.wait(5))
            finally:
                resume.set()
            self.assertEqual(request.result()[1]["by_route"], {"/diagnostics": 1})
            self.assertEqual(reset.result(), 1)
        self.assertEqual(app.tracker.snapshot("service", "abc")["requests_total"], 0)
        self.assertEqual(app.get("/ping", "192.0.2.1")[0], 200)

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
        return server

    def get(self, path, status=200):
        return self.request("GET", path, status, {})

    def request(self, method, path, status, headers):
        connection = HTTPConnection(*self.address, timeout=5)
        try:
            connection.request(method, path, headers=headers)
            with connection.getresponse() as response:
                self.assertEqual(response.status, status)
                self.assertEqual(response.headers["Content-Type"], "application/json")
                body = response.read()
                self.assertEqual(response.headers["Content-Length"], str(len(body)))
                return response.headers, json.loads(body)
        finally:
            connection.close()

    def post_reset(self, token="secret", status=200):
        headers = {} if token is None else {"X-Canary-Reset-Token": token}
        response, payload = self.request("POST", "/admin/reset-diagnostics", status, headers)
        self.assertNotIn("Retry-After", response)
        if status == 403:
            self.assertEqual(payload, {"error": "forbidden"})
            return
        total = payload["previous_total"]
        self.assertIs(type(total), int)
        self.assertIs(payload["reset"], True)
        self.assertEqual(payload, {"reset": True, "previous_total": total, "sha": "abc"})
        return total

    def test_denied_reset_preserves_counters_and_remaining_budget(self):
        cases = [
            ({}, "secret"),
            ({"reset_token": ""}, ""),
            ({"reset_token": ""}, "secret"),
            ({"reset_token": "secret"}, None),
            ({"reset_token": "secret"}, ""),
            ({"reset_token": "secret"}, "wrong"),
            ({"reset_token": "secret"}, "sécret"),
        ]
        for options, token in cases:
            with self.subTest(options=options, token=token):
                server = self.start_server(rate_limit_rpm=60, burst=2, **options)
                self.get("/ping")
                before = server.diagnostics.snapshot("sov-canary", "abc")
                self.post_reset(token, 403)
                self.assertEqual(server.diagnostics.snapshot("sov-canary", "abc"), before)
                self.get("/ping")
                self.get("/ping", 429)

    def test_exhausted_client_can_reset_at_frozen_time(self):
        self.start_server(rate_limit_rpm=60, burst=1, reset_token="secret")
        self.get("/ping")
        self.get("/ping", 429)
        self.post_reset("wrong", 403)
        self.assertEqual(self.post_reset(), 2)
        _, snapshot = self.get("/diagnostics")
        self.assertEqual(snapshot["requests_total"], 1)
        self.assertEqual(snapshot["by_route"], {"/diagnostics": 1})
        self.assertEqual(snapshot["by_status"], {"200": 1})
        self.assertEqual(snapshot["rate_limited_total"], 0)

    def test_repeated_reset_without_limiter(self):
        self.start_server(reset_token="secret")
        self.get("/admin/reset-diagnostics", 404)
        self.assertEqual(self.post_reset(), 1)
        self.assertEqual(self.post_reset(), 0)

    def test_concurrent_resets_return_prior_count_only_once(self):
        self.start_server(reset_token="secret", rate_limit_rpm=60, burst=1)
        self.get("/ping")
        start = threading.Barrier(2, timeout=5)

        def reset():
            start.wait()
            return self.post_reset()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reset) for _ in range(2)]
            self.assertCountEqual([future.result() for future in futures], [1, 0])

    def test_internal_reset_restores_ping_at_frozen_time(self):
        server = self.start_server(rate_limit_rpm=60, burst=1)
        self.get("/ping")
        self.get("/ping", 429)
        total = server.diagnostics.reset()
        self.assertIs(type(total), int)
        self.assertEqual(total, 2)
        self.assertEqual(server.diagnostics.snapshot("sov-canary", "abc"),
                         DiagnosticsTracker().snapshot("sov-canary", "abc"))
        self.get("/ping")
        self.get("/ping", 429)

    def test_reset_without_limiter_is_per_server(self):
        first = self.start_server()
        self.get("/missing", 404)
        second = self.start_server()
        self.get("/health")
        self.assertEqual(first.diagnostics.reset(), 1)
        self.assertEqual(first.diagnostics.reset(), 0)
        self.assertEqual(second.diagnostics.reset(), 1)
        self.assertEqual(self.get("/metrics")[1]["requests_total"], 1)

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
