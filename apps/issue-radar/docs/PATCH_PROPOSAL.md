# Patch proposal — let tools ignore runtime control arguments

**Target:** `openminion/tools/decorator.py` (openminion 0.1.22)
**Related:** `docs/WHAT_WE_LEARNED.md` §1, probes P07 and P10
**Status:** prepared locally, **not submitted**. The hackathon asks for the team to
acknowledge a report before a fix PR; the issue and PR will be opened once that
acknowledgement comes.

## Problem

The brain injects a reserved `task_update` property into every entry tool schema and
tells the model to include it. `@tool` builds its arguments model with
`extra="forbid"`, so the call fails validation before the handler. Declaring the
argument is refused as reserved, and an *invalid* `task_update` makes the runtime
discard the call with “I could not safely update the task conditions”.

## Minimal fix (argument tolerance)

```diff
--- a/openminion/tools/decorator.py
+++ b/openminion/tools/decorator.py
@@ -176,6 +176,9 @@
 def _decorate(
@@
 ) -> Callable[..., Any]:
     from openminion.modules.tool.exposure import ToolExposureProfile
     from openminion.modules.tool.framework import ToolDecl, ToolFamilySpec
 
+    # Arguments owned by the runtime, not by the tool's own contract. The brain
+    # injects task_update into entry tool schemas and validates it itself.
+    runtime_control_args = frozenset({"task_update", "task_id"})
+
     resolved_name = (name or func.__name__).strip()
@@
     def _handler(
         args: BaseModel | Mapping[str, Any],
         context: Any = None,
     ) -> Any:
         del context
+        raw = args.model_dump() if isinstance(args, BaseModel) else dict(args)
+        raw = {
+            key: value
+            for key, value in raw.items()
+            if key not in runtime_control_args
+        }
         validated = (
             args
             if isinstance(args, args_model)
-            else validate_args(
-                args.model_dump() if isinstance(args, BaseModel) else dict(args)
-            )
+            else validate_args(raw)
         )
```

This matches behaviour the codebase already has on the command path:
`brain/tools/executor/arguments.py::sanitize_tool_command_args` strips keys that are
not in the tool's schema before validation.

## Test to add

```python
def test_tool_ignores_runtime_control_arguments() -> None:
    @tool(name="echo_value", min_scope="READ_ONLY", idempotent=True)
    def echo_value(value: str) -> str:
        return value

    result = echo_value.tool_decl.handler(
        {"value": "ok", "task_update": {"operation": "start"}}
    )
    assert result == "ok"
```

## Secondary fix (do not discard a call for a bad optional update)

In `brain/loop/context/task_entry.py`, a `task_update` that fails validation currently
ends the turn with a clarification message before the tool runs. A safer order is:
execute the tool, then report the task-update problem as a separate warning. That is
a larger behavioural change and should be discussed with the maintainers; the
argument-tolerance patch above is enough to unblock custom tools.

## Evidence in this repository

- `probes/run_probes.py` P07: `@tool` rejects `task_update`; `permissive_tool`
  accepts the call after stripping it.
- `probes/run_probes.py` P10: omitted → stored, valid → stored, invalid → discarded.
- `evidence/requests/req-003.resp.json`: a real model call with `task_update` and an
  empty store as the result.
