# Building Blocks Tested (`openminion 0.1.26`)

This document records empirical findings from building and running **DriftGuard** on **OpenMinion Python SDK `0.1.26`** (Python `3.12.10` on Windows 11, paired with cloud OpenAI-compatible inference via `free/claude-sonnet-4.6`).

---

## Summary Matrix

| # | Building Block | OpenMinion `0.1.26` Surface Exercised | Verification Method | Verdict |
| :---: | :--- | :--- | :--- | :---: |
| 1 | **Agent Execution & Forced Tools** | `Agent(..., tools=[...], forced_tools=["scan_markdown_claims"])` | Live runs (`live-demo-final`, `openminion-dogfood-v4`) | **Worked** |
| 2 | **Models & Provider Switching** | `agents.json` via `OpenMinionConfig` + `OPENAI_BASE_URL` + `CortensorProviderConfig` | Live runs + config unit tests | **Worked (2 quirks)** |
| 3 | **Structured `@tool`** | `@tool(min_scope="READ_ONLY", idempotent=True)` & `@tool(min_scope="WRITE_SAFE")` | 22 pytest + live tool execution + `#1116` probe | **Worked (known `#1116` constraint)** |
| 4 | **Permissions & Human Approval** | `approval_callback` (`pause` / `allow_once` / `deny`) | Unit & CLI policy tests + live `task.update` probe | **Mixed (see collision bug)** |
| 5 | **Durable Sessions & Resume** | `session_id`, `thread_id`, & `agent.run(..., resume=True)` | Live cross-process `--resume` test (`live-demo-final`) | **Worked with caveat** |
| 6 | **Portable Memory** | `openminion.modules.memory.portability` (`MemoryBundle`, `export_bundle`, `save_bundle`, `load_bundle`, `import_bundle`) | Baseline roundtrip + waiver persistence | **Worked** |
| 7 | **Skills / Prompt Pack** | `skills/drift-auditor/SKILL.md` | Reusable audit workflow specification | **Worked** |
| 8 | **Bounded Delegation** | `subagent(parent, name="evidence-verifier", timeout_seconds=...)` & `Handoff(target=...)` | Real `APIRuntime` wiring tests + live coordinator context | **Worked (config quirk)** |
| 9 | **Typed Structured Output** | `output_type=DriftAuditReport`, `AgentOutputValidationError` | Real `Agent` probe + mock error recovery tests | **Bug hit with tools** |
| 10 | **Diagnostics & Telemetry** | `agent.run_stream(..., on_delta=...)`, `AgentRunResult` (`stats`, `run_id`, `run_state`, `thread_id`, `metadata`) | Live `run_stream` capture (`25–28` events/turn) | **Worked** |

---

## Live Telemetry Snapshots (Observed Output)

### 1. Reproducible Fixture Audit (`sample_drifted_repo`) — Live Turn & Cross-Process Resume
- **Initial Live Run (`session_id="live-demo-final"`, `--approval deny`, model `free/claude-sonnet-4.6`):**
  - Exit code: `0` · `run_state`: `"completed"` · `run_id`: `"5a3a068cfa98448e982c989fc233f645"`
  - `thread_id`: `"live-demo-final:2903973207ab439c9ba4c30184e8c73d"`
  - Streaming (`on_delta`): `25` events (`PhaseStatus`: `22`, `budget_event`: `1`, `tool_started`: `1`, `tool_completed`: `1`)
  - `AgentRunResult.stats`: `llm_calls=5`, `tool_calls=1`, `tool_errors=0`, `input_tokens=18035`, `output_tokens=1350`, `duration_ms=34738`
  - Result: Scanned `7` claims across `docs/quickstart.md`, flagged all `3` intentional drifts (`docs/legacy-guide.md`, `samplecli inspect demo --unknown-flag`, `from samplecli import LegacyRunner`), and kept `0` files written under `.driftguard/patches/`.
