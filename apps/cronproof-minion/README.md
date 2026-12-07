# CronProof Minion

**Verifiable scheduled endpoint monitoring, tamper-evident execution receipts, and bidirectional handoff claim-grounding built on OpenMinion 0.1.25.**

Built for **Cortensor Hackathon #5** (OpenMinion 0.1 Showcase & Ecosystem Integration).

---

## Why CronProof Minion?

Autonomous infrastructure — Cortensor routers, x402 payment gates, MCP servers, and scheduled agent cron jobs — routinely suffers from two silent failure classes that conventional health checks miss:

1. **Silent `HTTP 200` / `exit 0` Failures:** A reverse proxy, CDN fallback, or stale cache returns `HTTP 200 OK` with `text/plain "OK"`, an empty `{}`, missing required keys, or a 72-hour-old `updated_at` timestamp. Naive status-code checks report green while downstream agents silently degrade.
2. **Multi-Agent Handoff Hallucination & Fact Dropping:** When a monitoring agent hands raw probe evidence off to a triage/summarization agent, LLMs frequently drop specific failed invariant names, fabricate receipt hashes, or summarize a broken `HTTP 200` response as *"endpoint is healthy and operating normally."*

**CronProof Minion** solves both layers natively on **OpenMinion 0.1.25** by pairing deterministic **ProofCron** pre-run commitments + HMAC-SHA256 hash-chained receipts with a **TraceVault** bidirectional forward-drop & reverse claim-grounding auditor.

---

## Architecture

```text
+---------------------------------------------------------------------------+
|               OpenMinion 0.1.25 CronScheduler + SQLite Store              |
|  - Schedules due monitoring turns via TaskManager.schedule_task()         |
|  - Typed CronError(retryable=True) handles transient 429/5xx backoff      |
|    (cleanly avoiding upstream OpenMinion issue #1027)                     |
+------------------------------------+--------------------------------------+
                                     |
                                     v
+---------------------------------------------------------------------------+
|               MonitorAgent (OpenMinion Agent + @tool + Handoff)           |
|                                                                           |
|  1. Pre-run Commitment SHA-256 (target URL + contract + run_id)           |
|  2. probe_endpoint_http()  -> OpenMinion tools.fetch (_h_head + _h_get)   |
|     * Guards against upstream OpenMinion issue #1025 (duplicate CL)       |
|  3. evaluate_proofcron_invariants() -> 7 deterministic checks:            |
|     http_status_match, non_empty_body, valid_json_object,                 |
|     required_json_keys, freshness_sla, latency_budget, head_probe_hygiene |
|  4. seal_signed_receipt()  -> Append-only SHA-256 hash-chained +          |
|     HMAC-SHA256 signed ReceiptLedger (JSONL)                              |
|  5. Handoff("transfer_to_triage") -> TriageAgent                          |
+------------------------------------+--------------------------------------+
                                     |
                                     v
+---------------------------------------------------------------------------+
|          TriageAgent (OpenMinion output_type=IncidentVerdict)             |
|  Providers: CortensorProvider | OpenAI-compatible | GitHub Models |       |
|             Pollinations ($0 live) | Deterministic Local Mock             |
+------------------------------------+--------------------------------------+
                                     |
                                     v
+---------------------------------------------------------------------------+
|         TraceVault Bidirectional Handoff & Claim-Grounding Auditor        |
|  - Forward check : 0 dropped HTTP statuses, failed invariants, or hashes  |
|  - Reverse check : 0 ungrounded "healthy" claims, fake HTTP codes, or     |
|                    fabricated receipt digests                             |
+---------------------------------------------------------------------------+
```

---

## Quickstart

### 1. Install (Python 3.12+ with OpenMinion 0.1.25)

```bash
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
```

`openminion==0.1.25` installs directly from PyPI (no local OpenMinion checkout required).

### 2. Run the 4-Scenario End-to-End Watchdog Demo (Offline Deterministic)

Exercises OpenMinion's real `CronScheduler`, `tools.fetch`, `Agent`, `@tool`, `Handoff`, `output_type=IncidentVerdict`, ProofCron signed ledger, and TraceVault hallucination detection:

```bash
cronproof-minion demo --provider mock --ledger-path /tmp/cronproof_demo_ledger.jsonl
```

### 3. Run Against a Live `$0` Real LLM Provider (Pollinations)

