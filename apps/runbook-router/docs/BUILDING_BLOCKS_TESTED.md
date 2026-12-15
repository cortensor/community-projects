# BUILDING_BLOCKS_TESTED

What this app actually exercised in `openminion==0.1.25`, and what it did not.
"Result" is the observed behaviour, not an intention; unused blocks are marked
**not used** rather than claimed.

| # | Block | Surface used | Result | Evidence |
|---|---|---|---|---|
| 1 | **Skills** | `openminion skill ingest/admit/list/show/refresh` through `runbook_router.sdk.SkillSDK` (isolated `OPENMINION_HOME`) | **Works**, with two frictions: ingest leaves a draft until `admit`, and admit is compare-and-swap (`--expected-active-version-hash`) | `tests/test_sdk.py` (7 tests), `bench/results/instruction-cap.json`, `runbook-router ledger` output |
| 2 | **Agent execution** | `openminion.Agent(instructions=…, output_type=Answer, config_path=…, session_id=…, tools=[…])` + `agent.run(question, timeout_seconds=…, approval_callback=…)` | **Works** for typed output when no skill is injected; **breaks** into an act loop when a skill is selected, returning a narrative instead of `Answer` | `bench/results/sdk-s3/summary.md`, `docs/FINDINGS.md` F5 |
| 3 | **Model** | OpenAI-compatible provider pointed at the local capture proxy (`providers.openai.base_url`), `temperature=0`, fixture replies **and, since 2026-12-15, a live free-tier Gemini model** (`gemini-3.5-flash-lite`) over `/v1beta/openai` | **Works** both ways; every request body is recorded and scanable for runbook markers, and the live path answers 55/56 and 53/56 items in two passes with 0 fabricated quotes | `tests/test_capture_proxy.py`, `bench/results/sdk-s3/capture.jsonl`, `bench/results/gemini-k2/summary.md` |
| 4 | **Tools (read-only)** | `@tool(min_scope="READ_ONLY", idempotent=True)` `lookup_metrics`, `read_log_tail` passed to `Agent(tools=…)` | **Works**: both are exposed as function schemas in the act entry (`lookup_metrics`, `read_log_tail` in the captured `tools` array) | `bench/results/sdk-s3/capture.jsonl` call #2, `tests/test_capture_proxy.py` |
| 5 | **Permissions / approval** | `@tool(dangerous=True)` `write_stub` + `approval_callback` passed to `agent.run` | **Wired and callable**; the callback receives `(tool_name, args, approval_id)`. Demonstrated deny/allow in `docs/DEMO.md` scene 5 | `src/runbook_router/tools.py`, `src/runbook_router/cli.py` (`--approval`) |
| 6 | **Sessions** | `Agent(session_id=…)`, repeated `ask` on the same id, `run_id`/`thread_id` in `AgentRunResult` | **Works**: run ids and thread ids are returned and recorded per turn; `session_id` is echoed in the run record | `bench/results/sdk-s3/run-record.json` (`trace.run_id`, `trace.session_id`) |
| 7 | **Diagnostics** | `openminion doctor --json`, `--check-turn`; `AgentRunResult.metadata` (`llm_calls_count`, `tool_calls_count`, `tool_loop_termination_reason`, token counts) | **Works**; used by `runbook-router doctor` and recorded in every run | `tests/test_sdk.py::test_doctor_json_answers`, run records |
| 8 | **Memory** | — | **Not used.** The app keeps its own ledger; memory was out of scope for a citation tool | — |
| 9 | **Handoffs / subagents** | — | **Not used.** One turn, one answer; delegation would blur the citation provenance | — |
| 10 | **Plugins / MCP** | — | **Not used** | — |

## What "works" means here

* Block 1 is exercised on every `ingest` and by seven tests that drive the real CLI
  in a temporary home; the tests assert the draft→admit transition, the absence of a
  content hash, and that `refresh` produces a new `version_hash`.
* Blocks 2/6/7 are exercised by `bench --provider sdk` and by `ask --provider sdk`;
  the run record stores `run_id`, `session_id`, `termination_reason`, call counts and
  token counts from the SDK rather than re-deriving them.
* Blocks 4/5 are wired into the same turn; their schemas appear in the captured
  request, which is the evidence that they reached the model (not just the registry).

## Honest gaps

* The **Agent** path (blocks 2, 4, 5) is still demonstrated only against the fixture
  provider: `openminion.Agent` with skills selected returns a narrative instead of the
  typed answer (F5), so a live model could not be scored through it. The **HTTP** path
  (blocks 1, 3, 6, 7) now has a live-model run: `bench/results/gemini-k2` and
  `gemini-k2-run2`, 2026-12-15, free-tier Gemini over its OpenAI-compatible endpoint,
  every request through the capture proxy. The request shapes are real both ways;
  only the HTTP path has a real model's reasoning behind it.
* The approval prompt is only triggered when the model asks for `write_stub`; with
  the fixture the call is driven by `docs/DEMO.md` scene 5, not by an autonomous
  model decision.
