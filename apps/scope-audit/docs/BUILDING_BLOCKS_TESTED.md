# Building Blocks Tested

OpenMinion 0.1.24 (source checkout, commit `9204d66`), Python 3.12, Windows 11.
Measurements updated: 2026-12-13. Real-model setup: Ollama `gemma4:26b-a4b`
(`localhost:11434`). See [What We Learned](WHAT_WE_LEARNED.md) for related results.

| Building block | How scope-audit uses it | Result |
|---|---|---|
| `Agent(instructions=, output_type=, session_id=)` | one agent per audit, reused for every flagged tool | works (echo provider, 8 turns in 9.7 s) |
| `output_type` (Pydantic) | Output validation | Does not enforce a schema on the model. Missing optional fields pass with empty defaults; unknown keys are ignored. Current flow: `output_type=str` → normalization → `ToolReview` validation; rationale and valid evidence confirmed for 8/8 fixture reviews and 5/5 corpus reviews |
| `AgentOutputValidationError.raw_text` | stored in `report.json` `judge_runs` for diagnosis | works |
| `ProviderError`, `TurnTimeoutError` | caught per tool; the audit continues with verdict `unclear` | This corpus run: provider_error 0, invalid_output 0, timeouts 0. Successful runs do not validate exception paths |
| `Agent.run(timeout_seconds=)` | per-tool turn budget (`--timeout`) | This run: 300 s per tool, gateway setting 900 s. The two projects finished in 36.879 s and 24.060 s with exit code 0; see the linked document for the previous 90 s limit |
| `@tool` contract (`min_scope`, `dangerous`, `idempotent`, `tags`) | the rule set is derived from the decorator docstring | read from `openminion/tools/decorator.py` |
| `openminion.tools.ToolDecl` (plugin tools) | handlers are traced like decorated functions | Discovery confirmed in the SDK plugin example and fixtures |
| `openminion config init --provider echo` | credential-free wiring check | works |
| `openminion doctor --check-turn --json` | pre-flight before a model-backed audit | 20 ok / 6 warn / 0 fail on echo |
| SDK examples (`tool_agent`, `structured_output`, `sessions`, `error_handling`, `starter/quickstart`) | baseline before building | all run on echo; structured examples end in the documented invalid-output path |

## What worked

- The public facade (`Agent`, `tool`, the three error types) was enough; no
  internal imports were needed for the agent itself.
- Typed output failure is explicit and carries the raw text, so the audit can
  degrade per tool instead of aborting.

## Real-model audit totals

- Fixture: `judge_runs` 8/8 `ok`; 8/8 reviews have nonempty
  `rationale` and `evidence_lines` within the function. Findings: 4 high / 4 medium / 4 low.
  In the isolated runtime's `sessions.db`, 75.514 s elapsed from the first session's
  creation to the last update; elapsed times across 8 sessions totalled 74.975 s.
  Total CLI wall time was not recorded; these measurements are not a substitute
  (run logs kept locally, not published).
- Full static audit of 18 projects from the public cortensor/community-projects repository (aggregate results only):
  18/18 exit code 0, 74 tools, 16 flagged, 0 high / 3 medium / 15 low, 0 parsing errors.
  Individual process wall times totalled 4.334 s (excluding selection calculations
  and gaps between runs).
- Sequential real-model review of the 2 projects with the most flagged tools
  (3 and 2, respectively): 36.879 s + 24.060 s = 60.939 s,
  2/2 exit code 0 (`--fail-on none`).
  5/5 `ok`, 5/5 with rationale and valid evidence, consistent 4 / under_declared 1.
  Final findings across the two selected projects: 0 high / 4 medium / 5 low;
  model review added 1 SA100. These are not real-model review results for all 18 projects.
- Corpus results are based on run logs and reports (run logs kept locally, not published).
  2 citations outside the function were removed. Verdict accuracy was not
  evaluated against independent ground truth.

## What did not (or not yet)

- The echo provider cannot exercise `output_type`: it returns the prompt
  prefixed with the agent name (`"openminion: ..."`), so any structured agent
  needs a real provider even for a wiring test.
- There is no documented scripted/fixture provider for deterministic
  end-to-end tests through the runtime; the tests here substitute a scripted
  reviewer at the application boundary instead.
