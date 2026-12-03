# What We Learned — Actionable Engineering Feedback for OpenMinion `0.1.25` & Cortensor

Building **Cortensor OpenMinion Verifier** directly against OpenMinion `0.1.25`'s codebase revealed both what OpenMinion already gets remarkably right and **7 concrete, high-impact fixes** that will dramatically improve reliability for developers building decentralized Cortensor agents.

---

## What Worked Great (Keep Investing Here)

1. **Clear Runtime vs Application State Boundary**: `docs/building-agentic-applications.md` and `API_COMPATIBILITY.md` are unusually honest and well-scoped for a `0.1.x` alpha. Separating business IDs from OpenMinion `session_id` / `trace_id` / `run_id` made deterministic trace replay effortless.
2. **Declarative `@tool(min_scope="READ_ONLY", idempotent=True)`**: Letting read-only verification tools bypass approval friction while automatically gating write/handoff tools via `approval_callback` is the exact right security model for autonomous agents.
3. **First-Class Cortensor Awareness**: Having native `cortensor-portal` and `cortensor-router` presets plus dedicated `EMPTY_URN_CONTENT` / `EMPTY_PAYLOAD` / `MALFORMED_PAYLOAD` error codes shows real operational empathy for decentralized inference quirks.

---

## 7 Concrete Bugs & Actionable SDK Recommendations

### Finding 1 (Confirmed Bug — High Impact): `/v1/chat/completions` Misclassified as `cortensor_completion`
- **Where**: `src/openminion/modules/llm/providers/cortensor/adapter.py#L818-L825`
- **Minimal Repro**:
  ```python
  # With api_mode="auto" and CORTENSOR_API_URL="https://api.cortensor.app/v1/chat/completions":
  # urlparse(base_url).path.lower().endswith("/completions") -> True!
  # Routes to _complete_via_completion_mode() -> fails with:
  # LLMCtlError("INVALID_ARGUMENT", "cortensor completion mode requires at least one valid session id")
  ```
- **Proposed Fix**:
  ```python
  path = urlparse(base_url).path.strip().lower().rstrip("/")
  if path.endswith("/chat/completions"):
      return "openai_chat"
  if path.endswith("/completions"):
      return "cortensor_completion"
  return "openai_chat"
  ```

### Finding 2 (Confirmed Gap — High Impact for PoI): `CORTENSOR_SESSION_PARALLEL_REQUESTS` Is Parsed but Unused
- **Where**: `src/openminion/modules/llm/providers/cortensor/config.py#L30-L79` vs `adapter.py#L314-L355`
- **Impact**: Developers configuring `CORTENSOR_SESSION_IDS=101,102,103,104,105` and `CORTENSOR_SESSION_PARALLEL_REQUESTS=5` expect concurrent fan-out (or hedged multi-session execution). Instead, `_complete_via_completion_mode()` runs a sequential `for session_id in candidates:` loop.
- **Actionable Recommendation**:
  1. Support a `fanout_mode` (`"hedged_first"` for latency resilience vs `"quorum_all"` returning all `N` completions for Proof-of-Inference verification) backed by `ThreadPoolExecutor(max_workers=session_parallel_requests)`.
  2. Expose per-node `session_id`, `latency_ms`, and `urn_fetch_attempts` in `LLMResponse.telemetry` so agents can score miner reliability directly.

### Finding 3 (Confirmed Bug — Medium Impact): `CortensorProvider.healthcheck()` Is a Hardcoded Stub
- **Where**: `src/openminion/modules/llm/providers/cortensor/adapter.py#L913-L915`
  ```python
  def healthcheck(self, config: dict[str, Any]) -> dict[str, Any]:
      del config
      return {"ok": True, "provider": self.name}
  ```
- **Impact**: `openminion doctor` and operator readiness checks report `ok: True` even when `CORTENSOR_API_KEY` is missing, `session_ids` is empty in router completion mode, or the local router (`127.0.0.1:8080`) is unreachable.
- **Proposed Fix**: Validate resolved URL/mode/session/credential invariants locally and issue a fast `GET /health` (or `GET /v1/models` on Portal) with a 5-second timeout, returning structured `issues: list[str]` and `latency_ms`.

