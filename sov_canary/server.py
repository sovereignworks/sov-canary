import hmac
import json
import math
import os
import secrets
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sov_canary.budget import DiagnosticsTracker, TokenBucketRateLimiter


def version_payload(sha: str, nonce: str) -> dict:
    return {"service": "sov-canary", "sha": sha, "nonce": nonce}


def resolve_sha(version_file: Path | None = None) -> str:
    sha = os.environ.get("SOV_CANARY_SHA")
    if sha:
        return sha
    path = version_file if version_file is not None else Path(__file__).resolve().parent.parent / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.exists() else "dev"


class _CanaryApp:
    def __init__(self, sha: str, nonce: str, limiter: TokenBucketRateLimiter | None):
        self.sha = sha
        self.tracker = DiagnosticsTracker(limiter)
        self.routes = {
            "/version": (200, version_payload(sha, nonce)),
            "/health": (200, {"ok": True}),
            "/ping": (200, {"pong": True, "service": "sov-canary", "sha": sha}),
            "/ready": (200, {"service": "sov-canary", "ready": True, "sha": sha}),
            "/status": (200, {"service": "sov-canary", "ok": True, "sha": sha}),
            "/info": (200, {
                "service": "sov-canary",
                "endpoints": ["/health", "/version", "/status", "/info"],
                "sha": sha,
            }),
            "/metrics": (200, {}),
            "/diagnostics": (200, {}),
        }

    def get(self, path: str, client_ip: str) -> tuple[int, dict, int | None]:
        with self.tracker.lock:
            return self._get_locked(path, client_ip)

    def _get_locked(self, path: str, client_ip: str) -> tuple[int, dict, int | None]:
        route = path if path in self.routes else "<unmatched>"
        if self.tracker.limiter is not None and route not in ("/health", "/ready"):
            allowed, retry_after = self.tracker.limiter.allow(client_ip)
            if not allowed:
                self.tracker.record(route, 429)
                payload = {"error": "rate_limited", "retry_after_s": round(retry_after, 3)}
                return 429, payload, math.ceil(retry_after)

        status, payload = self.routes.get(route, (404, {"error": "not_found"}))
        count = self.tracker.record(route, status)
        if route == "/metrics":
            payload = {"service": "sov-canary", "requests_total": count, "sha": self.sha}
        elif route == "/diagnostics":
            payload = self.tracker.snapshot("sov-canary", self.sha)
        return status, payload, None


def make_server(
    host: str = "127.0.0.1",
    port: int = 8089,
    *,
    sha: str | None = None,
    nonce: str | None = None,
    rate_limit_rpm: int | None = None,
    burst: int | None = None,
    clock: Callable[[], float] | None = None,
    reset_token: str | None = None,
) -> ThreadingHTTPServer:
    sha = resolve_sha() if sha is None else sha
    if nonce is None:
        nonce = os.environ.get("SOV_CANARY_NONCE") or secrets.token_hex(8)
    limiter = None
    if rate_limit_rpm is not None:
        limiter = TokenBucketRateLimiter(
            rate_limit_rpm,
            rate_limit_rpm if burst is None else burst,
            time.monotonic if clock is None else clock,
        )
    app = _CanaryApp(sha, nonce, limiter)
    expected_token = (reset_token or "").encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._send_json(*app.get(self.path, self.client_address[0]))

        def do_POST(self):
            if self.path != "/admin/reset-diagnostics":
                self.send_error(501, "Unsupported method ('POST')")
                return

            token = self.headers.get("X-Canary-Reset-Token", "")
            if not expected_token or not hmac.compare_digest(token.encode("utf-8"), expected_token):
                self._send_json(403, {"error": "forbidden"})
                return

            previous_total = app.tracker.reset()
            self._send_json(200, {"reset": True, "previous_total": previous_total, "sha": app.sha})

        def _send_json(self, status: int, payload: dict, retry_after: int | None = None):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if retry_after is not None:
                self.send_header("Retry-After", str(retry_after))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            if os.environ.get("SOV_CANARY_LOG") == "1":
                super().log_message(format, *args)

    server = ThreadingHTTPServer((host, port), Handler)
    server.diagnostics = app.tracker
    return server


def main():
    host = os.environ.get("SOV_CANARY_HOST", "127.0.0.1")
    port = int(os.environ.get("SOV_CANARY_PORT", "8089"))
    with make_server(host, port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
