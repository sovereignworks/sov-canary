import hmac
import json
import math
import os
import secrets
import threading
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
        self.limiter = limiter
        self.tracker = DiagnosticsTracker()
        self._lock = threading.Lock()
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

    def reset_diagnostics(self) -> dict:
        with self._lock:
            previous_total = self.tracker.reset()
            if self.limiter is not None:
                self.limiter.reset()
            return {"reset": True, "previous_total": previous_total, "sha": self.sha}

    def get(self, path: str, client_ip: str) -> tuple[int, dict, int | None]:
        # Keep admission, accounting and any snapshot on the same side of a reset.
        with self._lock:
            return self._get_locked(path, client_ip)

    def _get_locked(self, path: str, client_ip: str) -> tuple[int, dict, int | None]:
        route = path if path in self.routes else "<unmatched>"
        if self.limiter is not None and route not in ("/health", "/ready"):
            allowed, retry_after = self.limiter.allow(client_ip)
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


def _make_limiter(
    rate_limit_rpm: int | None,
    burst: int | None,
    clock: Callable[[], float] | None,
) -> TokenBucketRateLimiter | None:
    if rate_limit_rpm is None:
        return None
    return TokenBucketRateLimiter(
        rate_limit_rpm,
        rate_limit_rpm if burst is None else burst,
        time.monotonic if clock is None else clock,
    )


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
    limiter = _make_limiter(rate_limit_rpm, burst, clock)
    app = _CanaryApp(sha, nonce, limiter)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._send_json(*app.get(self.path, self.client_address[0]))

        def do_POST(self):
            if self.path != "/admin/reset-diagnostics":
                self.send_error(501, "Unsupported method ('POST')")
                return
            tokens = self.headers.get_all("X-Canary-Reset-Token", [])
            if not reset_token or len(tokens) != 1 or not hmac.compare_digest(
                tokens[0].encode(), reset_token.encode()
            ):
                self._send_json(403, {"error": "forbidden"})
                return
            self._send_json(200, app.reset_diagnostics())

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

    return ThreadingHTTPServer((host, port), Handler)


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