### Finding 4 (Rough Edge — Medium Impact): Unconditional `4096` `max_tokens` Floor Hurts Verification Latency
- **Where**: `src/openminion/modules/llm/providers/cortensor/adapter.py#L648-L674`
- **Impact**: `return max(resolved, min_tokens)` with `_DEFAULT_MAX_TOKENS_FLOOR = 4096` silently overrides explicit small budgets (e.g., `max_output_tokens=256` or `512` for structured JSON classification probes). On decentralized Cortensor miners, oversized `max_tokens` increases scheduler reservation and precommit timeout exposure.
- **Proposed Fix**: Apply `_DEFAULT_MAX_TOKENS_FLOOR` only when neither `request.max_output_tokens` nor `config["max_tokens"]` was explicitly set by the caller.

### Finding 5 (Rough Edge — Medium Impact): `task_id` Triggers False-Positive `EMPTY_URN_CONTENT` Retries & Premature Fallback
- **Where**: `src/openminion/modules/llm/providers/cortensor/response_payloads.py#L91-L97` and `adapter.py#L160-L181`
- **Impact**: Checking `"task_id" in str(response_payload).lower()` marks ordinary empty responses that carry a router `task_id` as pending off-chain URNs (`EMPTY_URN_CONTENT`), causing 6 unnecessary polling attempts. Meanwhile, in `adapter.py#L166`, `cortensor_completion` on `auto` immediately falls back to `/chat/completions` on the first empty result instead of retrying with backoff.
- **Proposed Fix**: Require an explicit `"urn:"` prefix or pending `status` field (`queued`/`pending`/`processing`) for `EMPTY_URN_CONTENT`, and retry `cortensor_completion` with jittered backoff before attempting cross-mode fallback.

### Finding 6 (Rough Edge — Medium Impact): `Handoff` Tool Does Not Propagate Cancellation, Deadline, or Approval Callback
- **Where**: `src/openminion/api/handoff.py#L168-L181`
- **Impact**: `build_delegate_tool()` invokes `handoff.target.run(message)` with zero runtime context forwarded. If the parent coordinator hits a deadline or `cancel_event.set()`, the delegated child turn continues running against the provider; and if the child requires tool approval, it pauses instead of delegating to the parent's `approval_callback`.
- **Proposed Fix**: Pass remaining deadline (`timeout_seconds`), `cancel_event`, and optional `approval_callback` from `_runtime_ctx` into `handoff.target.run(...)`.

### Finding 7 (DX & Packaging — High Impact for Adoption): Split Headless SDK Extra & Fix Multi-JSON Extraction
- **Where**: `pyproject.toml#L10-L49`, `src/openminion/api/agent.py#L443-L456`, `setup_catalog.py#L129-L153`
- **Recommendations**:
  1. **Lightweight headless install**: Make TUI/desktop dependencies (`prompt-toolkit`, `Pillow`, `send2trash`, `rich`) optional (`openminion[cli]`) so server-side & Docker verification agents can install a lean `openminion` core (`httpx`, `pydantic`, `aiosqlite`).
  2. **Multi-JSON recovery in `_extract_json_object()`**: Iterate over *all* decodable JSON objects in `text` (trying the last valid object if the first fails Pydantic validation) so 20B models that cite an example JSON object before their final answer don't fail `AgentOutputValidationError`.
  3. **Align Cortensor presets**: Standardize the default recommended model identifier and default timeout between `cortensor-portal` (`oss-20b`, `480s`) and `cortensor-router` (`gpt-oss-20b`, `None`).

---

## Summary Takeaway

OpenMinion `0.1.25` has an unusually clean architectural foundation for agentic applications (`Agent`, `@tool`, `APIRuntime`, `SubagentRunContext`, `openminion.turn-stream.v1`). Fixing the 3 confirmed `CortensorProvider` bugs (URL mode classifier, parallel session fan-out, real healthcheck) and tightening the 4 rough edges above will make OpenMinion the standout Python runtime for verifiable, multi-node Cortensor AI applications.
