# What We Learned

Measurements updated: 2026-12-13. See
[Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) for per-component results and run totals.

## Product feedback

1. **Risk lives in the declaration, and nothing checks it.** The default action
   policy trusts `min_scope="READ_ONLY"` completely. A one-word mistake turns a
   write into an unconfirmed action. A load-time check in the runtime (or an
   `openminion tools lint` command) that flags READ_ONLY tools calling
   `open(..., "w")`, `subprocess`, or HTTP writes would catch this class of bug
   for every builder.
2. **`tags=("read_only",)` looks like a declaration but is not.** The decorator
   docstring says so; a runtime warning when that tag is used without
   `min_scope` would make it visible where people actually look.
3. **Host processes need their own scope.** Running `git log` and running
   `pytest` are both "exec", but only one can change state. Today the choice is
   READ_ONLY (no confirmation) or a write class (always confirmed). A
   per-command allowlist on a tool, or a documented `EXEC_READ` pattern, would
   let builders express "read-only command" honestly.
4. **A fixture provider for tests.** `echo` cannot satisfy `output_type`, so
   structured agents cannot be wiring-tested offline. A built-in provider that
   replays responses from a JSON file would make agent tests deterministic.

## Measured on public OpenMinion projects

Static pass over 18 projects from the public cortensor/community-projects repository (aggregate results only; 74 tools discovered):

- 0 high findings after the false-positive fix below; 1 READ_ONLY tool runs
  `pytest` on a target directory (executes project code without confirmation);
  2 READ_ONLY tools run `git` read commands (acceptable, reported as medium for
  review).
- The first version of the scanner reported 6 high findings that were all
  `str.replace(a, b)` mistaken for `Path.replace(target)`. Telling them apart by
  argument count removed all six. Lesson: shape-based effect matching needs a
  regression corpus of real projects, not only synthetic fixtures.

## Structured output does not replace a model response contract

In SDK 0.1.24, `Agent(output_type=...)` validates responses with Pydantic;
it does not enforce JSON Schema on the model. The implementation is
`_coerce_output` at `src/openminion/api/agent.py:253-285`.
Previously, `ToolReview` required only `tool` and `verdict`. When the model
returned `explanation`, unknown keys were silently discarded, while fields
such as `rationale` and `evidence_lines` passed validation with empty defaults.
The review was then recorded as `ok`. Thus, `ok` alone did not establish
whether the rationale was preserved. Previously, 0/8 fixture reviews had
nonempty rationale.

The current workaround in [`judge.py`](../src/scope_audit/judge.py) uses
`output_type=str` (line 134), `response_value` (line 116), `parse_review`
(line 69), and validation after normalization in `review` (lines 175–177).
It normalizes prefixes, code fences, nested JSON, wrappers, and key casing
in the raw response, mapping `explanation`/`reason` to `rationale` and
`lines`/`evidence` to `evidence_lines`.
An empty rationale or a missing evidence field yields `invalid_output`.
An empty evidence array is allowed, but line numbers are not inferred from
the rationale, and static evidence is not substituted for model evidence.
Each request also specifies the output fields. Real-model fixture results
improved to 8/8 `ok` and 8/8 with rationale and valid evidence.
This demonstrates parsing success, not guaranteed semantic accuracy.

## Distinguish the two time limits

In an earlier run, initial model loading hit the gateway's
`chat_turn_timeout_seconds=90` limit, prompting an increase. The SDK default
of 90 s and the reused isolated runtime's current settings,
`runtime.chat_turn_timeout_seconds=900` and
`gateway.api_turn_timeout_seconds=900`, were confirmed. The original failure
logs were not available for inspection this time, so the loading explanation
comes from earlier run notes, not a reproduced measurement.
These settings are separate from the per-tool waiting budget in
`Agent.run(timeout_seconds=...)`. This corpus run used the CLI default
`--timeout 300`, and both processes completed within the limit.
The exact initial loading time is not assumed to be 90 s without a separate
record. This successful run is not a cold-start retest.

The fixture's 8 sessions spanned 75.514 s in the isolated `sessions.db`,
from 2026-12-12 22:12:44.634986 UTC to 22:14:00.149220 UTC
(sum of per-session elapsed times: 74.975 s).
This interval comes from DB timestamps. Total wall time, including CLI
initialization and shutdown, is unknown because it was not recorded.
The interval was cross-checked against the 8/8 results
(run logs kept locally, not published).

## Real-model corpus review

18 projects from the public cortensor/community-projects repository (aggregate results only)
were first audited with `--static --fail-on none`.
Of 74 tools, 16 were flagged. Selection used the same criterion as `run_audit`
in [`report.py`](../src/scope_audit/report.py): tools with a detected effect
or a high/medium finding, rather than the finding count alone.
The 2 projects with the most flagged tools (3 and 2) were run sequentially
with `--review flagged --fail-on none`. Ties were resolved by directory name
in ascending order.

The agent model setup was Ollama `gemma4:26b-a4b` (`localhost:11434`).
Run times were 36.879 s and 24.060 s, totalling 60.939 s; both had exit code 0.
5/5 reviews retained rationale and evidence within scope; provider_error,
invalid_output, and timeouts were each 0. There were 4 consistent verdicts
and 1 under_declared verdict, with 1 model-only SA100 added.
2 out-of-scope citations were discarded. Findings for the two selected
projects changed from 0 high / 3 medium / 5 low in the static pass to
0 high / 4 medium / 5 low after review.
Exit code 0 with `--fail-on none` means the run completed, not that no issues
were found. The sample emphasizes higher-risk candidates and does not
support generalizations about overall community quality or model accuracy.
