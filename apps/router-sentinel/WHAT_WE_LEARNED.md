# What We Learned — Actionable Product Feedback for OpenMinion `0.1.x` & Cortensor

Building **`router-sentinel`** end-to-end on **`openminion==0.1.26`** (Python `3.11.9`, Windows 11) gave us concrete engineering feedback directly relevant to scaling OpenMinion agents on decentralized Cortensor miner networks.

---

## Top 5 Actionable Recommendations

### 1. Deduplicate `task_update` / `$defs.TaskCondition` Out of Per-Tool Schemas (High Impact for Cortensor Miners)
- **Observed:** OpenMinion injects a ~1,650-character `task_update` parameter + `$defs.TaskCondition` block into **every single `@tool` JSON schema**. With just 5 tools, the `tools` array alone bloats to `9,554` characters and the decision request hits **`20,927` characters (~5,200 tokens)** — overflowing 4K-context inference nodes and 16K-character gateways (`HTTP 413`).
- **Recommendation:** Expose `task_update` as a single dedicated runtime tool (e.g., `runtime_task_update`) OR provide an opt-out flag (`enable_task_tracking=False`) on `Agent(...)` for bounded single-shot / operational agents. That immediately saves `~1.6KB × (N - 1)` characters per turn.

### 2. Validate Unsupported `@tool(min_scope=...)` Spellings at Decoration Time (Tracked in `#1124` → `#1105`/`#1127`)
- **Observed:** While canonical `"READ_ONLY"` (and case-normalized `"read_only"`) classifies as read via the policy owner, passing an **unsupported spelling** like `@tool(min_scope="read", idempotent=True)` or `"READ_ONLYY"` succeeds silently at decoration time and then falls back fail-closed to generic write confirmation (`UNKNOWN_REVERSIBILITY`) at runtime.
- **Recommendation:** Validate non-empty `min_scope` values against the declared valid scope set at declaration time (currently being coordinated upstream in `openminion#1105` / `#1127`, with attribution on [`openminion#1124`](https://github.com/openminion/openminion/issues/1124)) without introducing silent guessing or changing omitted/empty family-default inheritance. See proposal notes in [`patches/0001-validate-tool-min-scope.patch`](patches/0001-validate-tool-min-scope.patch).

### 3. Reduce Per-Turn Internal LLM Round-Trips for Decentralized Inference Backends
- **Observed:** Even a trivial 10-character user turn triggered **4 outbound `/chat/completions` calls** (`REQ 0` intent, `REQ 1` decision, and **two** consecutive internal freshness-routing classifier calls `REQ 2` & `REQ 3`).
- **Recommendation:** Add a `latency_profile="cortensor_decentralized"` (or `skip_freshness_classifier=True` when custom tools are explicitly supplied via `Agent(tools=[...])`) so Cortensor miner sessions spend inference cycles on actual tool decisions rather than redundant metadata classification.

### 4. Make `OpenMinionConfig()` Valid by Default & Support YAML in `load_config()`
- **Observed:**
  1. `OpenMinionConfig()` creates `agents={}` which immediately raises `ConfigValidationError: OpenMinionConfig.agents is empty` in `APIRuntime.from_config()`.
  2. `load_config("config.yaml")` calls `json.loads()` unconditionally and fails with `ConfigError: Invalid JSON config`, even though `pyyaml` is already a required dependency of `openminion`.
- **Recommendation:** Provide a `OpenMinionConfig.minimal(provider=..., model=...)` factory helper for Python SDK adopters, and dispatch `.yaml`/`.yml` files through `yaml.safe_load()` inside `openminion.base.config.io.load_config()`.

### 5. Lazy-Load Built-In Tool Registrars When `Agent(tools=[...])` Is Explicit
- **Observed:** Every `APIRuntime.from_config()` boot registers 40+ built-in tool families (`k8s`, `iac`, `gitops`, `weather`, `gws`, `browser`, `scrapling`, `firecrawl`, etc.) taking ~2.5s and emitting 50+ `INFO` log lines even when the caller supplies an explicit 2-tool `Agent(tools=[...])`.
- **Recommendation:** Support `APIRuntime.from_config(..., load_builtin_tools=False)` for lightweight CLI / microservice / CI agents built on the OpenMinion Python SDK.

---

## What Worked Particularly Well (Keep Doing This!)
- **Action Policy Enforcement (`approval_callback`)** is rock-solid: separating `READ_ONLY` probes from `WRITE_SAFE` brief generation and `dangerous=True` quarantine actions took <20 lines of code and blocked unauthorized destructive actions reliably.
- **`subagent()` + `Handoff()` ergonomics** are clean and intuitive — sharing the parent's `APIRuntime` without double-closing SQLite handles worked seamlessly on Windows 11.
- **SQLite Session & Memory Migrations (`v1` → `v10`)** ran out of the box on Windows without path or locking issues.
- **Runtime Diagnostics (`runtime_posture`, `capability_report`, `tool_inventory_report`)** give operators real visibility into tool readiness and missing binaries (`semgrep`, `trivy`, `gws`) — a strong foundation for Cortensor node operators.
