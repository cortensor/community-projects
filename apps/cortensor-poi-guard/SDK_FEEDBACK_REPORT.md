# OpenMinion 0.1.26 SDK — Building-Block Findings & Improvement Report

**Project:** Cortensor Proof-of-Inference Guard (`cortensor-poi-guard`)  
**Hackathon:** Cortensor Hackathon #5 (DoraHacks #2418)  
**Environment Tested:**
- `openminion==0.1.26` (installed directly from PyPI)
- Python `3.13.7` (64-bit) on Windows 11 (`win32`)
- Dependencies: `httpx==0.29.0`, `pydantic==2.14.4`, `fastapi==0.168.0`, `pytest==9.2.0`

---

## 1. Building-Block Scorecard (What Worked vs. Rough Edges)

| Building Block | Status | Notes |
| :--- | :--- | :--- |
| **`CortensorProvider` (`cortensor_completion` + `openai_chat`)** | ✅ Worked well (after OM-01 proxy fix) | Native session pool failover (`session_ids`), off-chain URN retry wait (`_OFFCHAIN_RESULT_MIN_WAIT_ATTEMPTS`), empty payload backoff, and rich `LLMResponse.telemetry` worked cleanly over real HTTP. |
| **Typed `Agent[InputT, OutputT]` + Pydantic coercion** | ✅ Worked well (rough edge in OM-02) | `_extract_json_object()` gracefully recovered JSON even when OpenMinion prepended the `"poi_guard: "` agent prefix. |
| **`@openminion.tool` + `action_policy` risk scopes** | ✅ Worked well | `min_scope="READ_ONLY", idempotent=True` ran automatically without prompting; `WRITE_SAFE` and `dangerous=True` reliably routed to `approval_callback`. |
| **Delegation (`subagent` + `Handoff`)** | ✅ Worked well (minor rough edge OM-05) | Bounded `SubagentRunContext` with isolated transcript, `timeout_seconds`, and typed Pydantic `output_type` handback worked cleanly end-to-end. |
| **Sessions & `resume=True`** | ✅ Worked well (cleanup bug OM-03) | SQLite session persistence and multi-turn `resume=True` continuity worked cleanly across turns. |
| **`MemoryBundle` portability** | ✅ Worked well | `memory_bundle.v1` JSON serialization & `MemoryBundle.from_json()` round-tripped cleanly. |
| **Diagnostics (`runtime_posture`, `capability_report`, `runtime_self_model`, `tool_inventory_report`)** | ✅ Worked well | Rich introspection surfaces made building a live telemetry dashboard straightforward. |
| **BrainRunner structured `submit_output` loop** | ⚠️ Heavy overhead / rough edge OM-04 & OM-06 | Executes freshness-routing classifier + closure judgment passes and silently truncates tool strings at 1200 chars. |

---

## 2. Detailed Reproducible Findings & Upstream Proposals

### OM-01 (High): `ProviderHTTPClient` routes `127.0.0.1` through Windows system proxy → `HTTP 502`

- **Location:** `openminion/modules/llm/providers/transport/client.py:86`
- **Building Block:** `CortensorProvider` / LLM HTTP Transport
- **Steps to Reproduce:**
  1. On Windows with a system HTTP proxy enabled in Internet Options (`ProxyEnable=1`, `ProxyServer=127.0.0.1:7890`, `ProxyOverride=localhost;127.*;...`) and no `NO_PROXY` environment variable set:
  2. Run a local Cortensor Router v2 (default `_DEFAULT_BASE_URL = "http://127.0.0.1:8080/api/v2/completions"`) or local Ollama (`http://127.0.0.1:11434`).
  3. Execute `Agent(runtime=APIRuntime.from_config(...)).run("hello")` with `provider="cortensor"`.