```bash
cronproof-minion run \
  --provider pollinations \
  --scenario silent-failure \
  --ledger-path /tmp/cronproof_live_ledger.jsonl
```

### 4. Run Against a Cortensor Router or OpenAI-Compatible Endpoint

```bash
# Cortensor Router (CortensorProvider)
export CORTENSOR_API_URL="http://127.0.0.1:5010"
export CORTENSOR_API_KEY="your-router-key"
cronproof-minion run --provider cortensor --url https://your-router/health

# OpenAI-compatible / Cortensor Portal / GitHub Models
export OPENAI_API_KEY="your-key"
cronproof-minion run --provider openai --url https://your-endpoint/health
```

### 5. Verify Signed Ledger Integrity & Run Tests

```bash
cronproof-minion verify-ledger --ledger-path /tmp/cronproof_live_ledger.jsonl
cronproof-minion check-bugs
pytest -v
```

---

## Live Verified Output

### Real Live LLM Run (`provider=pollinations`, `model=openai`, `$0`)

```text
=== CronProof Run (silent-failure) ===
Run ID          : cprun_8562aff2b9  (provider=pollinations, model=openai, elapsed=11252ms)
CronScheduler   : state=finished, attempts=1, handoff=False
HTTP Probe      : GET=200 (text/plain, 4B) | HEAD=200
ProofCron       : all_passed=False | silent_failure=True | failed=['valid_json_object', 'required_json_keys', 'freshness_sla']
Signed Receipt  : rcpt_90719f99f886 | commit=803e02e2c8c1 | hash=d27c8b71a3e980f1... | hmac=7f305280850d2244...
IncidentVerdict : status=silent_failure | severity=high | receipt_ref=d27c8b71a3e9
Root Cause      : HTTP 200 returned a plain-text "OK" body rather than a valid JSON object with required keys; the freshness_sla invariant also failed, and silent_failure_detected is true.
Handoff Summary : HTTP 200; failed invariants: valid_json_object, required_json_keys, freshness_sla. Receipt prefix: d27c8b71a3e9.
TraceVault Audit: passed=True (facts=6/6, forward_drops=0, reverse_ungrounded=0)
```

> **Note on GitHub Models:** During December 2026 verification in our test environment, `https://models.github.ai/inference/chat/completions` returned literal `HTTP 200 text/plain "OK\r\n"` instead of JSON completions — the exact real-world silent-`200` failure pattern `CronProof Minion` detects. We retain full `github-models` provider support alongside `cortensor`, `cortensor-portal`, `openai`, and live-verified `$0` `pollinations`.

---

## Upstream OpenMinion 0.1.25 Bug Reports Filed

While building and stress-testing `CronProof Minion` against `OpenMinion 0.1.25`, we discovered, minimally reproduced, and reported 3 upstream non-security bugs:

1. **`openminion/openminion#1025`** — [`fetch.head` raises `ValueError` on valid HTTP 200 responses with non-integer or duplicate `Content-Length` headers](https://github.com/openminion/openminion/issues/1025)
2. **`openminion/openminion#1026`** — [`CortensorProvider._build_completion_prompt` mislabels trailing `tool`/`assistant`/`system` messages as `user:`](https://github.com/openminion/openminion/issues/1026)
3. **`openminion/openminion#1027`** — [`CronScheduler._normalize_result` overwrites structured error dicts and breaks `retryable=True` retries](https://github.com/openminion/openminion/issues/1027)

---

## Demo Video & Documentation

- **Standalone Repository:** https://github.com/mariahlamb34-lab/cronproof-minion
- **Demo Video (`1m 48s`, `1280x720`, H.264/yuv420p, `1.11 MB`):** [`demo/cronproof_minion_demo.mp4`](demo/cronproof_minion_demo.mp4) ([Direct Release Download](https://github.com/mariahlamb34-lab/cronproof-minion/releases/download/v0.1.0/cronproof_minion_demo.mp4))
- **OpenMinion Primitives Matrix:** [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- **Engineering Notes & Lessons Learned:** [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
- **Current Status:** [`STATUS.md`](STATUS.md)
- **Release Notes:** [`RELEASE.md`](RELEASE.md)
- **License:** MIT ([`LICENSE`](LICENSE))

## License & Disclosure

Released under the [MIT License](LICENSE). Built with AI-assisted development; all test results, live provider runs, signed receipts, and upstream issue reproductions were executed and verified directly against `openminion==0.1.25`.
