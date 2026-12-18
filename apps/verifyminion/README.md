# VerifyMinion (`cortensor-verifiable-router`)

**Multi-Miner `PoI` + `PoUW` Semantic Quorum Router, Epistemic Divergence Scorer, Deterministic Tool-Call AST Validator & `x402` Receipt Emitter built on `openminion==0.1.27` for Cortensor Hackathon #5.**

- **Live Interactive Workbench & 3-LLM Edge Router**: `cortensor-verifiable-router.hoaicoder0503.workers.dev`
- **Demo Video (`1:12`, 1080p MP4, real model-backed run)**: [`docs/demo/verifyminion-demo.mp4`](docs/demo/verifyminion-demo.mp4)
- **Upstream `openminion==0.1.27` Bug Report Filed**: `OpenMinion/openminion#1283` (Fork: `devtino2605/openminion`)
- **Engineering Notes**: [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md) · [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md) · [`SDK_WORKFLOW.md`](SDK_WORKFLOW.md) · [`examples/live-model-run-2026-12-18.json`](examples/live-model-run-2026-12-18.json)

## Why `VerifyMinion`?

When autonomous agents delegate inference or tool-call generation to decentralized miner nodes, trusting a single unverified response exposes the agent to **Byzantine hallucinations, poisoned tool arguments, and silent non-determinism**.

`VerifyMinion` turns **`OpenMinion 0.1.27`** (`APIRuntime` + `CortensorProvider` + `Agent` + `@tool` + `subagent` + `Handoff` + `approval_callback`) into a repeatable **verifiable multi-miner routing pipeline**:
1. **Multi-Miner `PoI` / `PoUW` Semantic Quorum Fanout**: Queries `N=3` heterogeneous open-weight foundation models (`Llama-3.1-8B-Instruct`, `Llama-3.3-70B-Instruct-FP8`, `Llama-3.2-3B-Instruct` on our zero-key Cloudflare Workers AI Cortensor gateway, or any local/Mainnet Cortensor Router v2 `/api/v2/completions` session pool `[101, 102, 103]`).
2. **Epistemic Divergence Scorer (`JSD`)**: Computes normalized Jensen-Shannon epistemic divergence (`JSD in [0, 1]`) and pairwise Jaccard semantic consensus, automatically isolating poisoned/Byzantine outlier miners and spawning an isolated OpenMinion `subagent()` (`byzantine_forensics_worker`) when `JSD >= 0.25`.
3. **Deterministic Tool-Call AST Validator (`ast.parse`)**: Walks proposed tool calls through Python's `ast.parse(..., mode="eval")` and strict schema allowlists—blocking dunder attribute traversal (`__class__`, `__subclasses__`), `eval`/`exec`/`__import__`, and undeclared kwargs while computing an order-invariant canonical `ast_sha256`.
4. **Approval-Gated `x402` Proof-of-Inference Receipt Emitter**: Uses `@tool(min_scope="WRITE_SAFE")` + `approval_callback` to persist a signed RFC-8785 JSON receipt (`X-Cortensor-PoI-Receipt`) binding `task_sha256`, domain-separated SHA-256 `miner_merkle_root`, `ast_sha256`, and OpenMinion `run_id` / `session_id`—verifiable both offline via CLI and online on the live Cloudflare Workbench.

## Quick Start (1-Command Reproducible Setup)

Requires **Python 3.11+** (`3.11`–`3.14` tested). Zero paid API keys required!

```bash
# Clone repository (devtino2605/cortensor-verifiable-router)
cd cortensor-verifiable-router
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

# 1. Run full 14-test automated pytest suite (offline, zero API keys, ~22s)
pytest -v

# 2. Run real live 3-LLM model-backed OpenMinion 0.1.27 workflow against our Cloudflare Cortensor Edge Pool
python -m verifyminion demo --live --save-evidence examples/live-run.json

# 3. Run 100% offline deterministic OpenMinion 0.1.27 workflow (local embedded Cortensor HTTP router)
python -m verifyminion demo --workspace ./local_ws

# 4. Cryptographically replay-verify the emitted x402 PoI Merkle receipt
python -m verifyminion verify-receipt ./local_ws/out/poi_receipt_latest.json

# 5. Reproduce our 2 original OpenMinion 0.1.27 CortensorProvider SDK bug findings
python -m verifyminion audit-sdk
```

