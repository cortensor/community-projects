# What We Learned Building on OpenMinion 0.1.27 & Cortensor

## 1. What Worked Exceptionally Well
- **Workspace-Isolated Local-First Runtime (`APIRuntime.from_config_path`)**: Passing explicit `home_root` and `data_root` paths cleanly isolates SQLite sessions, Alembic migrations, and SophiaGraph v10 memory tables per workspace—even on Python `3.14.1` on Windows 11 with zero native build friction.
- **Scoped Run-Time Tool Registration & Policy Boundaries**: Separating `@tool(min_scope="READ_ONLY", idempotent=True)` (zero-prompt parallelizable checks) from `@tool(min_scope="WRITE_SAFE")` + `approval_callback` made it straightforward to enforce workspace-only writes for `x402` settlement receipts (`emit_x402_settlement_receipt`) while blocking path-traversal attempts.
- **Bounded `subagent()` Isolation Guarantees**: `SubagentRunContext` enforces `parent_transcript_inherited=False`, `hidden_reasoning_inherited=False`, and explicit `tool_allowlist` (`["inspect_byzantine_outliers"]`), which is ideal for dispatching forensic sub-workers without leaking full parent prompts or write permissions.

## 2. Rough Edges & Actionable Product Recommendations for Cortensor / OpenMinion

### A. Multi-Round-Trip Turn Overhead on High-Latency Decentralized Routers
- **Observation**: In our live model-backed run (`run_id=7d3d08cb56ce4afa8b27038b5d9bd89b`), executing 3 deterministic tools (`tool_calls=3`) required **10 HTTP LLM round-trips** (`llm_calls=10`, `14.05s`) due to entry classification, semantic freshness classification (`classify_request_freshness`), `task_update` tracking, and post-tool closure judgement (`submit_output`).
- **Recommendation**: Add a `fast_tool_loop: true` (or `skip_auxiliary_classifiers: true`) profile flag for `providers.cortensor` when `forced_tools` are explicitly declared by the developer. On decentralized Cortensor miner sessions where each inference hop undergoes PoI precommit/commit timeouts, cutting 10 hops down to 2 (`tool_call` -> `final_answer`) reduces end-to-end latency by ~75%.

### B. First-Class Multi-Session Quorum Fanout in `CortensorProvider`
- **Observation**: Today `CortensorProvider._resolve_session_candidates` (`cortensor/adapter.py:676`) treats `session_ids: [101, 102, 103]` strictly as a **sequential failover list** (`for session_id in candidates:` -> returns on the first HTTP 200) and leaves `session_parallel_requests` unused.
- **Recommendation**: Expose an opt-in `quorum_fanout_k: 3` mode in `CortensorProvider` that dispatches concurrent requests across `session_ids[:k]`, computes epistemic divergence (`JSD`) + canonical tool-call AST hashes (as implemented in `VerifyMinion`), and attaches the resulting Merkle root to `LLMResponse.telemetry["poi_merkle_root"]`.

### C. Expose `forced_tools` Directly on `subagent()` & Unify `cortensor_completion` Empty-Retry Parity
- **Observation**: `Agent(...)` accepts `forced_tools=[...]`, whereas `subagent(parent, ...)` omits `forced_tools` from its signature (requiring post-construction attribute mutation `child.forced_tools = [...]`). Additionally, `CortensorProvider.complete()` skips `empty_result_max_attempts` backoff retries in `cortensor_completion` mode and misclassifies synchronous `"task_id"` responses as `EMPTY_URN_CONTENT` (`OpenMinion/openminion#1283`).
- **Recommendation**: Add `forced_tools: list[str] | None = None` to `subagent()`, check for actual `"urn:"` markers in `_raise_empty_cortensor_response`, and share the `empty_result_backoff_ms` retry loop across both `openai_chat` and `cortensor_completion` modes.
