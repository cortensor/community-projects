# Cortensor Telemetry Integration & Gateway Findings (`v0.3.1`)

## Positioning & Security Boundary

**MinionForge** is an OpenMinion `0.1` plugin forge (author -> static AST pre-check -> pre-write approval -> deterministic test harness -> `subagent()` verifier -> clean `APIRuntime` export).

To prove forged plugins process real Cortensor production data **without** weakening [`safety.py`](../src/minion_forge/safety.py), network I/O stays strictly in MinionForge's host layer ([`src/minion_forge/cortensor_probe.py`](../src/minion_forge/cortensor_probe.py)) while the forged `cortensor_node_health` plugin (`forge-0e09bf989e`) remains pure, offline Python loaded via `APIRuntime`.

> **Boundary Statement:** Public read-only Cortensor production telemetry; no Portal inference key used.

---

## Two-Chain Telemetry Architecture (No `p95-of-p95`)

Client-side HTTP RTT samples and server-side 24-hour inference aggregates belong to completely different distributions. Mixing or re-aggregating bucketed `p95_latency_ms` values inside `check_health()` would produce a misleading **p95 of p95**. `minion-forge cortensor-probe` keeps them strictly separate:

1. **Chain A — Forged Plugin Pure Computation (Client-Side Gateway RTT):**
   - Measures `N` sequential `GET https://api.cortensor.app/health` requests (default `samples=4`).
   - Exports the verified `cortensor_node_health` bundle into a clean temporary directory via `export_plugin_bundle()`, loads it into a fresh `APIRuntime`, and passes **only** the `4-sample client-side gateway HTTP RTT` list into `plugin.cortensor_node_health.check_health(latencies=rtt_ms, threshold_ms=3000.0)`.
2. **Chain B — Host-Layer Production Telemetry Verdict (No Plugin Mutation):**
   - Fetches `GET https://api.cortensor.app/public/stats/summary` once and extracts strictly allowlisted public fields from `/health` (`models[]` session counts plus Cortensor's public anonymized display labels `router_pool` / `routes` such as `"Managed router pool"` and `"Pool route 2"`; internal targets such as `router_capacity` / `redis_target` are excluded) and `/public/stats/summary` (`status`, `summary`, and non-null `charts.latency.series` buckets).
   - Evaluates `host_verdict.telemetry_status` and `host_verdict.capacity_warnings` directly at the host layer without feeding aggregate buckets into `check_health()`.

---

## Captured Production Telemetry (`runs/cortensor_live_probe.json`)

Captured live on **`2026-12-06T15:19:01Z`** against `https://api.cortensor.app` (`4/4` HTTP 200):

- **Chain A (`4-sample client-side gateway HTTP RTT` -> `plugin.cortensor_node_health.check_health`)**:
  - Measured client-side `/health` RTTs: `[3636.2, 1237.84, 3649.09, 1996.41]` ms
  - Forged `APIRuntime` plugin output (`threshold_ms=3000.0`): `{"status": "degraded", "p95_ms": 3649.09, "sample_count": 4}`
  - Host gateway verdict: `gateway_status = "degraded"`
- **Chain B (Cortensor Public Production Gateway & 24h Telemetry Findings)**:
  - **Router Capacity Asymmetry (`/health`)**: `11` total sessions across `gemma4` (`4`, `active_capacity`), `oss-20b` (`5`, `active_capacity`), and `qwen` (`2`, `active_capacity`), while **`oss-120b` reported `session_count: 0` (`no_pinned_capacity`)** (`capacity_warnings: ["oss-120b"]`).
  - **24h Aggregate Incident & Latency Tail (`/public/stats/summary`, `generated_at=2026-12-06T14:58:07.688666+00:00`)**: `status.state = "incident"` (`"Partial service disruption"`), `requests_total = 8`, `requests_completed = 4`, `requests_failed = 4`, `success_rate = 0.5`, `p50_latency_ms = 20714.0`, `p95_latency_ms = 443680.0`, `avg_tokens_per_request = 92.0`. Out of `97` 15-minute buckets, `93` were `null` and `4` were non-null (`14501.0` ms to `443680.0` ms).
- **Companion Offline Domain Capability**: Forged PoI plugin [`runs/sample_trace_poi.json`](../runs/sample_trace_poi.json) (`forge-3e51980d11`, `plugin.cortensor_poi_consensus.score_poi_consensus`) stays pure offline (`{"node_outputs": ["ok", "ok", "ok", "warn"]} -> {"consensus_reached": true, "majority_answer": "ok", "agreement_ratio": 0.75, "node_count": 4, "dissent_count": 1}`).

---

## Reproducible Commands & Honest Timing

- **Offline Snapshot Replay (~5–6 seconds on fresh `APIRuntime` boot + SQLite bootstrap, zero network required):**
  ```powershell
  .\.venv\Scripts\python.exe -m minion_forge cortensor-probe --from-snapshot runs/cortensor_live_probe.json
  ```
- **Live Read-Only Telemetry Capture (~10–15 seconds depending on gateway RTT):**
  ```powershell
  .\.venv\Scripts\python.exe -m minion_forge cortensor-probe --run-id forge-0e09bf989e --samples 4 --save
  ```
- **CLI Logging Privacy Note:** By default, `minion-forge cortensor-probe` suppresses OpenMinion `INFO` runtime logs on stderr so local host paths never print during terminal usage or demos. Passing `--verbose` re-enables OpenMinion `INFO` diagnostics for local debugging (avoid `--verbose` during screen recordings).

---

## Non-Claims

- **Public read-only Cortensor production telemetry; no Portal inference key used.**
- This integration does **not** invoke authenticated `/v1/chat/completions`, self-host `cortensord`, or submit on-chain Proof-of-Inference transactions.
- Router SLA/budget domain boundary contracts remain verified offline via automated unit tests, and automated CI tests mock `urllib` (`urlopen` / custom `fetcher`) without calling external Cortensor hosts.
