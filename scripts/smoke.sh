#!/bin/sh
set -eu

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo 'Usage: smoke.sh <expected_sha> [smoke_url]' >&2
    exit 1
fi

python3 -c '
import json
import sys
from urllib.request import urlopen

expected_sha, url = sys.argv[1:]
try:
    with urlopen(url, timeout=5) as response:
        if response.status != 200:
            raise ValueError(f"expected HTTP 200, got {response.status}")
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object")
    if payload.get("service") != "sov-canary":
        raise ValueError(f"unexpected service: {payload.get('"'"'service'"'"')!r}")
    nonce = payload.get("nonce")
    if not isinstance(nonce, str) or not nonce:
        raise ValueError("expected a non-empty string nonce")
    actual_sha = payload.get("sha")
    if actual_sha != expected_sha:
        raise ValueError(f"SHA mismatch: expected {expected_sha!r}, got {actual_sha!r}")
except (OSError, ValueError) as error:
    print(f"smoke: {error}", file=sys.stderr)
    sys.exit(1)

print(json.dumps(payload))
' "$1" "${2-http://127.0.0.1:8089/version}"
