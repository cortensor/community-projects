# Draft bug report for OpenMinion/openminion (not filed yet)

Checked 2026-12-12: no open or closed issue or PR in OpenMinion/openminion matches this (searched
"identical successful tool batch", "repeated identical tool", "dedup tool calls"). The nearest is #1043,
which is about closure evidence for custom mutating tools, not about the duplicate-batch guard.

**Title:** Duplicate-batch guard suppresses a read tool re-run after a custom mutating @tool succeeds, so the agent never sees the verification result

**Version:** openminion 0.1.26 (PyPI), Python 3.13, Linux. OpenAI-compatible endpoint (scripted, so the run is deterministic).

**What happens**
An SDK agent has two custom tools: a read-only check (`@tool(min_scope="READ_ONLY")`, here
`run_testbench(purpose)`) and a write tool that needs confirmation (default `@tool`, here
`propose_patch`). The natural loop is check, write, check again with the same arguments.

The second check is never run. The duplicate-batch guard sees the same tool name and arguments as an
earlier successful batch, skips it, injects "You have repeated an identical successful tool batch. Do
not call more tools ...", and forces a final answer. The write had actually fixed the problem (re-running
the check outside the agent gives PASS), but the agent only ever saw the first FAIL and reported
`not_fixed`.

**Measured (probe P03 in the SimFix Minion repo, `probes/run_probes.py`)**

| | value |
|---|---|
| `run_testbench` calls the model asked for | 2 |
| `run_testbench` calls executed | 1 |
| guard message in the next request | yes |
| state after the run (harness re-ran the check itself) | fixed |
| agent's own report | not_fixed |

**Cause (read from the 0.1.26 source, not patched or run here)**
`_track_successful_mutating_file_progress` in
`modules/brain/loop/tools/postprocess/loop.py` resets the duplicate-batch memory
(`_reset_duplicate_batch_tracking`) only when `_has_successful_mutating_file_tool_result` is true, and
that function only counts the built-in names in `_MUTATING_FILE_TOOLS`
(`file.write`, `file.edit`, `code.patch`, `model.file_write`, `model.file_edit`). A successful custom
`@tool` that changes state, even one the policy treated as a write and the user approved, does not
reset it, so the next identical read is treated as a repeat.

Our read tool is declared `idempotent=True`. The guard code under `modules/brain/loop/tools/` never
reads that flag, so we expect the same result without it, but we did not run that variant.

**Expected**
After a successful state-changing tool call, an identical read is a new observation and runs.

**Possible fix (direction only, untested)**
Count a successful call to any tool whose policy scope is above READ_ONLY (or that needed a
confirmation in this turn) as a mutation for the reset, not only the five built-in file tools.

**Workaround we use**
Give state-dependent read tools a required argument that changes per call (SimFix passes
`purpose="verify after patch 1"`), so the arguments differ.

**Reproduce**
`python probes/run_probes.py` in the SimFix Minion repository runs P03 against the real 0.1.26 runtime
with a scripted OpenAI-compatible endpoint (no key needed); the result is in `probes/probe_results.json`.
