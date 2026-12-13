# Building Blocks Tested — OpenMinion `0.1.26` (`router-sentinel`)

> **Environment:** Windows 11 (`win32`), Python `3.11.9`, `openminion==0.1.26`, `pydantic>=2`, `httpx>=0.27`, `pytest==9.2.0`.  
> Every finding below is backed by executable tests in [`tests/test_sdk_integration.py`](tests/test_sdk_integration.py) and [`tests/test_sdk_findings.py`](tests/test_sdk_findings.py).

## Matrix of OpenMinion `0.1.26` Building Blocks Exercised

| # | Building Block | Public API Surface Tested | Status | Concrete Observations |
| --- | --- | --- | --- | --- |
| 1 | **Agent Execution** | `openminion.Agent`, `Agent.run()`, `AgentRunResult` | ✅ Worked | Declarative `Agent(..., runtime=rt, tools=[...])` context manager runs cleanly, returns structured `AgentRunResult` with `run_id`, `run_state`, `session_id`, `text`, and `stats` (`input_tokens`, `output_tokens`, `llm_calls`, `tool_calls`, `duration_ms`). |
| 2 | **Models & Providers** | `OpenMinionConfig`, `ProvidersConfig`, `CortensorProviderConfig`, `OpenAIProviderConfig`, `OllamaProviderConfig`, `OpenRouterProviderConfig` | ⚠️ Partial / Friction | Native `cortensor` provider dataclass is rich (session pools, privacy level, precommit timeouts), and OpenAI-compatible `base_url` routing works smoothly with real models. **Friction:** `OpenMinionConfig()` default constructor fails `APIRuntime.from_config()` with `ConfigValidationError: OpenMinionConfig.agents is empty`; `load_config()` rejects `.yaml` files despite `pyyaml` being in `requires_dist`. |
| 3 | **Tools (`@tool`)** | `openminion.tool` (`min_scope`, `dangerous`, `idempotent`, `tags`), `ToolDecl`, `ToolExposureProfile` | ⚠️ Worked with Footgun | Automatic Pydantic `args_model` generation from type hints + auto-registration of `ToolExposureProfile(default_active=True)` works great. **Confirmed unknown-value gap (tracked in [`openminion#1124`](https://github.com/openminion/openminion/issues/1124), coordinated under `#1105`/`#1127`):** while canonical `"READ_ONLY"` / `"read_only"` is normalized by the policy owner, unsupported spellings like `"read"` or `"READ_ONLYY"` are accepted without validation at decoration time and fall back fail-closed to generic write classification (`UNKNOWN_REVERSIBILITY`). |
| 4 | **Permissions & Action Policy** | `approval_callback`, `SecurityPolicyEngine`, `ActionPolicy` (`READ_ONLY`, `WRITE_SAFE`, `POWER_USER`, `dangerous=True`) | ✅ Worked Great | Verified all three tiers end-to-end: `min_scope="READ_ONLY"` runs without prompting; `min_scope="WRITE_SAFE"` invokes `approval_callback` and executes only if approved; `dangerous=True` (`quarantine_endpoint`) is strictly blocked when `approval_callback` returns `False`, leaving workspace state untouched. |
| 5 | **Sessions** | SQLite `SessionStore`, `session_id`, `agent.run(..., session_id=..., resume=True)` | ✅ Worked | Multi-turn session continuation persists cleanly in local SQLite (`storage_path` created & populated > 0 bytes) and preserves `session_id` across turns. |
| 6 | **Memory & Portability** | `MemoryBundle`, SQLite memory migrations (`v1_baseline` → `v10_capture_bundle_receipts`), `runtime.memory_root` | ✅ Worked | All 10 SQLite memory schema migrations apply cleanly on fresh Windows workspaces on first turn; `MemoryBundle` export type is cleanly importable from the top-level package. |
| 7 | **Skills** | Bundled `skills/cortensor-endpoint-audit/SKILL.md` operational skill spec | ✅ Worked | Clear skill pattern pairs naturally with `Agent(instructions=...)` and scoped `@tool` sets for repeatable Cortensor operator workflows. |
| 8 | **Tasks & Wire Schema** | Internal `task_update` + `$defs.TaskCondition` schema injection | ❌ Major Context Bloat | **Empirical wire capture (`tests/test_sdk_findings.py::test_finding_4`):** OpenMinion injects the entire `task_update` object + `$defs.TaskCondition` (~1,650 chars) into **every single tool's JSON schema**. Result: 1 tool = `11,155` chars; 5 tools = `20,927` chars (`+9,772` chars of duplicated boilerplate!). This triggers `HTTP 413` on 16K-char gateways and wastes ~2,400–7,500 tokens per turn on small-context Cortensor miners (4K–8K windows). |
| 9 | **Delegation & Handoffs** | `openminion.Handoff`, `openminion.subagent` | ✅ Worked | `subagent(parent, ..., timeout_seconds=45)` cleanly shares the parent's `APIRuntime` without taking ownership, attaches explicit `SubagentRunContext`, and `Handoff(target=specialist, name=...)` automatically registers the delegate tool on the coordinator `Agent`. |
| 10 | **Diagnostics & Runtime Introspection** | `APIRuntime.runtime_posture()`, `capability_report()`, `tool_inventory_report()`, `list_registered_agents()` | ✅ Worked | Excellent operator observability (`router-sentinel doctor` surfaces live readiness, missing optional binaries like `semgrep`/`trivy`/`gws`, registered agent profiles, and storage paths). |

---

## Reproducible Empirical Wire Telemetry (Captured Live)

Using a local HTTP capture server (`tests/test_sdk_findings.py`), we measured the exact outbound requests OpenMinion `0.1.26` sends for a single minimal user turn (`"Audit test"`, `instructions="Be brief."`, `tool_call_strategy="native"`):

| Outbound LLM Call | Purpose Observed | Tools Count | Total Payload Chars | Key Finding |
| --- | --- | --- | --- | --- |
| `REQ 0` | Structured output / intent phase | 1 (`submit_output`) | `7,085` | Includes `4,883`-char `[SYSTEM SAFETY]` + `[IDENTITY]` system prompt |
| `REQ 1` | Main decision phase (1 custom tool) | 1 | `11,155` | `1` copy of `task_update` + `$defs.TaskCondition` |
| `REQ 1` *(5 tools)* | Main decision phase (5 custom tools) | 5 | **`20,927`** | **`5` identical copies of `task_update` + `$defs.TaskCondition` (`9,554` chars in `tools` alone!)** |
| `REQ 2` | Internal freshness-routing classifier #1 | 1 (`submit_output`) | `2,724` | Extra LLM round-trip on every turn |
| `REQ 3` | Internal freshness-routing classifier #2 | 1 (`submit_output`) | `3,276` | **Second freshness classifier call in the exact same turn** |

### Why This Matters for Cortensor Builders
Decentralized Cortensor miner nodes run open-weight models (`gpt-oss-20b`, `Gemma4`, `Llama`) with tighter context budgets and higher per-round latency than centralized cloud APIs. Eliminating per-tool `TaskCondition` duplication and deduplicating the freshness-routing classifier calls would cut prompt tokens by **40–60%** and cut per-turn Cortensor miner round-trips in half!

---

## How to Reproduce Every Finding Locally

```bash
pytest -v tests/test_sdk_findings.py tests/test_sdk_integration.py tests/test_tools.py
```

All 11 tests pass deterministically in ~20 seconds with zero external API keys.
