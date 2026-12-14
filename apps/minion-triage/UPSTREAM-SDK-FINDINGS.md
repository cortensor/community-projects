# Upstream OpenMinion 0.1.24 SDK Findings & Proposed Fix PRs

**Environment & Version Audited**
- Package: `openminion==0.1.24` (PyPI wheel + source commit `9204d66` on `OpenMinion/openminion` `main`)
- Runtime: Python 3.12.10 on Windows 11 (x64)
- Verification Suite: [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py) — all 4 findings are deterministically reproduced against the unmodified installed `openminion==0.1.24` package.

> Per Cortensor Hackathon #5 rules, each finding below includes: affected file/lines, minimal reproduction, expected vs. actual behavior, impact, and a clean unified patch diff ready to submit as an upstream GitHub issue + fix PR once maintainers confirm scope.

---

## Finding #1 — `subagent()` silently drops `parent.agent_id` (breaks multi-profile / Cortensor Portal apps & official `delegation.py` example)

- **Location:** `src/openminion/api/handoff.py:250-321` (also affects `examples/sdk/delegation.py:13-21`)
- **Severity:** High (silent misrouting to wrong model/provider profile)
- **Upstream Status:** Filed as [`openminion/openminion` Issue `#949`](https://github.com/openminion/openminion/issues/949); addressed in [`PR #972`](https://github.com/openminion/openminion/pull/972) using direct `parent.agent_id` access (`Refs #949`).

### Root Cause
`subagent(parent, ...)` accepts `instructions`, `model`, `tools`, `output_type`, `name`, `timeout_seconds`, `deadline_iso`, and `memory`, and builds the child agent via:

```python
child: Agent[Any, Any] = Agent(
    instructions=instructions,
    output_type=output_type,
    runtime=runtime,
    model=model,
    tools=tools,
    name=name,
    delegated_memory_request=memory,
)
```

It neither accepts an optional `agent_id` parameter nor inherits `parent.agent_id`. Consequently, `child.agent_id` is always `None`, and `child._build_payload()` omits `"agent_id"`, silently routing every child turn to the runtime's default agent instead of the parent's configured profile (for example `triage-cortensor-portal` or `--agent reviewer`). Even OpenMinion's own `examples/sdk/delegation.py --agent custom --mode subagent` silently ignores `--agent` inside `reviewer.run(prompt)`.

### Minimal Reproduction
See `test_finding_1_subagent_drops_parent_agent_id` in [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py):

```python
parent = Agent(name="coordinator", agent_id="triage-cortensor-portal", runtime=runtime)
child = subagent(parent, name="repro_planner", instructions="Plan repro steps.")
assert child.agent_id is None  # BUG: expected "triage-cortensor-portal"
child.run("Inspect issue #418")
assert "agent_id" not in runtime.last_payload  # BUG: silently routed to default profile
```

### Expected vs. Actual Behavior
- **Expected:** `child` inherits `parent.agent_id` by default (with an optional `agent_id: str | None = None` override parameter on `subagent()`).
- **Actual:** `child.agent_id` is `None`; `agent_id` is omitted from the turn payload.

### Proposed Patch Diff
```diff
--- a/src/openminion/api/handoff.py
+++ b/src/openminion/api/handoff.py
@@ -251,6 +251,7 @@ def subagent(
     parent: "Agent[Any, Any]",
     *,
     instructions: str | None = None,
+    agent_id: str | None = None,
     model: str | None = None,
     tools: list["ToolInput"] | None = None,
     output_type: type | None = None,
@@ -296,11 +297,13 @@ def subagent(
     parent_id = str(getattr(parent, "name", "") or "parent").strip() or "parent"
     child_id = str(name or "subagent").strip() or "subagent"
     context_id = f"subagent-{uuid4().hex[:12]}"
+    resolved_agent_id = parent.agent_id if agent_id is None else agent_id
     child: Agent[Any, Any] = Agent(
         instructions=instructions,
         output_type=output_type,
         runtime=runtime,
+        agent_id=resolved_agent_id,
         model=model,
         tools=tools,
         name=name,
```

---

## Finding #2 — `Agent._coerce_output()` fails on valid structured JSON whenever earlier prose contains any `{...}` object

- **Location:** `src/openminion/api/agent.py:253-278` and `443-456`
- **Severity:** Medium-High (frequent false-positive `AgentOutputValidationError` on code/triage agents)

### Root Cause
`API_COMPATIBILITY.md` promises: *"during `0.1.x`, one schema-valid JSON object wrapped in provider prose remains accepted for compatibility."* However, `_extract_json_object(text)` stops at the **first** decodable `{...}` dict in `text`, and `_coerce_output()` only validates that single candidate.

In coding, debugging, or issue-triage workflows, models routinely mention an inline dict/JSON config in prose before the final structured answer:
```text
Reproduced with config {"debug": true}.

```json
{"severity": "P1-High", "area": "billing"}
```
```
`_extract_json_object()` returns `{"debug": true}`, Pydantic fails validation against `output_type`, and `_coerce_output()` raises `AgentOutputValidationError` without inspecting the schema-valid JSON object immediately after it.

### Minimal Reproduction
See `test_finding_2_structured_output_fails_when_prose_contains_earlier_json_object` in [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py).

### Expected vs. Actual Behavior
- **Expected:** `_coerce_output()` scans decodable JSON objects in the response (preferring exact JSON first, then checking each top-level decodable `{...}` candidate) and succeeds when a unique schema-valid object matches `output_type`.
- **Actual:** Stops on the first `{...}` (`{"debug": true}`) and raises `AgentOutputValidationError`.

### Proposed Patch Diff
```diff
--- a/src/openminion/api/agent.py
+++ b/src/openminion/api/agent.py
@@ -260,16 +260,15 @@ class Agent(Generic[InputT, OutputT]):
                 return cast(OutputT, self.output_type.model_validate_json(text))
             except ValidationError as exc:
                 error = exc
-                # Some providers wrap JSON answers in prose; recover the first
-                # balanced object before failing validation.
-                stripped = _extract_json_object(text)
-                if stripped:
+                # Some providers wrap JSON answers in prose (and may quote an
+                # earlier dict snippet); try each decodable JSON object span.
+                for candidate in _iter_json_objects(text):
                     try:
                         return cast(
                             OutputT,
-                            self.output_type.model_validate_json(stripped),
+                            self.output_type.model_validate_json(candidate),
                         )
                     except ValidationError as recovered_exc:
                         error = recovered_exc
                 raise AgentOutputValidationError(
                     f"Reply did not validate against {self.output_type.__name__}: {error}",
@@ -440,14 +439,23 @@ class Agent(Generic[InputT, OutputT]):
         self.close()
 
 
-def _extract_json_object(text: str) -> str | None:
-    """Return the first decodable JSON object span from ``text``."""
+def _iter_json_objects(text: str) -> list[str]:
+    """Return all top-level decodable JSON object spans from ``text``."""
 
     decoder = json.JSONDecoder()
-    for start, character in enumerate(text):
-        if character != "{":
+    spans: list[str] = []
+    index = 0
+    while index < len(text):
+        if text[index] != "{":
+            index += 1
             continue
         try:
-            value, end = decoder.raw_decode(text[start:])
+            value, end = decoder.raw_decode(text[index:])
         except json.JSONDecodeError:
+            index += 1
             continue
         if isinstance(value, dict):
-            return text[start : start + end]
-    return None
+            spans.append(text[index : index + end])
+            index += end
+        else:
+            index += 1
+    return spans
+
+
+def _extract_json_object(text: str) -> str | None:
+    """Return the first decodable JSON object span from ``text``."""
+    spans = _iter_json_objects(text)
+    return spans[0] if spans else None
```

---

## Finding #3 — `execute_tool_spec_call()` strips explicit `None` arguments via `model_dump(exclude_none=True)`, silently reverting them to non-`None` defaults

- **Location:** `src/openminion/modules/tool/runtime/registry_toolspec.py:98-99`
- **Severity:** Medium (silent data corruption for optional tool arguments with non-`None` defaults)

### Root Cause
In `_validated_tool_arguments()`:
```python
parsed = validation.structured_payload
if hasattr(parsed, "model_dump"):
    return parsed.model_dump(exclude_none=True)
```
When a `@tool` function declares a nullable parameter with a non-`None` default—for example `def search_issues(query: str, max_results: int | None = 10)`—and a model or caller explicitly passes `{"query": "timeout", "max_results": None}` (meaning "unlimited / unset"):
1. `_validated_tool_arguments` validates into `parsed` (`parsed.max_results is None`), then dumps with `exclude_none=True`, **deleting** `"max_results"` from the dictionary!
2. `@tool`'s `_handler` (`src/openminion/tools/decorator.py:222`) receives `{"query": "timeout"}` and re-validates through `args_model`, which silently re-applies the default `max_results=10` instead of `None`!

### Minimal Reproduction
See `test_finding_3_execute_tool_spec_call_clobbers_explicit_none_arg_to_non_none_default` in [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py):

```python
@tool(min_scope="READ_ONLY", idempotent=True)
def search_issues(query: str, max_results: int | None = 10) -> dict[str, Any]:
    return {"ok": True, "max_results": max_results}

# Caller explicitly passes max_results=None -> tool receives 10!
```

### Expected vs. Actual Behavior
- **Expected:** Explicit `None` fields passed by the caller (`model_fields_set`) are preserved through `_validated_tool_arguments()`.
- **Actual:** `exclude_none=True` deletes every `None` field unconditionally, so downstream re-validation silently restores non-`None` defaults.

### Proposed Patch Diff
```diff
--- a/src/openminion/modules/tool/runtime/registry_toolspec.py
+++ b/src/openminion/modules/tool/runtime/registry_toolspec.py
@@ -95,8 +95,12 @@ def _validated_tool_arguments(
                 },
             )
         parsed = validation.structured_payload
         if hasattr(parsed, "model_dump"):
-            return parsed.model_dump(exclude_none=True)
+            dumped = parsed.model_dump(exclude_none=True)
+            for field_name in getattr(parsed, "model_fields_set", ()):
+                if getattr(parsed, field_name, None) is None:
+                    dumped[field_name] = None
+            return dumped
         if isinstance(parsed, Mapping):
             return dict(parsed)
         return dict(arguments)
```

---

## Finding #4 — `Handoff` / `build_delegate_tool()` does not propagate parent `cancel_event`, remaining `timeout_seconds`, or `approval_callback`

- **Location:** `src/openminion/api/handoff.py:162-198`
- **Severity:** Medium (breaks deadline/cancellation propagation and nested approval UX across peer handoffs)

### Root Cause
In `build_delegate_tool(handoff: Handoff)`:
```python
def _handler_fn(message: str) -> dict[str, Any]:
    result = handoff.target.run(message)
```
and `_handler(arguments, _runtime_ctx=None)` ignores `_runtime_ctx` completely. Even though `API_COMPATIBILITY.md` states *"Turn cancellation propagates through nested worker calls"*, a `Handoff` target agent receives none of:
- the parent turn's `cancel_event`
- the parent turn's remaining `timeout_seconds`
- the parent turn's `approval_callback` (meaning a peer agent owning a `WRITE_SAFE` tool cannot forward its confirmation prompt to the coordinator's `approval_callback`, pausing the inner turn instead of consulting the operator!).