## Verified Live Model-Backed Run Summary (`2026-12-18`)

Full JSON artifact: [`examples/live-model-run-2026-12-18.json`](examples/live-model-run-2026-12-18.json)

- **OpenMinion SDK**: `openminion==0.1.27` (`runtime_mode="brain"`, `brain_bridge_active=True`)
- **Primary Run ID**: `7d3d08cb56ce4afa8b27038b5d9bd89b` (`llm_calls=10`, `tool_calls=3`, `tool_errors=0`, `14,047 ms`)
- **Bounded Forensics `subagent()` Run ID**: `c48f80577bae42af986442f5d596b8bc` (`context_id="subagent-04aa5d162772"`)
- **Policy Approval Callback**: `emit_x402_settlement_receipt` approved (`approval_id="call_tum2382i"`)
- **Quorum & Byzantine Isolation**: `2/3` live models reached consensus (`winner="cortensor-miner-02"` / `llama-3.3-70b-instruct-fp8-fast`); poisoned `cortensor-miner-03` isolated (`outliers_isolated=["cortensor-miner-03"]`, `JSD=0.6914`)
- **Miner Merkle Root**: `a00bb793b935a6555f1890c4bb674af170fdc8e6f9598383633939eef66e9afd`
- **Deterministic Tool AST SHA-256**: `8da0016a365c03dc18ab92e7bba6e048099beb152a1c677224e4d6f8e63a4c85`
- **RFC-8785 `x402` Receipt SHA-256**: `4977a8f7f2f6366d06481fd88244903bb0134e8de1968c206182e5c8f931fd83` (`verified=True`)

## Building Blocks Tested (`openminion==0.1.27`)

| # | OpenMinion 0.1.27 Building Block | Status & Engineering Notes |
|---|---|---|
| 1 | `APIRuntime.from_config_path` | Isolated SQLite + SophiaGraph v10 + Alembic migrations (~430ms startup on Win11 + Py3.14). |
| 2 | `CortensorProvider` | Tested `/v1/chat/completions` & `/api/v2/completions`; found 2 original empty-response bugs (`OpenMinion/openminion#1283`). |
| 3 | `Agent` + durable `session_id` | Enforced deterministic 3-step `forced_tools` sequence before turn closure. |
| 4 | `@tool(min_scope="READ_ONLY", idempotent=True)` | Zero-prompt execution for miner fanout, AST validation, and outlier inspection. |
| 5 | `@tool(min_scope="WRITE_SAFE")` + `approval_callback` | Enforced workspace-only receipt writes (`approval_id=call_tum2382i`). |
| 6 | `subagent(parent, ...)` | Bounded isolated forensic worker (`parent_transcript_inherited=False`); note `forced_tools` must be set post-init. |
| 7 | `Handoff(target=...)` | Peer agent delegation compiled to `transfer_to_quorum_auditor`. |
| 8 | `runtime.runtime_posture()` | Introspected 5-hop canonical turn path (`ingress -> orchestrator -> Gateway -> BrainBridge -> BrainRunner`). |
| 9 | Structured `submit_output` & `task_update` | Documented 4–10 hop turn lifecycle & optional `task_update` schema injection on user tools. |
| 10 | Reproducible SDK Regression Suite | `python -m verifyminion audit-sdk` reproduces `OM-0127-CORTENSOR-01` & `OM-0127-CORTENSOR-02` offline. |

## What We Learned (Actionable Product Feedback)

1. **Low-Hop `fast_tool_loop` Mode for Decentralized Routers**: Running 3 forced tools took 10 LLM round-trips due to auxiliary entry/freshness/closure classifiers; an opt-in low-hop mode for `providers.cortensor` would cut decentralized PoI session latency by ~75%.
2. **Native Parallel `session_ids` Quorum Fanout in `CortensorProvider`**: Today `session_ids` is only used for sequential failover while `session_parallel_requests` is unused; native parallel `k`-session fanout + Merkle telemetry would make PoI/PoUW consensus a 1-line config toggle.
3. **`forced_tools` Signature Parity on `subagent()` & Completion-Mode Empty Retries**: Expose `forced_tools` directly in `subagent(...)` kwargs and unify `empty_result_max_attempts` backoff across `cortensor_completion` and `openai_chat` modes (`OpenMinion/openminion#1283`).

## License

MIT License — see [`LICENSE`](LICENSE).
