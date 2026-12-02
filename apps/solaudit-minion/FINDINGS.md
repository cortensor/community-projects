# OpenMinion 0.1.24 SDK Audit Findings & Upstream Fix PRs

**Environment**
- OpenMinion: `0.1.24` (installed via PyPI wheel) and verified against `openminion/openminion` `dev` (`f1e0e1d5`)
- OS / Python: Windows 11 (x86_64), Python 3.12.10, `pytest==9.2.0`
- Automated repro suite: `pytest tests/test_openminion_bugs.py -v` (all 5 reproduction proofs pass on unmodified `openminion==0.1.24`)

---

## Finding 1 — Upstream Issue [#917](https://github.com/openminion/openminion/issues/917) → Merge-Ready PR [#920](https://github.com/openminion/openminion/pull/920)

**Status:** Independently reproduced & assigned to `@ngominhtam1998` by `@wireindevice`. Merge-ready PR open against `openminion/openminion:dev`.

**Title:** `CortensorProvider` ignores `config["tool_call_strategy"]` in completion prompt, crashes with `AssertionError` on non-positive `empty_result_max_attempts`, and has unreachable `EMPTY_PAYLOAD` exhaustion diagnostics.

**Affected file:** `src/openminion/modules/llm/providers/cortensor/adapter.py`

### Root Causes
1. **Lines 292 & 619–625 (`_complete_via_completion_mode` / `_build_completion_prompt`):**
   `complete()` reads `tool_call_strategy = str(config.get("tool_call_strategy", "hybrid"))` and passes it to `_complete_via_completion_mode(..., tool_call_strategy=tool_call_strategy)`. Line 292 immediately discards it (`del tool_call_strategy`), and `_build_completion_prompt()` instead inspects `request.metadata.get("tool_call_strategy", "hybrid")`. Configuring `"tool_call_strategy": "native"` in Cortensor provider config still injects the `"Tool-calling contract:"` fallback JSON prompt into completion requests while `_parse_response_payload()` (fixed in PR `#862`) skips fallback parsing.
2. **Lines 84–87, 112, 198 (`complete`):**
   `empty_result_max_attempts = _as_int(config.get("empty_result_max_attempts"), self._DEFAULT_EMPTY_RESULT_MAX_ATTEMPTS)` does not enforce a positive integer (unlike `result_wait_attempts` and `session_retry_rounds`, which use `_resolve_positive_int`). Passing `empty_result_max_attempts: 0` (or negative) skips the `while attempt < empty_result_max_attempts:` loop completely and crashes with an unhandled **`AssertionError`** at `assert parsed is not None`.
3. **Lines 142–196 (`complete`):**
   When `api_mode == "openai_chat"` returns `EMPTY_PAYLOAD` / `EMPTY_URN_CONTENT` on every attempt, the final iteration fails `attempt < empty_result_max_attempts` and falls through to `raise`. Therefore lines 185–196 (which attach `trace_id` and `attempts` diagnostics) are **unreachable dead code**. Likewise, `empty_result_max_attempts=1` in `api_mode="auto"` skips the `cortensor_completion -> openai_chat` fallback.

### Minimal Reproduction
Run `pytest tests/test_openminion_bugs.py -k finding1 -v`:
- `test_finding1_cortensor_completion_ignores_config_tool_call_strategy`
- `test_finding1_cortensor_non_positive_empty_result_max_attempts_crashes_assertion_error`
- `test_finding1_cortensor_empty_exhaustion_omits_trace_id_and_attempts`

### Upstream Fix & Verification (`PR #920`)
- **PR:** https://github.com/openminion/openminion/pull/920
- Uses `_resolve_positive_int` for `empty_result_max_attempts`, `break`s cleanly into exhaustion diagnostics (`trace_id` / `attempts`) on `openai_chat` exhaustion (preserving `auto` completion-to-chat fallback even at `empty_result_max_attempts=1`), forwards `tool_call_strategy` cleanly through `_complete_via_completion_mode -> _build_completion_payload -> _build_completion_prompt`, and refactors helper logic so `CortensorProvider.complete` is **ratcheted from `169 → 153` LOC**.
- **Upstream test verification:** **`150 passed + 36 subtests`**, `0` failed.

---

## Finding 2 — Upstream Issue [#918](https://github.com/openminion/openminion/issues/918) → Merge-Ready PR [#919](https://github.com/openminion/openminion/pull/919)

**Status:** Independently reproduced & assigned to `@ngominhtam1998` by `@wireindevice`. Merge-ready PR open against `openminion/openminion:dev`.

**Title:** `Agent.__init__` accepts duplicate decorated `@tool` functions and `@tool`/`Handoff` name collisions, crashing later at `Agent.run()` with `ToolRuntimeError`.

**Affected file:** `src/openminion/api/agent.py` lines 93–138

### Root Cause
- When composing tool lists (e.g. `Agent(tools=[read_sol, read_sol])` or `COMMON_TOOLS + SPECIALIST_TOOLS`), `Agent.__init__` deduplicates `self.tools` (`if tool_name not in self.tools:`), but unconditionally appends `family_builder` to `self._tool_family_builders` on every occurrence.
- When two distinct `@tool` functions share the same `name`, or a `Handoff` resolved name collides with a decorated `@tool` name, `Agent.__init__` validates handoff uniqueness only against other handoffs (`_validate_unique_resolved_names(self.handoffs)`), silently accepting the collision until `Agent.run()` crashes inside `_register_tools_for_run()` with `ToolRuntimeError: Tool already registered: <name>`.

### Minimal Reproduction
Run `pytest tests/test_openminion_bugs.py -k finding2 -v`:
- `test_finding2_agent_accepts_duplicate_decorated_tools_then_crashes_on_run`
- `test_finding2_agent_accepts_handoff_colliding_with_decorated_tool_then_crashes_on_run`

### Upstream Fix & Verification (`PR #919`)
- **PR:** https://github.com/openminion/openminion/pull/919
- Deduplicates identical decorated `@tool` objects in `Agent.__init__`, raises an actionable `ValueError` on distinct `@tool`s declaring the same `name`, and raises `ValueError` if any `Handoff` resolved name collides with a decorated `@tool`.
- **Upstream test verification:** **`129 passed`**, `0` failed.

---

## Finding 3 — Private Security Advisory (`GHSA-jm47-pq7f-v8f9`)

- **Advisory ID:** `GHSA-jm47-pq7f-v8f9` (`PolicyCtl` grant expiry offset bypass)
- **Disclosure Hygiene:** Reported privately to the OpenMinion security team via GitHub Private Vulnerability Reporting under `openminion/openminion`'s `SECURITY.md`. Technical exploit details and reproduction payloads are intentionally omitted from this public file and from `tests/test_openminion_bugs.py` pending coordinated disclosure.
