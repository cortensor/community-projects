# Patch proposal — do not drop a turn's tool calls for a bad optional `task_update`

**Target:** `openminion/modules/brain/loop/context/task_entry.py::apply_entry_task_context`
(0.1.22 / 0.1.24 / 0.1.25 / 0.1.26 / 0.1.27 — same `except ValueError` branch)
**Upstream report:** #719 (open) describes the same first-turn failure; #895 is the
neighbouring "canned clarify replaces the turn's tool calls" case.
**Status:** prepared locally, **not submitted**. The hackathon asks the team to
acknowledge a report before a fix PR, and this one overlaps #719, so it should only go
up with the user's approval and against the existing issue.

## What we measured first (and got wrong in an earlier draft)

Our first reading of this was "`@tool`'s `extra="forbid"` rejects the injected
`task_update`, so the tool never runs". Three measurements show that is **not** what
happens in a real turn on 0.1.22, 0.1.24, 0.1.25, 0.1.26 or 0.1.27:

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

## The question to settle before any patch

The defect is clear; the fix is not, because two invariants pull in opposite directions:

1. **A turn's tool calls should not be discarded for an optional field the model volunteered.**
2. **A tool must not run while the task revision is out of date**, or the work it does is
   attributed to the wrong objective.

An unconditional `return None` (execute the tools, let the revision lag) satisfies the first and
breaks the second. Dropping the turn satisfies the second and breaks the first. Which is right
depends on cases we have not measured, so this proposal is a question with a matrix rather than a
patch. Each row below is a case the fix must answer; measured rows cite the evidence, unmeasured
rows are marked as such.

| # | Turn shape | Task state | Expected (arguable) | Measured? |
|---|---|---|---|---|
| 1 | one tool call, `task_update` omitted | no task context | tool runs, no task revision | **yes** — runs |
| 2 | one tool call, `task_update` valid (`start` + objective + quote) | no task context | tool runs, revision created | **yes** — runs |
| 3 | one tool call, `task_update: {operation: start}` with no `objective` | no task context | tool runs? or refuse and ask? | **yes** — turn is replaced, tool dropped |
| 4 | one tool call, `task_update.user_quote` does not match the latest message | existing context | refuse the turn, but say which field failed | **yes** — turn replaced, no field detail |
| 5 | one tool call, `operation: replace` with a partial payload | existing context | refuse; a replace that cannot be applied is not optional | **no** |
| 6 | several tool calls, one invalid update | any | refuse or run? this is where "discard the turn" costs the most work | **no** |
| 7 | a retry after a case-3 refusal (`task_context_needs_update` set) | no task context | the retry must not loop on the same message | **no** |

What we would send as a PR, once rows 5–7 are measured:

- **Rows 1–2 stay as they are.**
- **Row 3 and row 4:** keep the refusal, but return a structured error that names the failing
  field (`missing: objective`, `quote does not match message #n`) so the next turn can repair it
  in one step instead of guessing.
- **Row 6:** execute the tool calls only if the batch is read-only (`min_scope=READ_ONLY`), and
  refuse when any call writes; that splits the two invariants by consequence instead of picking
  one for every turn.
- **Row 7:** clear `task_context_needs_update` when the model's next message carries no
  `task_update`, so a refusal cannot become a permanent loop.

That is a narrower change than the earlier draft in this file, which proposed an unconditional
`return None`. We are not sending it as a patch until rows 5–7 are measured, and the hackathon
rules ask the team to acknowledge a report before a fix PR, so the right first step is the
acknowledgement on #719, not code.

## A second, smaller proposal (undiscoverable refusal)

`entry_task_tool_specs` raises when a tool's schema already contains `task_update`, and
the whole turn becomes a text answer. A tool author cannot discover this from the docs,
and the error names no tool. Dropping the property from the generated schema with a
warning would degrade gracefully; refusing the request does not.

## Evidence in this repository

- `probes/run_probes.py` → P07 (three facets, one run) and P10 (omitted / valid /
  invalid, three turns).
- `evidence/probes/versions/{0.1.22,0.1.24,0.1.25,0.1.26,0.1.27}/` — the same verdicts, with the
  version recorded next to them.
- `evidence/review/measure_variants.py` re-runs the variant table (and the P02/P03 and P08 measurements) in one command, offline.

## What we are not claiming

- Not a security issue.
- Not original: #719 already covers the first-turn form; #895 covers the neighbouring
  discard. Any PR should reference them rather than open another issue.
