import json
import os
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def resolve_request_id(value: str | None) -> str:
    if value and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        return value
    return secrets.token_hex(8)


def version_payload(sha: str, nonce: str) -> dict:
    return {"service": "sov-canary", "sha": sha, "nonce": nonce}


def resolve_sha(version_file: Path | None = None) -> str:
    sha = os.environ.get("SOV_CANARY_SHA")
    if sha:
        return sha
    path = (
        version_file
        if version_file is not None
        else Path(__file__).resolve().parent.parent / "VERSION"
    )
    return path.read_text(encoding="utf-8").strip() if path.exists() else "dev"


def make_server(
    host: str = "127.0.0.1",
    port: int = 8089,
    *,
    sha: str | None = None,
    nonce: str | None = None,
) -> ThreadingHTTPServer:
    sha = resolve_sha() if sha is None else sha
    nonce = (
        os.environ.get("SOV_CANARY_NONCE") or secrets.token_hex(8)
        if nonce is None
        else nonce
    )
    requests_total = 0
    requests_lock = threading.Lock()
    routes = {
        "/version": (200, version_payload(sha, nonce)),
        "/health": (200, {"ok": True}),
        "/ping": (200, {"pong": True, "service": "sov-canary", "sha": sha}),
        "/ready": (200, {"service": "sov-canary", "ready": True, "sha": sha}),
        "/status": (200, {"service": "sov-canary", "ok": True, "sha": sha}),
        "/info": (
            200,
            {
                "service": "sov-canary",
                "endpoints": ["/health", "/version", "/status", "/info"],
                "sha": sha,
            },
        ),
    }

    endpoints = sorted([*routes, "/metrics", "/probe"])

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal requests_total
            with requests_lock:
                requests_total += 1
                count = requests_total

            request_id = resolve_request_id(self.headers.get("X-Request-Id"))
            if self.path == "/probe":
                status = 200
                payload = {
                    "service": "sov-canary",
                    "ok": True,
                    "sha": sha,
                    "request_id": request_id,
                    "endpoints": endpoints,
                }
            elif self.path == "/metrics":
                status = 200
                payload = {"service": "sov-canary", "requests_total": count, "sha": sha}
            else:
                status, payload = routes.get(self.path, (404, {"error": "not_found"}))
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("X-Request-Id", request_id)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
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