- **Expected Behavior:** Loopback requests (`127.0.0.1`, `localhost`, `::1`) bypass the Windows system proxy just as Windows `ProxyOverride` specifies.
- **Actual Behavior:** `httpx.Client(follow_redirects=True, trust_env=True)` reads `urllib.request.getproxies()` from the Windows registry without honoring `ProxyOverride`, forwarding `127.0.0.1` traffic to the proxy and failing immediately with:
  ```text
  ProviderError: PROVIDER_ERROR: cortensor request failed with HTTP 502: HTTP 502
  ```
- **Workaround in Our App:** `_ensure_loopback_no_proxy()` appends `127.0.0.1,localhost,::1` to `os.environ["NO_PROXY"]` before initializing `APIRuntime` or `CortensorProvider`.
- **Proposed Upstream Fix:** In `ProviderHTTPClient._get_client()` (or `_read_http_response`), detect loopback hosts (`127.0.0.1`, `localhost`, `::1`) and instantiate a direct/no-proxy transport (or merge loopback hosts into `mounts` / `trust_env=False` for loopback URLs).

---

### OM-02 (High): `approval_callback` returning `False` raises `AgentOutputValidationError` on typed `Agent(output_type=BaseModel)`

- **Location:** `openminion/api/agent.py:409` (`Agent._to_run_result` → `_coerce_output`)
- **Building Block:** Permissions (`action_policy` + `approval_callback`) & Typed `Agent`
- **Steps to Reproduce:**
  1. Define a Pydantic model `ReleaseGuardVerdict` and a `@tool(dangerous=True)` function `promote_release_gate`.
  2. Create `Agent(output_type=ReleaseGuardVerdict, tools=[promote_release_gate], runtime=rt)`.
  3. Call `agent.run(..., approval_callback=lambda name, args, aid: False)`.
- **Expected Behavior:** Either (a) OpenMinion passes a structured `{"status": "denied_by_policy"}` tool observation back to the LLM so the agent can produce a valid typed `ReleaseGuardVerdict` with `release_promoted=False`, OR (b) raises a dedicated `ActionDeniedError` / populates `AgentRunResult(run_state="confirmation_denied")` before attempting Pydantic validation.
- **Actual Behavior:** The runtime short-circuits the turn with raw prose `'poi_guard: Confirmation denied. The action was not run.'` and passes that string into `_coerce_output()`, throwing:
  ```text
  openminion.api.agent.AgentOutputValidationError: Reply did not validate against ReleaseGuardVerdict:
  Invalid JSON: expected value at line 1 column 1 [input_value='poi_guard: Confirmation denied. The action was not run.']
  ```
- **Proposed Upstream Fix:** Add a typed `ToolApprovalDeniedError` (or pass denial as a tool result back into `BrainRunner` when `output_type` is a `BaseModel`, controlled by a flag like `return_denial_to_model=True`).

---

### OM-03 (Medium): `APIRuntime.close()` leaks SQLite file lock on `brain/sessions.db` on Windows

- **Location:** `openminion/api/runtime.py:171` & `BrainBridgeService`
- **Building Block:** Runtime lifecycle / SQLite storage
- **Steps to Reproduce:**
  1. On Windows, create `with tempfile.TemporaryDirectory() as tmp:` and initialize `rt = APIRuntime.from_config(..., home_root=Path(tmp), data_root=Path(tmp) / ".openminion")`.
  2. Run a single `Agent(runtime=rt).run("hi")` turn, then call `rt.close()`.
  3. Exit the `TemporaryDirectory` context manager.
- **Expected Behavior:** All SQLite handles under `.openminion/state/` are closed cleanly so temp directories delete without errors.
- **Actual Behavior:** Raises:
  ```text
  PermissionError: [WinError 32] The process cannot access the file because it is being used by another process:
  '...\.openminion\state\brain\sessions.db'
  ```
- **Proposed Upstream Fix:** Ensure `BrainBridgeService.close()` explicitly closes its `sessions.db` SQLite connection and is invoked inside `close_unregistered_runtime_components(self)` during `APIRuntime.close()`.

---

### OM-04 (Medium): `TOOL_MESSAGE_STRING_LIMIT = 1200` silently truncates JSON tool outputs

