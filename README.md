# sov-canary

A Python 3.12 standard-library HTTP service for SovWorks Story `3f8a42a3`.
`GET /health` reports liveness. `GET /version` reports the service name, commit SHA,
and a nonce generated at startup unless `SOV_CANARY_NONCE` is set.
`GET /ping` returns HTTP 200 with `{"pong": true, "service": "sov-canary", "sha": "<sha>"}`
using the same commit SHA as `GET /version`.
`GET /ready` reports readiness with HTTP 200 and JSON
`{"service": "sov-canary", "ready": true, "sha": "<sha>"}`, using the same commit
SHA as `GET /version`.
`GET /status` returns HTTP 200 with `{"service": "sov-canary", "ok": true, "sha": "<sha>"}`
using the same commit SHA as `GET /version`.
`GET /info` returns HTTP 200 with the service name, endpoint list, and commit SHA
as JSON:

```json
{"service": "sov-canary", "endpoints": ["/health", "/version", "/status", "/info"], "sha": "<sha>"}
```

`GET /metrics` returns HTTP 200 with JSON
`{"service": "sov-canary", "requests_total": 1, "sha": "<sha>"}` on a fresh server.
Each server instance starts its counter at zero and increments it under a lock
for every handled GET, including `/metrics` itself and requests that return 404.
The counter resets on restart, and the SHA matches `GET /version`.

`GET /echo-headers` returns HTTP 200 with the deployment SHA and only the
supplied `Accept`, `User-Agent`, and valid `X-Request-Id` headers, using lowercase keys.

```json
{"service": "sov-canary", "sha": "<sha>", "request_id_valid": true, "headers": {"x-request-id": "Trace_9-a", "accept": "application/json", "user-agent": "canary/1"}}
```

Exactly one `X-Request-Id` must match `^[A-Za-z0-9_-]{1,64}$`. Missing, repeated,
or invalid IDs set `request_id_valid` to `false` and leave `x-request-id` out of
`headers`. The endpoint never echoes `Authorization`, `Cookie`, `X-Api-Key`,
or `Proxy-Authorization`.

## Run locally

```sh
python3 -m sov_canary.server
# In another terminal
./scripts/smoke.sh dev
python3 -W error -m unittest discover -s tests -v
```

The service defaults to `127.0.0.1:8089`. Set `SOV_CANARY_HOST` or `SOV_CANARY_PORT`
to change the bind address. The SHA comes from `SOV_CANARY_SHA`, a root `VERSION`
file, or `dev`, in that order. Set `SOV_CANARY_LOG=1` to enable request logging.

## Verify delivery

After authoring and review, CI runs the tests on the pull request and again on
merge to `main`. `.sovworks/deploy.toml` names the deploy binary and configures
`/version` as the live smoke endpoint with `sha` as the version field. Run
`./scripts/smoke.sh <merged_sha>` against the deployment. A successful check prints
the live JSON with the matching SHA and a non-empty nonce for the Agile delivery record.
