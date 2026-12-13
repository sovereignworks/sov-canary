import json
import os
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from sov_canary.server import make_server, resolve_sha


SHA = "a" * 40
VERSION = {"service": "sov-canary", "sha": SHA, "nonce": "n123"}
SMOKE = Path(__file__).resolve().parent.parent / "scripts" / "smoke.sh"


class CanaryTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server("127.0.0.1", 0, sha=SHA, nonce="n123")
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def assert_json_response(self, response, status, payload):
        self.assertEqual(response.status, status)
        self.assertEqual(response.headers.get_content_type(), "application/json")
        self.assertEqual(json.load(response), payload)

    def test_version(self):
        with urlopen(f"{self.base_url}/version", timeout=5) as response:
            self.assert_json_response(response, 200, VERSION)

    def test_health(self):
        with urlopen(f"{self.base_url}/health", timeout=5) as response:
            self.assert_json_response(response, 200, {"ok": True})

    def test_ready(self):
        with urlopen(f"{self.base_url}/ready", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "application/json")
            payload = json.load(response)
            self.assertEqual(
                payload, {"service": "sov-canary", "ready": True, "sha": SHA}
            )
            self.assertIs(payload["ready"], True)

    def test_status(self):
        with urlopen(f"{self.base_url}/status", timeout=5) as response:
            self.assert_json_response(
                response, 200, {"service": "sov-canary", "ok": True, "sha": SHA}
            )

    def test_info(self):
        with urlopen(f"{self.base_url}/info", timeout=5) as response:
            self.assert_json_response(
                response,
                200,
                {
                    "service": "sov-canary",
                    "endpoints": ["/health", "/version", "/status", "/info"],
                    "sha": SHA,
                },
            )

    def test_echo_headers(self):
        request = Request(
            f"{self.base_url}/echo-headers", headers={"X-Phase3-Proof": "CaseSensitive"}
        )
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "application/json")
            payload = json.load(response)
            headers = payload["headers"]
            self.assertEqual(
                payload, {"service": "sov-canary", "headers": headers, "sha": SHA}
            )
            self.assertEqual(headers["x-phase3-proof"], "CaseSensitive")
            self.assertEqual(headers["host"], f"127.0.0.1:{self.server.server_port}")
            for name in headers:
                self.assertEqual(name, name.lower())

    def test_probe_lists_all_get_routes(self):
        with urlopen(f"{self.base_url}/probe", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "application/json")
            payload = json.load(response)
            self.assertIs(payload["ok"], True)
            self.assertEqual(
                payload,
                {
                    "service": "sov-canary",
                    "ok": True,
                    "endpoints": [
                        "/echo-headers",
                        "/health",
                        "/info",
                        "/metrics",
                        "/ping",
                        "/probe",
                        "/ready",
                        "/status",
                        "/version",
                    ],
                    "sha": SHA,
                },
            )

    def test_missing(self):
        with self.assertRaises(HTTPError) as raised:
            urlopen(f"{self.base_url}/missing", timeout=5)
        with raised.exception as response:
            self.assert_json_response(response, 404, {"error": "not_found"})

    def test_smoke(self):
        url = f"{self.base_url}/version"
        match = subprocess.run(
            [SMOKE, SHA, url], capture_output=True, text=True, timeout=10
        )
        self.assertEqual(match.returncode, 0, match.stderr)
        self.assertEqual(json.loads(match.stdout), VERSION)

        mismatch = subprocess.run(
            [SMOKE, "b" * 40, url], capture_output=True, text=True, timeout=10
        )
        self.assertEqual(mismatch.returncode, 1)
        self.assertIn("SHA mismatch", mismatch.stderr)

    def assert_metrics(self, count, *, base_url=None, sha=SHA):
        with urlopen(f"{base_url or self.base_url}/metrics", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Type"], "application/json")
            body = response.read()
            self.assertEqual(response.headers["Content-Length"], str(len(body)))
            payload = json.loads(body)
            self.assertIs(type(payload["requests_total"]), int)
            self.assertEqual(
                payload, {"service": "sov-canary", "requests_total": count, "sha": sha}
            )
            return payload

    def test_metrics_counts_itself_and_matches_version(self):
        self.assert_metrics(1)
        metrics = self.assert_metrics(2)
        with urlopen(f"{self.base_url}/version", timeout=5) as response:
            self.assertEqual(metrics["sha"], json.load(response)["sha"])

    def test_metrics_counts_other_routes_and_missing_paths(self):
        with urlopen(f"{self.base_url}/health", timeout=5) as response:
            self.assert_json_response(response, 200, {"ok": True})
        with self.assertRaises(HTTPError) as raised:
            urlopen(f"{self.base_url}/nope", timeout=5)
        with raised.exception as response:
            self.assert_json_response(response, 404, {"error": "not_found"})
        self.assert_metrics(3)

    def test_metrics_counts_concurrent_gets(self):
        def get_health():
            with urlopen(f"{self.base_url}/health", timeout=10) as response:
                self.assert_json_response(response, 200, {"ok": True})

        with ThreadPoolExecutor(max_workers=50) as pool:
            requests = [pool.submit(get_health) for _ in range(50)]
            for request in requests:
                request.result()
        self.assert_metrics(51)

    def test_metrics_isolates_server_instances(self):
        self.assert_metrics(1)
        with make_server(port=0, sha="other-sha") as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                other_url = f"http://127.0.0.1:{server.server_port}"
                self.assert_metrics(1, base_url=other_url, sha="other-sha")
                self.assert_metrics(2)
                self.assert_metrics(2, base_url=other_url, sha="other-sha")
            finally:
                server.shutdown()
                thread.join()


class PingTests(unittest.TestCase):
    def test_ping(self):
        server = make_server(port=0, sha="abc123", nonce="n")
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        base_url = f"http://127.0.0.1:{server.server_port}"

        with urlopen(f"{base_url}/ping", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Type"], "application/json")
            body = response.read()
            self.assertEqual(response.headers["Content-Length"], str(len(body)))
            payload = json.loads(body)
            self.assertEqual(
                payload, {"pong": True, "service": "sov-canary", "sha": "abc123"}
            )
            self.assertIs(payload["pong"], True)

        with urlopen(f"{base_url}/version", timeout=5) as response:
            self.assertEqual(payload["sha"], json.load(response)["sha"])


class ResolveShaTests(unittest.TestCase):
    def test_version_file_and_environment_override(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            version_file = Path(directory) / "VERSION"
            os.environ.pop("SOV_CANARY_SHA", None)
            self.assertEqual(resolve_sha(version_file), "dev")
            version_file.write_text(f"{SHA}\n", encoding="utf-8")
            self.assertEqual(resolve_sha(version_file), SHA)
            os.environ["SOV_CANARY_SHA"] = "b" * 40
            self.assertEqual(resolve_sha(version_file), "b" * 40)
