# OpenMinion 0.1.26 SDK Findings & Building-Block Audit

**Tested Package:** `openminion==0.1.26` (Python 3.12.3, macOS)  
**Testbed:** `PreMortemMinion` (3-minion adversarial chaos-engineering swarm with `@tool`, `PolicyCtl` / `approval_callback`, `MemoryBundle`, `subagent`, `Handoff`, `APIRuntime`, and `ProviderRegistry`)

---

## Building-Block Scorecard

| Building Block | API Surface Tested | Status | Notes |
| :--- | :--- | :--- | :--- |
| **`Agent` & Typed Output** | `openminion.Agent(..., output_type=BaseModel)` | **PASS** | Pydantic coercion + `_extract_json_object` recovery work reliably, even when `GatewayService` prepends the agent profile name (`premortem_orchestrator: {...}`). |
| **`@tool` Decorator & Risk Policy** | `openminion.tool(min_scope=..., dangerous=..., idempotent=...)` | **PASS** | Clean schema generation from Python type hints; `min_scope="READ_ONLY"` runs without prompting while `dangerous=True, idempotent=False` enforces `ENFORCE_SAFE_CONFIRM`. |
| **Action Policy & `approval_callback`** | `agent.run(..., approval_callback=gate)` | **PASS (with Handoff caveat)** | Direct `Agent.run` and `subagent.run` enforce `approval_callback(tool_name, args, approval_id)` reliably and block execution when returning `False`. |
| **`APIRuntime` & `ConfigManager`** | `APIRuntime.from_manager(ConfigManager.load(...))` | **WORKAROUND** | Fails out-of-the-box with `ConfigManagerError` if no `.openminion/agents.json` exists on disk. |
| **`subagent()` Bounded Child** | `openminion.subagent(parent=..., timeout_seconds=...)` | **WORKAROUND** | Sequential `subagent(parent=...)` works cleanly, but nested execution and `memory_posture="read_only_bounded"` hit hard v1 blocks. |
| **`Handoff` Delegation Tool** | `openminion.Handoff(target=...)` | **GAP** | `build_delegate_tool` drops parent `approval_callback` and triggers a cross-thread `temporary_registration_scope` deadlock on shared runtimes. |
| **`MemoryBundle` Portability** | `openminion.MemoryBundle.to_json()` / `from_json()` | **PASS** | Clean portable JSON serialization for inter-minion crash evidence and verification handoff. |
| **Provider Plugin Extensibility** | `LLMProvider` / `ProviderRegistry` / `build_runtime_llm_handle` | **GAP** | `SUPPORTED_PROVIDERS` allow-list blocks custom `llmctl.providers` entry points, and `BrainRunner` requires undocumented `submit_output` internal turns. |

---

## Detailed Findings & Reproductions

### 1. `Agent()` Without Config Fails Instead of Using In-Memory Defaults
* **Where:** `openminion/base/config/manager.py:63` (`ConfigManager.load`) called by `openminion/api/agent.py:143` (`Agent._ensure_runtime`).
* **Observation:** Calling `Agent(name="smoke", instructions="hello").run("ping")` in a fresh script without an existing `.openminion/agents.json` raises `ConfigManagerError: config file not found: .../.openminion/agents.json`.
* **Impact:** High friction for first-time SDK adopters writing embedded Python agents or unit tests.
* **Recommendation:** Provide `Agent.from_defaults()` or allow `OpenMinionConfig()` in-memory bootstrap when `config_path=None` and no file exists on disk.

### 2. `subagent(..., memory_posture="read_only_bounded")` Raises Unconditionally in v1
* **Where:** `openminion/api/handoff.py:292-293` (`subagent`).
* **Observation:** Despite `SubagentRunContext` validating `memory_posture in {"none", "read_only_bounded"}` (line 55), `subagent()` immediately raises `ValueError("developer subagent memory grants are not bound in v1")` whenever `memory_posture != "none"` or `memory_grant_id` is supplied.
* **Workaround:** Keep `memory_posture="none"` and pass explicit portable `MemoryBundle` artifacts via tool calls (`store_memory_bundle` / `load_memory_bundle`).
* **Recommendation:** Either wire `materialize_subagent_run_context` to `DelegatedMemoryReadRequest` seamlessly when `memory_posture="read_only_bounded"` or mark the parameter experimental in the signature docstring.

