# DoraHacks BUIDL Submission — Cortensor Hackathon #5

- **Hackathon**: Cortensor Hackathon #5 (`https://dorahacks.io/hackathon/2418/detail`)
- **Project Name**: **Cortensor OpenMinion Verifier**
- **Tagline**: Decentralized multi-node Proof-of-Inference (PoI) verification agent & line-verified OpenMinion `0.1.25` SDK audit suite.
- **GitHub Repository**: `https://github.com/joyy28879-netizen/cortensor-openminion-agent`
- **Demo Video (Direct MP4)**: `https://raw.githubusercontent.com/joyy28879-netizen/cortensor-openminion-agent/main/demo.mp4`
- **Participant**: `joy yang` (`joyy28879` on DoraHacks · `joyy28879-netizen` on GitHub · `@hfh2cm` on X)

---

## Project Description (Copy-Ready for DoraHacks)

**Cortensor OpenMinion Verifier** is a repeatable, zero-dependency Python 3 agent and engineering evaluation suite that turns OpenMinion `0.1.25` into a **Decentralized Multi-Node Proof-of-Inference (PoI) Verifier** for the Cortensor network.

### What It Does
1. **Multi-Node Parallel Cortensor Inference**: Dispatches structured verification prompts concurrently across `N` Cortensor worker sessions (`CORTENSOR_SESSION_IDS` / `CORTENSOR_SESSION_PARALLEL_REQUESTS`), supporting both **Cortensor Portal** (`/v1/chat/completions`, `oss-20b`) and **Cortensor Router direct** (`/api/v2/completions`, `gpt-oss-20b`), plus deterministic offline replay when no API key is present.
2. **Semantic Consensus & Byzantine Outlier Isolation**: Computes an `N×N` pairwise semantic similarity matrix (term-frequency cosine + verdict agreement + citation Jaccard), grades every miner on a 100-point structured rubric (schema, citations, reasoning, peer consensus), measures latency variance (`median`, `p95`, `stdev`), and quarantines hallucinating or slow outlier miners (`cor-miner-rogue9`).
3. **Meaningful OpenMinion `0.1.25` SDK Orchestration**: Uses `Agent`, `APIRuntime`, `RuntimeTurnHandle`, `openminion.turn-stream.v1` streaming events, 4 declarative `@tool(min_scope="READ_ONLY", idempotent=True)` tools, bounded `subagent()` workers with `SubagentRunContext`, and policy-gated `Handoff("transfer_to_rubric_auditor")` with `approval_callback`.
4. **Companion Web Inspector (`http://127.0.0.1:3199/`)**: Zero-dependency Python HTTP server rendering the live/replayed OpenMinion workflow SVG topology, `N×N` semantic consensus heatmap, per-node rubric & outlier table, and interactive OpenMinion `0.1.25` Building Blocks scorecard.

### Building-Block Findings & Bonus Bug Reports (Grounded in Upstream `openminion 0.1.25`)
By inspecting the real `openminion/openminion` (`0.1.25`) source tree (`src/openminion/modules/llm/providers/cortensor/`, `src/openminion/api/`), we documented **10 tested building blocks** (`BUILDING_BLOCKS_TESTED.md`) and **7 reproducible bugs & DX recommendations** (`WHAT_WE_LEARNED.md`), including:
- **Bug #1 (`cortensor/adapter.py#L823`)**: `_resolve_api_mode()` checks `path.endswith("/completions")`, which misclassifies OpenAI-compatible Portal URLs (`/v1/chat/completions`) as `cortensor_completion` and fails with `INVALID_ARGUMENT: missing session id`.
- **Bug #2 (`cortensor/adapter.py#L315` vs `config.py#L30`)**: `CORTENSOR_SESSION_PARALLEL_REQUESTS` is parsed into config but unused in `_complete_via_completion_mode()`, forcing strictly sequential session polling.
- **Bug #3 (`cortensor/adapter.py#L913-L915`)**: `CortensorProvider.healthcheck()` is a hardcoded no-op stub (`del config; return {"ok": True}`).
- **Rough Edges #4–#7**: Unconditional `4096` `max_tokens` floor (`adapter.py#L665`), false-positive `EMPTY_URN_CONTENT` retries on any `"task_id"` key (`response_payloads.py#L92`), `Handoff` not propagating `cancel_event`/`timeout_seconds`/`approval_callback` (`handoff.py#L168`), and `_extract_json_object()` stopping at the first `{...}` block (`agent.py#L443`).

### Reproducibility & Verification
```bash
git clone https://github.com/joyy28879-netizen/cortensor-openminion-agent.git
cd cortensor-openminion-agent
python3 -m unittest discover -s tests -v                  # 17/17 tests PASS
python3 -m agent.cli run --output runs/sample_trace.json # Run 5-node PoI workflow
python3 -m agent.cli replay --trace runs/sample_trace.json
python3 -m ui.server --port 3199                         # Open Web Inspector
```
