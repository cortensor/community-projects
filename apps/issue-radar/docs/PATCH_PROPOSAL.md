# Patch proposal — do not drop a turn's tool calls for a bad optional `task_update`

**Target:** `openminion/modules/brain/loop/context/task_entry.py::apply_entry_task_context`
(0.1.22 / 0.1.24 / 0.1.25 — same `except ValueError` branch)
**Upstream report:** #719 (open) describes the same first-turn failure; #895 is the
neighbouring "canned clarify replaces the turn's tool calls" case.
**Status:** prepared locally, **not submitted**. The hackathon asks the team to
acknowledge a report before a fix PR, and this one overlaps #719, so it should only go
up with the user's approval and against the existing issue.

## What we measured first (and got wrong in an earlier draft)

Our first reading of this was "`@tool`'s `extra="forbid"` rejects the injected
`task_update`, so the tool never runs". Three measurements show that is **not** what
happens in a real turn on 0.1.22, 0.1.24 or 0.1.25:

| Facet | Result |
|---|---|
| `tool_args_model.model_validate({... "task_update": {...}})` | `ValidationError` (true, but it is a unit-level call) |
| a real turn whose tool call carries a **valid** `task_update` | the tool runs (the runtime repairs the payload before dispatch) |
| a tool that **declares** `task_update` | the whole turn is refused: *The selected tool uses the reserved entry argument task_update…* |

So a schema-level patch in `tools/decorator.py` is **not needed** — the runtime already
strips runtime-owned keys. What is left is the defect below.

## The defect

In `apply_entry_task_context`, resolving the model's `task_update` raises `ValueError`
when the update is incomplete (`operation: start` with no resolved `objective`) or when
its `user_quote` does not match the latest user message. The handler then:

1. sets `state.task_context_needs_update = True`,
2. logs `brain.task_context.rejected`, and
3. **returns a `RespondDecision` that replaces the whole turn** with
   “I could not safely update the task conditions…” — every tool call in the response
   is discarded, including a perfectly valid one.

The model cannot see which quote or field the validator wanted, so this repeats on the
next turn or turns into a loop. Measured with three variants of the same scripted turn
(omitted → tool ran, valid → tool ran, invalid → dropped), on all three releases.

## Proposed change (small, behaviourally visible — discuss first)

Execute the tool calls and treat an invalid *optional* update as a warning attached to
the run, instead of replacing the response. Sketch:

```python
    except ValueError:
        state.task_context_needs_update = True
        logger.emit(
            "brain.task_context.rejected",
            {"reason": "invalid_or_missing_update", "deferred": True},
            trace_id=state.trace_id,
            status="warning",
        )
        return None  # keep the turn's tool calls; the task revision simply does not advance
```

The trade-off is real: the task revision would no longer match what the tool did. A
safer variant is to keep the drop for `operation: replace`, and defer only for the
common case the model volunteers implicitly (`start` without `objective`). We would
rather hear which of the two the maintainers want before sending a PR.

## A second, smaller proposal (undiscoverable refusal)

`entry_task_tool_specs` raises when a tool's schema already contains `task_update`, and
the whole turn becomes a text answer. A tool author cannot discover this from the docs,
and the error names no tool. Dropping the property from the generated schema with a
warning would degrade gracefully; refusing the request does not.

## Evidence in this repository

- `probes/run_probes.py` → P07 (three facets, one run) and P10 (omitted / valid /
  invalid, three turns).
- `evidence/probes/versions/{0.1.22,0.1.24,0.1.25}/` — the same verdicts, with the
  version recorded next to them.
- `evidence/review/measure_variants.py` re-runs the variant table (and the P02/P03 and P08 measurements) in one command, offline.

## What we are not claiming

- Not a security issue.
- Not original: #719 already covers the first-turn form; #895 covers the neighbouring
  discard. Any PR should reference them rather than open another issue.