### 3. `Handoff` Drops `approval_callback` & Shared-Runtime `subagent` Deadlocks When Nested
* **Where:**
  * `openminion/api/handoff.py:168-170` (`build_delegate_tool` -> `_handler_fn`)
  * `openminion/modules/tool/registry/__init__.py:98` (`temporary_registration_scope`)
* **Observation:**
  1. `build_delegate_tool` calls `handoff.target.run(message)` without forwarding the parent turn's `approval_callback`. Any `WRITE_SAFE` or `dangerous=True` tool inside the delegated peer is blocked with `ENFORCE_SAFE_CONFIRM`.
  2. Invoking a `subagent(parent=...)` (which shares `parent._runtime`) with `@tool`-decorated tools *inside* a parent agent's turn raises:
     `RuntimeError: Temporary tool registration in a cross-thread shared-runtime handoff would deadlock; use a separate runtime for the child agent`.
* **Workaround:** Run `subagent(parent=surgeon, ...)` sequentially right after `surgeon.run(...)` exits its `temporary_registration_scope`, passing `approval_callback=gate` explicitly.
* **Recommendation:** Forward `approval_callback` via contextvar/runtime turn state into `build_delegate_tool`, and scope `temporary_registration_scope` by `run_id` rather than a single global lock so shared-runtime subagents can execute cleanly inside parent turns.

### 4. `APIRuntime` Instantiates Separate `LLMCTL` Instances per `Agent` Override
* **Where:** `openminion/api/core/profiles.py:279-285` (`_runtime_cache_key`) & `openminion/api/core/bootstrap.py:229`.
* **Observation:** Passing `instructions=...` or `tools=...` on `Agent` causes `APIRuntime` to cache a new `AgentService` under `agent_name||overrides.cache_key()`, spawning a fresh `LLMCTL` instance instead of reusing `runtime.llm_runtime.client`.
* **Impact:** Swapping a test/mock provider on `runtime.llm_runtime.client.llmctl.registry` silently has no effect on agents created with custom `instructions`.
* **Recommendation:** Allow passing a custom `LLMProvider` or `LLMCTL` factory directly to `APIRuntime` / `OpenMinionConfig`.

### 5. `SUPPORTED_PROVIDERS` Allow-List Blocks Custom `llmctl.providers` Plugins
* **Where:** `openminion/modules/llm/providers/plugins.py:64` vs `openminion/modules/llm/providers/factory.py:28-40,379`.
* **Observation:** `plugins.py` cleanly discovers external `llmctl.providers` entry points, yet `factory.py`'s `_provider_settings_for_llmctl_bridge` hardcodes `SUPPORTED_PROVIDERS` and raises `ProviderError("Unknown provider ...")` before `LLMCTL` can ever route to a plugin provider.
* **Recommendation:** Consult `ProviderRegistry` before rejecting unknown provider names in `factory.py`.

### 6. Undocumented Internal `submit_output` Turns in `BrainRunner`
* **Where:** `openminion/modules/brain/loop/adaptive/finalization.py` & `openminion/modules/brain/retry.py`.
* **Observation:** Even for straightforward tool-calling turns, OpenMinion's adaptive loop fires multiple internal auxiliary turns (`purpose="freshness_classify"`, `purpose="act"` finalization, `purpose="judge"`) with `tools=[ToolSpec(name="submit_output", ...)]` expecting structured `FreshnessContract`, `FinalizationStatus`, and `ClosureJudgment` tool calls. If a lightweight/local model or custom test provider replies with plain text instead of calling `submit_output`, the run aborts with `[act] closure judgment unavailable`.
* **Recommendation:** Document the internal `submit_output` schemas in `LLMProvider` authoring docs and offer a `simple_react` / `fast_tool_loop` config toggle for local/smaller open-weight models (such as Cortensor miner models).

### 7. `ProviderHistoryMessage` Tool Output Truncation (~1,200 Chars)
* **Where:** `openminion.modules.context.service` (`ASPM-05: active_state_prompt_composition`).
* **Observation:** Long tool outputs (such as reading a full 12 KB source file or verbose JSON evidence) are truncated with `...[truncated]` around ~1,200 characters in subsequent `ProviderHistoryMessage` turns.
* **Workaround:** Paginate `read_target_source(relative_path, start_line, end_line)` in small line slices, keep tool JSON responses compact (<950 chars), and apply patches via surgical search-and-replace `edits_json` rather than echoing whole files.

