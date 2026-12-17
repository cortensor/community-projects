# What We Learned: Feedback for OpenMinion 0.1.x and Cortensor Maintainers

This retrospective is written for OpenMinion 0.1.x and Cortensor maintainers. It summarizes the engineering lessons from building Minion X-Ray against OpenMinion 0.1.27, using evidence from both the offline test suite and a live end-to-end run (`docs/demo/verified-run.json`), and turns them into a prioritized improvement roadmap. The raw findings and the full building-block matrix live in [SDK_FINDINGS_LOG.md](SDK_FINDINGS_LOG.md) and [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## 1. Prompt-Cache-First BrainLoop Design (Biggest Cost and Latency Win)

### What the live data shows

Our verified live run (`run_9705e02ff729`, OpenMinion 0.1.27, OpenCode Go preset, `deepseek-v4.1-flash`) made 15 LLM calls and consumed:

- 96,143 input tokens, of which 57,728 were cached (60.0% cache hit ratio), and 4,078 output tokens.
- 3 deterministic `CACHE_BUST` findings totaling **~21,144 wasted tokens** (about 22% of all input tokens):
  - Call #10: cache hit `92.6% -> 64.5%`, ~5,249 wasted tokens, `system` prefix divergence at char 5,261 (hoisted tool-error recovery from `iteration/helpers.py:385-392`).
  - Call #14: cache hit `94.7% -> 51.8%`, ~6,750 wasted tokens, `system`/`tools[0]` boundary divergence at char 7,617 (hoisted plan-complete guidance from `plan_control.py:339`).
  - Call #15: cache hit `51.8% -> 0%` (critical), ~9,145 wasted tokens, `system` divergence at char 0 (`_answer_only_finalization_messages()` in `budget_control.py:658`).
- The AI Doctor's cache audit attributed another **~13.7k uncached input tokens to cold-start prefix churn**: calls #1-#4 had zero cache hits (23,137 uncached tokens), and calls #2 and #3 each busted the full prefix as the leading system block flipped order.
- The tool audit found tool-definition payloads around 6,605 tokens on call #2 (56.9% of that call's input) and a floor of roughly 3,025-3,156 tokens per call across calls #9-#14.

Root cause: BrainLoop injects transient mid-turn guidance as `Message(role="system", ...)` in `openminion/modules/brain/loop/tools/iteration/helpers.py:385-392`, `openminion/modules/brain/loop/tools/plan_control.py:339`, and `openminion/modules/brain/loop/tools/budget_control.py:626-667` (among other call sites). Before any provider adapter sees the request, `split_system_and_conversation()` (`openminion/modules/llm/client_call.py:388-400`, invoked at `services/brain/client.py:229-252`) scans the entire message list, extracts every `role="system"` message, joins them into the single leading `ProviderRequest.system_prompt`, and `provider_request_payload()` (`client_call.py:338`) places that mutated block ahead of tool definitions and all conversation history. This hoists late nudges into the prefix for **every** provider — even when `collapse_system_messages=False` (as on DeepSeek) — re-billing every token after the mutation point as uncached input.

### Recommended upstream changes

1. **Stop hoisting mid-turn guidance into the leading `system_prompt` in `split_system_and_conversation()`.** Only fold contiguous leading `role="system"` messages into `ProviderRequest.system_prompt`, and keep later mid-turn nudges (`iteration/helpers.py:385-392`, `plan_control.py:339`, `budget_control.py:626`) at the conversation tail (either preserved in position for providers that support mid-conversation system messages or downgraded to trailing `user` nudges where required).
2. **Freeze system-section order and content for the duration of a run.** The calls #2 and #3 divergence happened at char 0 because the leading system block order changed between early calls. Canonicalize the order of `[SYSTEM SAFETY]`, `[IDENTITY]`, runtime grounding, and tool-calling contract blocks once per run and avoid runtime-dependent rewrites mid-conversation.
3. **Avoid rewriting the prefix during budget finalization and keep tool schemas deterministic.** On call #15, `_answer_only_finalization_messages()` (`budget_control.py:658`) replaced the prompt from char 0 instead of appending a finalization instruction at the tail; keeping the existing prefix and deterministic tool-schema ordering preserves warm caches through the final answer.
4. **Add a prefix-invariance guard before sending.** The Doctor's top recommendation is a pre-send check that compares the new request prefix against the previous request, logs or asserts unexpected divergence, and tags the offending block. This turns silent cache busts into actionable local warnings.

Expected impact: eliminating the 3 observed prefix busts alone would have saved ~21,144 tokens on one 15-call run, and the recommendation set targets roughly 5.5% to 14.3% token savings per fix category.

## 2. Making `subagent()` + `Handoff` + `@tool` Composable Out of the Box

The declarative API is close to excellent, but three contracts block the natural composition:

- **Shared-runtime temporary tool registration deadlock.** `subagent(parent, tools=[@tool])` shares the parent runtime (`handoff.py:295-307`) and fails when invoked through `Handoff` with `RuntimeError: Temporary tool registration in a cross-thread shared-runtime handoff would deadlock` (`registry/__init__.py:93-101`, `agent.py:336-348`).
  - **Recommendation:** in `Agent._run_once()`, skip entering `temporary_registration_scope()` when the child's tool specs are already registered on the shared runtime, or deduplicate by `tool_decl.name` before acquiring the lock. Accepting both tool names and `@tool` callables in `subagent(tools=...)` would also make the common case obvious.
- **Hardcoded `WRITE_SAFE` scope on delegate handoff tools.** `build_delegate_family_spec()` sets `min_scope_default="WRITE_SAFE"` (`handoff.py:235`), so read-only subagent handoffs prompt for approval even under `allow_read_only_without_prompt=True`.
  - **Recommendation:** derive each `transfer_to_<name>` tool's `min_scope` from the target subagent's effective tools. If every target tool is `READ_ONLY`, declare the handoff tool `READ_ONLY`.
- **`@tool` fails on bound methods.** The decorator assigns `tool_decl`, `tool_family_spec`, and `tool_args_model` directly on `func` (`tools/decorator.py:269-272`), which raises `AttributeError` for bound instance methods.
  - **Recommendation:** have `@tool` return a wrapper function (using `functools.wraps` and `inspect.signature`) that carries the tool metadata in closure attributes instead of mutating the input callable in place. This also makes class-based tool providers work naturally.

Minion X-Ray works around all three (passing registered read-only tool names to `subagent()`, auto-approving `transfer_to_*` in `approval_callback`, and wrapping bound methods before decorating), and the live Doctor run invoked both subagents and exported a patch successfully.

## 3. Isolating Internal Brain Phases (`judge` / `reflect`) from User `Agent(instructions=...)`

`Agent(instructions=...)` sets `override_system_prompt` (`agent.py:186`), which overwrites `identityctl._system_prompt` globally (`post_execution/context.py:638-648`). `BridgeIdentityClient.render(..., purpose="judge")` (`modules/brain/adapters/context/bridges/identity.py:121-131`) then injects that override into OpenMinion's internal `brain.closure_gate` call (`purpose="judge"`, `modules/brain/execution/runtime/closure/evaluator.py:252-275`). When an agent uses `output_type=BaseModel` and its instructions mandate strict JSON output, the judge responds in the wrong shape, the closure gate raises `brain.closure_gate.invalid_structured_output`, and `brain.fail_closed.judge_invalid_output` (`evaluator.py:614`, `retry.py:665`, `finalization.py:153`) discards a completed, valid user-facing reply and replaces it with a fail-closed notice.

**Recommendation:** scope `override_system_prompt` to user-facing `act` and answer-generation turns only. Internal phases such as `purpose="judge"` and reflection should keep their own system prompt and never inherit user output-format mandates. In the meantime, Minion X-Ray keeps `Agent(instructions=...)` limited to role and workflow and places the JSON schema requirement in the user prompt.

## 4. Developer Experience and Cross-Platform (Windows) Polish

- **Enrich `TurnChunk(kind="approval")` with optional structured `args`.** Approval chunks currently carry `consent_preview` (and sometimes `risk_summary`) but not structured arguments (`turn_handle.py:161-171`), forcing consumers to render risk text parsed from a preview string. Adding an optional `args` field alongside `consent_preview` is backwards compatible and makes rich approval UIs straightforward.
- **Clarify `tool_inventory_report()` shape and runtime isolation.** Document that `tool_inventory_report()` returns `list[dict]` (each with `name`, `description`, `parameters`, `enabled`) while `runtime_posture()` returns a `dict`, and highlight that `from_config_path(..., home_root, data_root)` must receive both keywords explicitly (see `openminion/api/core/bootstrap.py:199-214`) to avoid silently non-isolated paths.
- **Make `APIRuntime.close()` lifecycle explicit, especially on Windows.** Document context-manager usage and closing runtime state databases in `finally`. On Windows, unclosed runtime or SQLite handles lock temporary directories (`PermissionError`, WinError 32) during cleanup; a short section in the runtime docs would save every desktop-tool builder a debugging cycle.
- **Scale or inherit turn timeouts.** The default 90-second turn timeout (`agent.py:423-429`) is easily exceeded by a parent agent delegating to multiple subagents (`handoff.py:258,294`). Document subagent budget inheritance clearly, raise the default for handoff-bearing agents, or surface elapsed time in timeout errors.
- **Add optional mock tool-call triggers to `EchoProvider`.** `EchoProvider.complete()` always returns `ProviderAdapterResult(tool_calls=[])`, so offline tool loops are impossible without a mock HTTP server. A configurable scripted tool call mode would make offline SDK tests first-class.
- **Coding-loop continuation placeholder.** Treat `"[act:coding] continuing autonomous implementation."` (`terminal_results.py:56`) as an explicit status chunk kind or flag so hosts do not need string matching to distinguish placeholders from final answers.

## 5. How Minion X-Ray Helps Cortensor and OpenMinion Builders

OpenMinion and Cortensor builders debugging an agent loop face three opaque questions: where did the tokens go, why did the prompt cache stop hitting, and which capability or permission step stalled the turn? Minion X-Ray answers them without changing how agents connect to providers:

- **Zero manual URL editing.** The runtime config bridge writes an isolated per-run `agents.json` pointing `providers.<name>.base_url` at `/proxy/{preset}/{run_id}/...`. Builders do not edit provider URLs or trust a system-wide MITM root CA, and requests are redacted before local SQLite persistence.
- **Dual-surface visibility.** The Workbench shows live turns, approvals, cancellation, and runtime diagnostics; the X-Ray profiler shows per-call context composition, cache hit trends, char-level cache-bust diffs, and four deterministic findings (`BLOAT_TOOL_OUTPUT`, `CACHE_BUST`, `LOOP_THRASHING`, `DEAD_WEIGHT_CONTEXT`).
- **AI Doctor that closes the loop.** Using the declarative SDK (`Agent`, `@tool`, `subagent`, `Handoff`, `output_type=DiagnosisReport`), the Doctor delegates cache and tool audits, then proposes prioritized fixes and, with approval, exports an optimization patch.
- **Cortensor support is built in.** The `cortensor` preset targets a local Cortensor-compatible endpoint (`http://127.0.0.1:8080/api/v2/completions`, default model `gpt-oss-20b`, free pricing tier) alongside OpenAI, Anthropic, DeepSeek, OpenCode Go, Groq, Ollama, and Custom presets. `minion-xray wrap --preset cortensor -- <command>` and `minion-xray diagnose <run_id>` bring the same measurements to external CLIs and stored runs.

The broader lesson for maintainers: prompt caching is a first-class correctness property of an agent runtime, not just a provider optimization. A frozen, deterministic prefix and composable read-only delegation would turn OpenMinion's clean architecture into measurably cheaper and simpler agent workflows.