### Minimal Reproduction
See `test_finding_4_handoff_delegate_tool_does_not_forward_cancel_timeout_or_approval` in [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py).

### Expected vs. Actual Behavior
- **Expected:** `build_delegate_tool()` propagates active turn controls (`cancel_event`, remaining `timeout_seconds`, and `approval_callback`) from the parent run scope (via a `contextvars.ContextVar` entered in `Agent._run_once()`) into `handoff.target.run(...)`.
- **Actual:** `handoff.target.run(message)` runs with no timeout, no cancellation event, and no approval callback.

### Proposed Patch Diff
```diff
--- a/src/openminion/api/handoff.py
+++ b/src/openminion/api/handoff.py
@@ -3,6 +3,7 @@
 from dataclasses import dataclass
+from contextvars import ContextVar
 from datetime import datetime, timedelta, timezone
 from math import ceil
 from typing import TYPE_CHECKING, Any
@@ -20,6 +21,8 @@ if TYPE_CHECKING:  # pragma: no cover
     from openminion.api.agent import Agent, ToolInput
 
+_ACTIVE_TURN_CONTROLS: ContextVar[dict[str, Any] | None] = ContextVar(
+    "openminion_active_turn_controls", default=None
+)
 
 @dataclass(frozen=True)
@@ -166,7 +169,14 @@ def build_delegate_tool(handoff: Handoff) -> ToolDecl:
     description = handoff.resolved_description()
 
     def _handler_fn(message: str) -> dict[str, Any]:
-        result = handoff.target.run(message)
+        controls = _ACTIVE_TURN_CONTROLS.get() or {}
+        run_kwargs: dict[str, Any] = {}
+        for key in ("timeout_seconds", "cancel_event", "approval_callback"):
+            if controls.get(key) is not None:
+                run_kwargs[key] = controls[key]
+        result = handoff.target.run(message, **run_kwargs)
         raw_output = result.output
```
*(Paired with setting `_ACTIVE_TURN_CONTROLS` inside a `try/finally` block in `Agent._run_once()` around `runtime.run_turn(...)`.)*

---

## How to Verify All 4 Findings Locally

```powershell
cd cortensor-minion
.\.venv\Scripts\pytest.exe tests\test_upstream_sdk_findings.py -v
```