- **Cross-Process Resume Run (`--session-id live-demo-final --resume`):**
  - Exit code: `0` · `run_id`: `"0ee068b9b8fc49378c0548c75aefa245"` · `run_state`: `"completed"`
  - Streaming (`on_delta`): `27` events (`PhaseStatus`: `24`, `budget_event`: `1`, `tool_started`: `1`, `tool_completed`: `1`)
  - `AgentRunResult.stats`: `llm_calls=7`, `tool_calls=1`, `tool_errors=0`, `input_tokens=24286`, `output_tokens=2159`, `duration_ms=43716`
  - Notable observation: On `--resume`, `result.thread_id` collapsed to `"live-demo-final"` (without `:hash`), and OpenMinion's adaptive loop surfaced `"[act] closure judgment unavailable; turn marked unverified and stopped..."` while still reporting `run_state="completed"`.

### 2. Live Dogfooding Audit on `openminion/openminion` (`docs/`)
- **Session:** `openminion-dogfood-final` (`openminion_dogfood_v4`) · Model: `free/claude-sonnet-4.6`
- **Telemetry:** Exit code `0` · `run_id`: `"224c7f35ebfc4ef78408bddd2a4ecc51"` · `run_state`: `"completed"` · `thread_id`: `"openminion-dogfood-v4:bda8fb9c017746e4a28d7b11f4b8ea3a"`
- **Stream Events:** `28` total (`PhaseStatus`: `25`, `budget_event`: `1`, `tool_started`: `1`, `tool_completed`: `1`)
- **Stats:** `llm_calls=6`, `tool_calls=1`, `tool_errors=0`, `input_tokens=23562`, `output_tokens=1556`, `duration_ms=85408` (agent turn) / `239781` ms total
- **Audit Accuracy:** Scanned `138` extracted Markdown claims across `openminion/docs/`: `136` verified cleanly (including 2- and 3-level nested CLI subcommands such as `openminion config export`, `openminion status tokens`, `openminion tasks scheduler status`, and `openminion tasks update`), leaving `2` flagged `repo_path` items:
  1. `docs/guides/commerce-order-care.md:95` referencing `docs/trackers/wip/openminion-commerce-order-lifecycle-readiness-2026-10-06-tracker.md` (not present in this repository).
  2. `docs/source-tree-owner-map.md:10` referencing `src/openminion/README.md` (contextual prose explaining `"rather than src/openminion/README.md"` — an illustrative example where human/LLM triage correctly distinguishes explanatory prose from a missing target).

---

## Building Block Notes (Worked vs. Broke)

1. **`forced_tools` & `@tool`:** Forced first-turn invocation of `scan_markdown_claims` worked reliably once prompt phrasing avoided built-in `task.update` triggers. All DriftGuard tools use primitive `str`/`int`/`bool` args to avoid `openminion#1116` (`Optional[list[str]]` container coercion issues, isolated in `tests/tools/test_openminion_1116_repro.py`).
2. **`output_type` + Tool/Policy Interaction (Bug Found):** When `output_type` is attached to an `Agent` that triggers a `policy_confirmation_prompt` (for example if the model invokes built-in `task.update`), `Agent._to_run_result()` (`openminion/api/agent.py:409`) runs `_coerce_output(reply_text)` **on the confirmation prompt string itself**, raising `AgentOutputValidationError` before callers can inspect `result.metadata["respond_kind"]` or `result.thread_id`.
3. **Config Resolution (`AgentProfileConfig` & `default_agent`):** Multi-agent `agents.json` files require `default_agent` to be set explicitly even when `Agent(agent_id=...)` is specified (`UnknownProfileError`), and `AgentProfileConfig.name` must match the dictionary key in `config.agents` because `resolve_timeout_seconds()` looks up `resolve_agent_config(config, profile.name)`.
4. **Adaptive Loop Overhead:** Even for a 1-tool prompt, the internal adaptive controller makes `5–8` LLM calls (`~18k–24k` input tokens) across `PhaseStatus` phases (`DECIDE`, `ACT`, `freshness_classify`, `judge`, `reflect`), making the default `45s` `gateway.api_turn_timeout_seconds` tight on multi-step tool runs.
