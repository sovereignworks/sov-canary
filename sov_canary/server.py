import json
import math
import os
import secrets
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__:
    from .budget import DiagnosticsTracker, RateLimiter
else:  # Direct execution of server.py
    from budget import DiagnosticsTracker, RateLimiter


def version_payload(sha: str, nonce: str) -> dict:
    return {"service": "sov-canary", "sha": sha, "nonce": nonce}


def resolve_sha(version_file: Path | None = None) -> str:
    sha = os.environ.get("SOV_CANARY_SHA")
    if sha:
        return sha
    path = version_file if version_file is not None else Path(__file__).resolve().parent.parent / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.exists() else "dev"


def make_server(host: str = "127.0.0.1", port: int = 8089, *,
                sha: str | None = None, nonce: str | None = None,
                rate_limit_rpm: int | None = None, burst: int | None = None,
                clock: Callable[[], float] | None = None) -> ThreadingHTTPServer:
    sha = resolve_sha() if sha is None else sha
    nonce = os.environ.get("SOV_CANARY_NONCE") or secrets.token_hex(8) if nonce is None else nonce
    tracker = DiagnosticsTracker()
    limiter = None
    if rate_limit_rpm is not None:
        limiter = RateLimiter(
            rate_limit_rpm,
            rate_limit_rpm if burst is None else burst,
            time.monotonic if clock is None else clock,
        )
    routes = {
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
    }

    dynamic_routes = ("/metrics", "/diagnostics")
    known_routes = routes.keys() | set(dynamic_routes)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            allowed, retry_after = True, 0.0
            if limiter is not None and self.path not in ("/health", "/ready"):
                allowed, retry_after = limiter.allow(self.client_address[0])

            if not allowed:
                status = 429
                payload = {"error": "rate_limited", "retry_after_s": round(retry_after, 3)}
            elif self.path in dynamic_routes:
                status = 200
            else:
                status, payload = routes.get(self.path, (404, {"error": "not_found"}))

            # Keep diagnostics bounded even for rejected, unmatched targets.
            route = self.path if self.path in known_routes else "/missing"
            count = tracker.record(route, status)
            if status == 200 and self.path == "/metrics":
                payload = {"service": "sov-canary", "requests_total": count, "sha": sha}
            elif status == 200 and self.path == "/diagnostics":
                payload = tracker.snapshot("sov-canary", sha)

            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if status == 429:
                self.send_header("Retry-After", str(max(1, math.ceil(retry_after))))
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
