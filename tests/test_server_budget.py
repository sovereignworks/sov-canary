import hashlib
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection

from sov_canary.server import make_server


class ServerBudgetTests(unittest.TestCase):
    now = 0.0

    def start_server(self, **options):
        server = make_server(port=0, sha="abc123", clock=lambda: self.now, **options)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server.server_address

    def get(self, address, path, expected=200, retry=None):
        connection = HTTPConnection(*address, timeout=5)
        try:
            connection.request("GET", path)
            with connection.getresponse() as response:
                body = response.read()
                if expected is not None:
                    self.assertEqual(response.status, expected)
                self.assertEqual(response.getheader("Content-Type"), "application/json")
                self.assertEqual(response.getheader("Content-Length"), str(len(body)))
                payload = json.loads(body)
                if expected is None:
                    return response.status
                self.assertEqual(response.getheader("Retry-After"), retry)
                return payload
        finally:
            connection.close()

    def test_disabled_and_missing_route(self):
        address = self.start_server(burst=1)
        self.get(address, "/ping")
        self.assertEqual(self.get(address, "/missing", 404), {"error": "not_found"})
        self.assertEqual(self.get(address, "/metrics"), {
            "service": "sov-canary", "sha": "abc123", "requests_total": 3,
        })
        snapshot = self.get(address, "/diagnostics")
        self.assertEqual(snapshot["by_status"], {"200": 3, "404": 1})
        self.assertEqual(snapshot["by_route"]["/missing"], 1)
        self.assertEqual(snapshot["rate_limited_total"], 0)

    def test_unmatched_targets_share_one_counter_even_when_rejected(self):
        unlimited = self.start_server()
        limited = self.start_server(rate_limit_rpm=60, burst=1)
        self.get(limited, "/ping")
        for i in range(20):
            for target in (f"/x{i}", f"/ping?a={i}"):
                self.get(unlimited, target, 404)
                self.get(limited, target, 429, "1")

        self.now += 1
        admitted = self.get(unlimited, "/diagnostics")
        self.assertEqual(admitted["by_route"], {"/missing": 40, "/diagnostics": 1})
        self.assertEqual(admitted["by_status"], {"404": 40, "200": 1})
        throttled = self.get(limited, "/diagnostics")
        self.assertEqual(throttled["by_route"], {
            "/ping": 1, "/missing": 40, "/diagnostics": 1,
        })
        self.assertEqual(throttled["by_status"], {"429": 40, "200": 2})
        self.assertEqual(throttled["rate_limited_total"], 40)

    def test_shared_budget_refill_and_canonical_snapshot(self):
        address = self.start_server(rate_limit_rpm=60, burst=1)
        rejection = {"error": "rate_limited", "retry_after_s": 1.0}
        self.get(address, "/ping")
        self.assertEqual(self.get(address, "/version", 429, "1"), rejection)
        self.get(address, "/health")
        self.get(address, "/ready")
        self.assertEqual(self.get(address, "/diagnostics", 429, "1"), rejection)

        self.now += 1
        snapshot = self.get(address, "/diagnostics")
        expected = {
            "service": "sov-canary",
            "sha": "abc123",
            "requests_total": 6,
            "by_route": {"/ping": 1, "/version": 1, "/health": 1, "/ready": 1,
                         "/diagnostics": 2},
            "by_status": {"200": 4, "429": 2},
            "rate_limited_total": 2,
        }
        canonical = json.dumps(expected, sort_keys=True, separators=(",", ":"))
        expected["snapshot_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
        self.assertEqual(snapshot, expected)
        self.get(address, "/metrics", 429, "1")
        self.now += 1
        self.assertEqual(self.get(address, "/metrics")["requests_total"], 8)

    def test_default_burst_free_probes_and_fractional_retry(self):
        address = self.start_server(rate_limit_rpm=2)
        self.get(address, "/health")
        self.get(address, "/ready")
        self.get(address, "/metrics")
        self.get(address, "/missing", 404)
        self.now += 28.7656
        self.assertEqual(self.get(address, "/unknown", 429, "2"), {
            "error": "rate_limited", "retry_after_s": 1.234,
        })

    def test_concurrent_budget_and_instance_isolation(self):
        first = self.start_server(rate_limit_rpm=60, burst=3)
        second = self.start_server(rate_limit_rpm=60, burst=3)
        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(lambda _: self.get(first, "/ping", None), range(18)))
        self.assertCountEqual(statuses, [200] * 3 + [429] * 15)
        self.assertEqual(self.get(second, "/diagnostics")["requests_total"], 1)
        self.now += 1
        snapshot = self.get(first, "/diagnostics")
        self.assertEqual(snapshot["requests_total"], 19)
        self.assertEqual(snapshot["by_status"], {"200": 4, "429": 15})
        self.assertEqual(snapshot["rate_limited_total"], 15)
