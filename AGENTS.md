# AGENTS.md — `sov-canary`

`sov-canary` is a tiny Python stdlib HTTP service used as SovWorks' external deployment & SHA smoke canary on `sov-apps:8089`.

## Layout
- `sov_canary/server.py` — `ThreadingHTTPServer` serving `/health`, `/version` (`{"service": "sov-canary", "sha": ..., "nonce": ...}`), and product endpoints.
- `tests/test_canary.py` — real local HTTP + `smoke.sh` tests (zero mocks).
- `scripts/smoke.sh` — verifies live HTTP 200 + `service == "sov-canary"` + exact deployed `sha`.

## Invariants
- Python 3.12 stdlib only (zero external runtime dependencies).
- Keep `/health` and `/version` response shapes strictly intact.
- Run `python3 -W error -m unittest discover -s tests -v` before finishing.
- Never edit protected paths (`.github/`, `.sovworks/`, `sov-program.toml`).
