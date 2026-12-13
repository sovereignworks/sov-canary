import hashlib
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from sov_canary.budget import DiagnosticsTracker


SERVICE = "sov-canary"
SHA = "abc123"
REQUESTS = [("/ping", 200), ("/missing", 404), ("/ping", 429)]


class DiagnosticsTrackerTests(unittest.TestCase):
    def setUp(self):
        self.tracker = DiagnosticsTracker()

    def test_empty_snapshot_and_independent_instances(self):
        other = DiagnosticsTracker()
        other.record("/ping", 429)
        expected = {
            "service": SERVICE,
            "sha": SHA,
            "requests_total": 0,
            "by_route": {},
            "by_status": {},
            "rate_limited_total": 0,
        }
        self.assert_snapshot(expected)

    def assert_snapshot(self, expected):
        encoded = json.dumps(expected, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(encoded).hexdigest()
        for _ in range(2):
            self.assertEqual(
                self.tracker.snapshot(SERVICE, SHA),
                {**expected, "snapshot_sha256": digest},
            )

    def test_mixed_statuses_and_canonical_digest(self):
        for route, status in REQUESTS:
            self.tracker.record(route, status)
        self.assert_snapshot({
            "service": SERVICE,
            "sha": SHA,
            "requests_total": 3,
            "by_route": {"/ping": 2, "/missing": 1},
            "by_status": {"200": 1, "404": 1, "429": 1},
            "rate_limited_total": 1,
        })

    def test_insertion_order_does_not_change_digest(self):
        other = DiagnosticsTracker()
        for route, status in REQUESTS:
            self.tracker.record(route, status)
        for route, status in REQUESTS[1:] + REQUESTS[:1]:
            other.record(route, status)
        self.assertEqual(self.tracker.snapshot(SERVICE, SHA), other.snapshot(SERVICE, SHA))

    def test_snapshot_isolation_in_both_directions(self):
        self.tracker.record("/ping", 200)
        first = self.tracker.snapshot(SERVICE, SHA)
        self.tracker.record("/ping", 200)
        self.assertEqual(first["by_route"], {"/ping": 1})
        self.assertEqual(first["by_status"], {"200": 1})
        first["by_route"].clear()
        first["by_status"].clear()
        latest = self.tracker.snapshot(SERVICE, SHA)
        self.assertEqual(latest["by_route"], {"/ping": 2})
        self.assertEqual(latest["by_status"], {"200": 2})

    def test_concurrent_records_and_snapshots(self):
        workers = 8
        start = threading.Barrier(workers, timeout=5)

        def record_batch():
            start.wait()
            for _ in range(100):
                for route, status in REQUESTS:
                    self.tracker.record(route, status)
                snapshot = self.tracker.snapshot(SERVICE, SHA)
                total = snapshot["requests_total"]
                self.assertEqual(sum(snapshot["by_route"].values()), total)
                self.assertEqual(sum(snapshot["by_status"].values()), total)
                self.assertEqual(snapshot["rate_limited_total"], snapshot["by_status"]["429"])

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(record_batch) for _ in range(workers)]
            for future in futures:
                future.result()

        batches = workers * 100
        self.assert_snapshot({
            "service": SERVICE,
            "sha": SHA,
            "requests_total": 3 * batches,
            "by_route": {"/ping": 2 * batches, "/missing": batches},
            "by_status": {"200": batches, "404": batches, "429": batches},
            "rate_limited_total": batches,
        })