- **Location:** `openminion/modules/brain/constants.py:81`
- **Building Block:** Tool execution & BrainRunner observations
- **Observed Behavior:** Returning a JSON string longer than 1,200 characters (such as a 3-node inference telemetry payload with full samples) causes BrainRunner to hard-slice the string mid-JSON. Downstream LLM calls receive malformed JSON without a structured truncation envelope (`{"truncated": true, "artifact_ref": ...}`).
- **Workaround in Our App:** Keep LLM-facing tool returns compact (< 900 chars) and retain full raw node samples on the per-run context object.
- **Proposed Upstream Fix:** Make `TOOL_MESSAGE_STRING_LIMIT` configurable per agent/runtime and, when truncating JSON, wrap in a valid JSON envelope with `truncated: true` and a summary pointer.

---

### OM-05 (Low): `Handoff` hardcodes `min_scope_default="WRITE_SAFE"` even for read-only subagents

- **Location:** `openminion/api/handoff.py:235`
- **Building Block:** Multi-agent delegation (`Handoff` + `subagent`)
- **Observed Behavior:** `build_delegate_family_spec()` sets `min_scope_default="WRITE_SAFE"`, causing purely analytical, zero-tool read-only subagents (like our `ForensicSubagent`) to trigger `approval_callback` confirmation prompts.
- **Proposed Upstream Fix:** Allow `Handoff(target=..., min_scope="READ_ONLY")` or derive the handoff's scope automatically from the maximum risk scope of `target.tools` (defaulting to `READ_ONLY` when the child subagent has no write/dangerous tools).

---

### OM-06 (Low): Heavy embedded bootstrap overhead & missing `CortensorProvider` re-export

- **Locations:** `openminion/api/core/bootstrap.py`, `openminion/modules/llm/providers/cortensor/__init__.py`, `openminion/base/config`
- **Observed Behavior:**
  1. `from openminion.modules.llm.providers.cortensor import CortensorProvider` raises `ImportError`; callers must import from `.adapter`.
  2. `AgentProfileConfig` accepts `provider="..."` but rejects `model="..."` (`TypeError: unexpected keyword argument 'model'`), requiring model overrides via `providers.<name>.model` or `Agent(model=...)`.
  3. `APIRuntime.from_config()` unconditionally registers all **106** built-in tools and executes **4+ LLM calls** on even a single-turn echo prompt (including freshness-routing classifiers and closure judgments), adding startup latency and extra token cost on decentralized networks.
- **Proposed Upstream Fix:**
  - Re-export `CortensorProvider` from `openminion.modules.llm.providers.cortensor.__init__`.
  - Provide an `embedded_minimal=True` / `builtin_tools=False` option on `APIRuntime.from_config()` for lightweight Python SDK agents that only need custom `@tool` functions and want to minimize decentralized inference round-trips.

---

### OM-07 (Low): Repeated `context selection credit failed` warnings on fresh sessions

- **Location:** `openminion/modules/context/service.py`
- **Observed Behavior:** Every fresh turn logs multiple `WARNING openminion.modules.context.service: context selection credit failed id=<uuid>: record not found` messages to stderr.
- **Proposed Upstream Fix:** Guard the credit update with an existence check or downgrade missing ephemeral selection IDs to `DEBUG`.

---

## 3. Summary of Value Delivered to Cortensor & OpenMinion

Despite these 0.1.x rough edges, **OpenMinion 0.1.26's core architecture is genuinely strong**: declarative typed `Agent`s, `@tool` risk scoping, bounded `subagent` + `Handoff` lineage, native `CortensorProvider` session failover + URN retry handling, portable `MemoryBundle` exports, and rich `APIRuntime` diagnostics all compose cleanly into production-grade decentralized AI workflows. Addressing **OM-01** (Windows loopback proxy bypass) and **OM-02** (typed `output_type` handling on denied `approval_callback`) will immediately remove the two biggest friction points for Cortensor builders.
