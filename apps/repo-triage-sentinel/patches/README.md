# Upstream Fix PRs & Patch Archive for `OpenMinion/openminion` (`v0.1.24` -> Shipped in `v0.1.25–0.1.27`)

Each `.patch` file below was authored against `openminion==0.1.24` and verified with `git apply --check` plus `py_compile`. **All 3 submitted Fix PRs (`#862`, `#863`, `#864`) were MERGED upstream and shipped on PyPI in `v0.1.25` through `v0.1.27`.**

| Patch | Target File(s) | Severity | Upstream PR | Summary |
|---|---|---|---|---|
| [0001-cortensor-enable-fallback-tool-calls-and-http-reuse.patch](./0001-cortensor-enable-fallback-tool-calls-and-http-reuse.patch) | `src/openminion/modules/llm/providers/cortensor/adapter.py` | **S-Tier (Cortensor)** | [**#862**](https://github.com/openminion/openminion/pull/862) (**MERGED** `836ecccb` · PyPI `v0.1.25–0.1.27`) | Replaced hardcoded `fallback_enabled=False` (`:470`) with `bool(request.tools and supports_fallback_tool_calling(tool_call_strategy))` so Cortensor `/api/v2/completions` tool calls parse; restored `http_client` reuse (`:261-279`). |
| [0002-handoff-shared-tool-reuse-and-callback-forwarding.patch](./0002-handoff-shared-tool-reuse-and-callback-forwarding.patch) | `src/openminion/api/agent.py`, `src/openminion/api/handoff.py` | **S-Tier (SDK Core)** | Same-thread dedup fixed in `0.1.27`; callback forwarding archived | Fails fast at `Agent.__init__` when a `Handoff` target declares temporary `@tool`s on a shared `APIRuntime`, deduplicates already-registered tools, and propagates `approval_callback`/`timeout_seconds`/`cancel_event`/`on_delta`. |
| [0003-policy-windows-skip-posix-world-writable-check.patch](./0003-policy-windows-skip-posix-world-writable-check.patch) | `src/openminion/modules/policy/diagnostics/security.py` | **A-Tier (Windows)** | [**#863**](https://github.com/openminion/openminion/pull/863) (**MERGED** `4b701c32` · PyPI `v0.1.25–0.1.27`) | Skips POSIX `stat.S_IWOTH` checks on Windows (`os.name == "nt"`), eliminating 3 false-positive `Path is world-writable (0o666/0o777)` warnings in `openminion doctor`. |
| [0004-config-default-channel-and-wheel-doc-url.patch](./0004-config-default-channel-and-wheel-doc-url.patch) | `src/openminion/base/config/core.py`, `src/openminion/base/config/parser/{profiles,payload,runtime}.py` | **A-Tier (Config DX)** | [**#864**](https://github.com/openminion/openminion/pull/864) (**MERGED** `13ba201c` · PyPI `v0.1.25–0.1.27`) | Defaults `AgentProfileConfig.default_channel` to `"console"` (preventing turn-1 `invalid_channel` errors under programmatic `APIRuntime.from_config`), and replaces dead wheel-relative doc links. |
| [0005-agent-typed-approval-error-before-output-coercion.patch](./0005-agent-typed-approval-error-before-output-coercion.patch) | `src/openminion/api/agent.py` | **A-Tier (Typed API)** | Patch archive | Raises a dedicated `AgentApprovalRequiredError` (with `denied`, `command_id`, `raw_text`, `metadata`) before calling `_coerce_output()` whenever a structured-output turn stops on `policy_confirmation_prompt` / `brain_status="waiting_user"`. |

## Applying Against an `OpenMinion/openminion` Checkout

```bash
git clone https://github.com/OpenMinion/openminion.git
cd openminion
git apply --check /path/to/patches/0001-cortensor-enable-fallback-tool-calls-and-http-reuse.patch
git apply /path/to/patches/0001-cortensor-enable-fallback-tool-calls-and-http-reuse.patch
```

See [SDK_FEEDBACK_REPORT.md](../SDK_FEEDBACK_REPORT.md) for full root-cause analyses and minimal standalone reproduction scripts for every patch.
