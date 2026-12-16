# Building blocks tested

Environment: `openminion==0.1.26` on CPython 3.12, provider
`custom-openai-compatible` pointed at an OpenAI-compatible endpoint, model
`gemini-3.1-flash-lite`. Everything below was run on real data: live pull
requests in `cortensor/community-projects` read through the GitHub REST API, and
a saved snapshot of one of them (`fixtures/pr-171.json`).

## Blocks exercised

| Block | Where in this project | What was observed |
| --- | --- | --- |
| `@tool` decorator | `src/pr_conformance/tools.py` | A plain function is rejected at construction with `TypeError: Agent tools must be registered tool names or functions decorated with openminion.tool`. A decorated one registers by name and shows up in `agent.tools`. Argument descriptions come from the docstring, no schema file needed. |
| `min_scope` / action policy | same file | `min_scope="READ_ONLY", idempotent=True` on the three read tools lets them run without confirmation. `save_review` is left at the default and is the one tool that asks. |
| `Agent` with `tools=[...]` | `src/pr_conformance/agent.py` | Four tools register by name: `list_open_pulls, check_pull, check_saved_pull, save_review`, plus the handoff tool `draft_builder_note`. |
| Typed output | `ReviewVerdict` | The Pydantic model produced the expected schema. A prose answer raised `AgentOutputValidationError`, and the exception carried `raw_text` so the caller can repair. |
| Handoffs | `Handoff(target=feedback_writer, ...)` | The subagent registers as a callable tool. Construction is clean; the delegation turn itself was not invoked in the recorded run. |
| Approval callback | `Agent.run(..., approval_callback=...)` | Wired to a stdin prompt behind `--save`. The read-only path never asks. |
| Sessions | `Agent(session_id=...)` | Defaults to a fresh `uuid4().hex` per agent; `run(..., resume=True)` continues the same thread, which is what the repair loop uses. |
| Provider switching | `openminion setup --list-providers` | Lists every preset with API format, credential variable and recommended model. `custom-openai-compatible` accepted an arbitrary OpenAI-compatible base URL and worked on the first request. |
| Diagnostics | `openminion doctor`, `config show` | `config show` prints the whole resolved policy; useful, and it does not contain the credential. |

## Second environment: no key, a local model

Environment: `openminion==0.1.26` on CPython 3.12.16, provider `ollama`, model
`qwen2.5:1.5b`, CPU only, 15 December 2026. Same project, no credential.

| Block | What was observed |
| --- | --- |
| `on_delta` progress events | `Agent.run_stream(..., on_delta=cb)` forwards `PhaseStatus` objects (schema `openminion.phase-status.v1`: `status_key`, `label`, `source_phase`, `step_index`, `llm_call_count`), not the `openminion.turn-stream.v1` `TurnChunk`s. The turn stream itself is reachable only through `RuntimeTurnHandle.stream()`; the `Agent` facade does not expose it, so a caller who wants turn-level detail has to drop to the runtime handle. |
| Turn ceiling | A turn that runs past 90 seconds raises `TurnTimeoutError: Turn execution timed out after 90.00 seconds.` from `services/runtime/ingress/execution.py`. That default is not visible on `Agent`; `run_stream(timeout_seconds=...)` is the only way to raise it, and `run()` has no equivalent argument. |
| Config path | `openminion setup` wrote `./.openminion/agents.json` in the working directory rather than under `$HOME`, even with `HOME` set, and printed the absolute path as the only signal. Tracked upstream as #976. |
| Preset reachability | An internal `echo` provider and a demo mode exist in the package, but `setup --provider echo` answers `Unsupported provider preset 'echo'`, so a keyless run needs a real local provider such as Ollama. |

The trace writer in `src/pr_conformance/trace.py` came out of this environment:
it records exactly the events this SDK version forwards, which is why its
docstring names `phase-status` rather than pretending to hold turn chunks.

## The two recorded runs

Deterministic pass, no model, from the saved snapshot:

```
$ pr-conformance check --fixture fixtures/pr-171.json
PR 171  app=apps/runbook-sentinel  files=25
score 90/90
  [pass] README explains install and run (10)
  [pass] Tests are included (15)
  [pass] Imports the OpenMinion SDK (10)
  [pass] Pins an openminion 0.1.x version (10)
  [pass] Links a demo video (10)
  [pass] BUILDING_BLOCKS_TESTED note is substantive (12)
  [pass] WHAT_WE_LEARNED note is substantive (13)
  [pass] Reads as a Cortensor/OpenMinion builder tool (10)
  [pass] Has a licence file (0)
```

The same pull request through the agent, one model turn with a tool call:

```
$ pr-conformance review --fixture fixtures/pr-171.json
{
  "pr_number": 171,
  "verdict": "ready",
  "sdk_usage": "The submission makes excellent use of the OpenMinion SDK, specifically integrating APIRuntime for isolated process execution and implementing custom subagent workflows for drift detection.",
  "blocking_gaps": [],
  "reviewer_note": "Your deep engagement with SDK architecture and Pydantic edge cases is impressive. Please consider upstreaming your findings on Pydantic v2 type handling to the main repository to help others. Great work.",
  "score": 90,
  "max_score": 90
}
```

The score in that output is attached by the program from the deterministic
pass. The model never sees it and never writes it.

Run against this submission itself, the checker reports 90/90.

## What broke, and the workaround used

1. **No config, late failure.** `Agent(...)` builds with no profile on disk, and
   the first `run()` raises `ConfigManagerError: config file not found:
   <path>/.openminion/agents.json` with no mention of `openminion setup`. The CLI
   now catches that string and prints the setup command instead.
2. **Prose instead of JSON.** On the first model run the answer came back as a
   markdown heading, so typed-output coercion failed. Two repair turns with
   `resume=True` and the validation message fed back produced a valid verdict.
3. **A deterministic field in the model's schema.** While `score` was a
   model-filled field it was dropped twice. Removing it from `ReviewVerdict` and
   attaching it in the CLI made the run reliable.

## Not exercised

Delegation was registered but not called in the recorded run, and the review
flow does not yet reuse a session across two pull requests. Both are next steps,
not claims.
