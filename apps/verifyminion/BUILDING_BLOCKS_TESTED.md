# OpenMinion 0.1.27 Building Blocks Tested (`VerifyMinion`)

Tested on **`openminion==0.1.27`** (Windows 11 `10.0.26300`, Python `3.14.1`) across both offline CI (`14/14` `pytest` tests passing) and live cloud-LLM multi-miner runs (`run_id=7d3d08cb56ce4afa8b27038b5d9bd89b`, child `subagent` `run_id=c48f80577bae42af986442f5d596b8bc`).

| # | OpenMinion 0.1.27 Surface | How `VerifyMinion` Uses It | Verdict & Behavior Observed |
|---|---|---|---|
| 1 | `APIRuntime.from_config_path(..., home_root=..., data_root=...)` | Boots an isolated, workspace-local SQLite runtime (`openminion.db` + SophiaGraph v1–v10 memory migrations + Alembic `0002_blockchain_confirmations`) | **Worked cleanly** (~430ms cold start on Windows 11 + Python 3.14; clean `runtime.close()` teardown). |
| 2 | `CortensorProvider` (`providers.cortensor`) | Routes `Agent` turns through Cortensor's OpenAI-compatible (`/v1/chat/completions`) and Router v2 (`/api/v2/completions`) endpoints | **Worked in `openai_chat` mode**; uncovered **2 original bugs** in `cortensor_completion` / empty-payload handling (filed upstream: `OpenMinion/openminion#1283`). |
| 3 | `Agent(..., session_id=..., forced_tools=...)` | Orchestrates deterministic 3-step verification (`fanout_cortensor_miners` -> `validate_tool_ast` -> `emit_x402_settlement_receipt`) | **Worked cleanly**; `BrainBridgeService` enforces `forced_tools` before turn closure. |
| 4 | `@tool(min_scope="READ_ONLY", idempotent=True)` | Decorates `fanout_cortensor_miners`, `validate_tool_ast`, and `inspect_byzantine_outliers` | **Worked cleanly**; bypasses confirmation prompts when `allow_read_only_without_prompt=True`. |
| 5 | `@tool(min_scope="WRITE_SAFE")` + `approval_callback` | Gates `emit_x402_settlement_receipt` so receipts can only be written inside workspace `out/` (`approval_id=call_tum2382i`) | **Worked cleanly**; `Agent._run_once` wraps the 4-arg internal policy callback into the 3-arg `(tool_name, args, approval_id)` public contract. |
| 6 | `subagent(parent, name=..., tools=..., timeout_seconds=30)` | Spawns `byzantine_forensics_worker` (`context_id=subagent-04aa5d162772`) whenever epistemic divergence `JSD >= 0.25` or a Byzantine outlier is isolated | **Worked with 1 friction note**: `subagent()` does not accept `forced_tools=` directly in its constructor kwargs (`forensics_worker.forced_tools = [...]` must be assigned post-init). |
| 7 | `Handoff(target=..., name="transfer_to_quorum_auditor")` | Compiles peer `quorum_auditor` agent into a run-scoped `transfer_to_quorum_auditor` delegate tool | **Worked for registration/exposure**; note that `Handoff` tools default to `WRITE_SAFE` and do not forward parent `approval_callback`. |
| 8 | `runtime.runtime_posture()` | Introspects `runtime_mode="brain"`, `brain_bridge_active=True`, and the 5-hop `_CANONICAL_TURN_PATH` | **Worked cleanly**; recorded in every run evidence bundle. |
| 9 | Entry `submit_output` & `task_update` Wire Protocol | Inspected live wire payloads emitted by `BrainRunner` across entry routing, freshness classification, tool execution, and closure judgement | **Rough edge documented**: a single tool-using turn triggers 4–10 LLM round-trips and injects an optional `task_update` object schema into user `@tool` definitions. |
| 10 | Console Channel Output Prefix (`"openminion: "`) | Observed `result.text` returning `"openminion: ..."` when `default_channel="console"` | **Rough edge**: requires JSON span extraction or stripping prefix before strict JSON parsing. |

## Original Reproducible Bugs Found in `openminion==0.1.27` (Filed Upstream: `OpenMinion/openminion#1283`)

1. **`OM-0127-CORTENSOR-01` (`cortensor/response_payloads.py:91-97`)**:
   - `_raise_empty_cortensor_response` checks `if "urn:" in response_str or "task_id" in response_str:` across `str(response_payload).lower()`.
   - Because standard synchronous Cortensor Router v2 (`/api/v2/completions`) responses include a top-level `"task_id"` integer/string even when **zero off-chain URN (`urn:`) exists**, every empty synchronous completion (e.g., `finish_reason="length"` with `text=""`) falsely raises `EMPTY_URN_CONTENT` with `details={"urn_present": True}` instead of `EMPTY_PAYLOAD` (`urn_present=False`).
2. **`OM-0127-CORTENSOR-02` (`cortensor/adapter.py:143-183`)**:
   - `CortensorProvider.complete()` wraps calls in `while attempt < empty_result_max_attempts:` (default `3`), but only implements exponential backoff + `continue` inside `if api_mode == "openai_chat":` (lines 147–159).
   - When `api_mode="cortensor_completion"` is explicitly configured, an empty response immediately hits bare `raise` at line 182 on **`attempt == 1`**, ignoring `empty_result_max_attempts=3`.
   - Reproduce both offline in <1s: `python -m verifyminion audit-sdk`.
