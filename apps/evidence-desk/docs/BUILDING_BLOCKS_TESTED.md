# Building Blocks Tested — EvidenceDesk on OpenMinion 0.1.25

Environment: Python 3.12 (developed and tested on 3.12; the SDK and this
project declare a Python 3.11+ floor), `openminion==0.1.25` from PyPI. Real-model runs:
DeepSeek V4.1 Flash through an OpenAI-compatible gateway (provider block
`openai` with `base_url` override). Echo runs: credential-free `echo`
provider. Every numbered finding below (1–9) has a minimal repro in
`repros/`; see `repros/README.md` for the index.

## What worked well

- **Decorated tools, model-called (real model).** `@tool` registration with
  explicit scopes works, and the model calls tools when the prompt makes
  them the only way to see evidence: in the captured round-2 real-model
  demo the gatherer turn (claim + source list, no source text) recorded
  `tool_calls: 2` (`extract_quotes` + `check_figures`) on both claims,
  `llm_calls: 5`, ~16.3k input tokens (`examples/real-model-transcript.md`).
  Round 1 had injected the whole grounding bundle into a single
  typed-output turn and recorded `tool_calls: 0`; round-2 attempts to
  combine tool calls and `output_type` in one turn made the model reply
  in markdown / wrong-shape JSON (validation failures, honest fallback),
  so gathering and typed synthesis are now separate turns in one session.
  `forced_tools` is still avoided — finding 3 below.
- **Typed output.** `output_type=<Pydantic model>` returned validated
  `result.output`; the `<agent-name>: ` prefix on `result.text` is stripped
  during coercion. Validation failure raises `AgentOutputValidationError`
  with `raw_text` preserved — exactly what a fallback path needs.
- **Approval gate.** A `WRITE_SAFE` tool with `approval_callback`:
  denial → reply "Confirmation denied. The action was not run.", tool never
  executed, file never created; approval → tool ran and file written.
  Callback signature is `(tool_name, args, approval_id) -> bool` (found by
  probing; the quickstart does not document it).
- **Bounded subagent reviewer.** `subagent(parent, tools=[], output_type=ReviewerOpinion)`
  gave an independent, typed second opinion reusing the parent runtime.
- **Sessions.** Explicit `session_id` per run; `result.thread_id` and
  `result.run_id` returned on every result; isolated IDs behave as
  documented.
- **Timeouts.** `timeout_seconds=0.001` raises the public `TurnTimeoutError`
  promptly with a clear message.
- **Provider errors.** Rate limiting surfaced as root-level `ProviderError`
  (same class as the internal contracts type) with the provider's message
  intact — easy to catch and fall back.
- **Diagnostics.** `result.stats` (tokens, llm_calls, tool_calls, duration),
  rich `result.metadata` (per-purpose LLM call counts), and
  `result.thread_id` / `result.run_id` made every behaviour below
  measurable instead of anecdotal.
- **Minimal config.** A 3-key config (`default_agent`, `agents`, `storage`)
  is enough to boot; provider switching is genuinely just config.

## Bugs and rough edges found

1. **`forced_tools` silently no-ops on the echo provider.**
   - Expected: the forced `lookup_order` tool runs (that is what "forced"
     promises), or echo warns that it cannot honour `forced_tools`.
   - Actual: tool never called, `stats.tool_calls == 0`, reply echoes the
     input (`"default: Check order A-104"`), no warning. The docs warn echo
     "cannot prove model-selected tool use", but a *forced* tool doing
     nothing silently will mislead anyone smoke-testing wiring.
   - IDs (re-run 12 Dec 2026; the repro now prints them):
     `thread_id: repro-echo-forced:48af5e2c68f64931812e38ea2d83f2c0`,
     `run_id: 0716793986b249a497e69ec9d073a1a0`.
   - Repro: `repros/echo_forced_tools.py`.
2. **`output_type` + echo raises `AgentOutputValidationError`.**
   - Expected: a clear "echo cannot produce structured output" signal
     (or echo returning schema-shaped placeholder JSON).
   - Actual: `AgentOutputValidationError` on the echoed text — every
     builder hits the same debugging loop. No thread/run IDs are
     available here: the exception carries only `raw_text` and
     `validation_error` (verified 12 Dec 2026), and there is no result
     object.
   - Repro: `repros/echo_typed_output.py` (echo).
3. **`forced_tools` + `WRITE_SAFE` tool breaks approval.** This is the
   sharpest edge we hit: forcing is the documented way to make a demo
   exercise a tool, and it defeats the approval path.
   - Expected: with `forced_tools=["write_packet"]` and an
     `approval_callback` that denies, the callback is invoked with
     `(tool_name, args, approval_id)`, returns `False`, the tool does not
     run, and the reply says the action was not run (the behaviour without
     `forced_tools`, where deny and allow both work).
   - Actual (original run): `approval_callback` was never invoked, the
     tool never ran, and the reply was "I could not safely update the
     task conditions. Please restate the current task and its required
     conditions." Removing `forced_tools` made deny/allow both work.
   - IDs / re-runs: original run did not capture IDs. Two re-runs of
     `repros/forced_write_approval.py` against the real model on
     12 Dec 2026 behaved **correctly** — callback invoked, denial
     respected, no file written, reply "Confirmation denied. The action
     was not run." (run 1: thread
     `repro-forced-write:64877f3ea01f41a1b82669a1302f5b75`, run
     `92a23f3d5313409fb822c258887955ed`; run 2: thread
     `repro-forced-write:a6d503c83fbf48408652510c4a689473`, run
     `6931a937d97b44f8983f9c3093ac41ab`). So the failure is intermittent
     / routing-dependent rather than deterministic — which is arguably
     worse for an approval path, and why EvidenceDesk still does not
     force tools. The issue draft in `issues/` says exactly this.
   - Repro: `repros/forced_write_approval.py` (real model). Related:
     forcing a read-only tool on a typed-output (`output_type`) turn also
     made the first reply non-JSON while `tool_calls` stayed 0, and even
     unforced, combining tool calls with `output_type` in one turn made
     the model reply in markdown / wrong-shape JSON in round-2 attempts.
     EvidenceDesk therefore splits gathering (tools, no typed output)
     from synthesis (typed output, no tools) — see "What worked well".
4. **Subagent inheriting parent tools can return a blocked envelope.**
   - Expected: the child runs with no tools by default (opt-in
     inheritance), or inherited tools execute normally in the child.
   - Actual: `subagent(parent, ...)` without `tools=` produced
     `[system: UNEXECUTABLE_TOOL_ENVELOPE] The model generated a tool
     envelope that could not be executed.` Passing `tools=[]` explicitly
     fixed it. Defaulting child tools to none (opt-in inheritance) would
     be safer — a bounded reviewer should not silently gain the parent's
     write tools.
   - IDs: not captured in the original run; the repro now prints them.
   - Repro: `repros/subagent_tool_envelope.py` (real model).
5. **Typed-output prompts can be routed to policy confirmation.**
   - Expected: a turn with `output_type` returns JSON matching the
     schema (or a validation error about the JSON), whatever words the
     prompt contains.
   - Actual: "Approve a demo with passing tests." with `output_type`
     returned a policy-confirmation prompt ("...reply yes ... or no or
     deny to cancel") instead of JSON, failing validation. Neutral
     phrasing worked. In our demo, an unsupported-claim prompt also once
     returned the "task conditions" non-JSON reply; EvidenceDesk retries
     once with a compact prompt.
   - IDs: not captured in the original run (the failure surfaces as
     `AgentOutputValidationError`, which carries no IDs); the repro now
     prints them on the success path.
   - Repro: `repros/typed_policy_prompt.py` (real model).
6. **`agents.<id>.name` must equal the profile key.**
   - Expected: `name` is a display name, or the docs state it must equal
     the profile key.
   - Actual: setting `agents.default.name = "evidencedesk"` raises
     `UnknownProfileError: Unknown agent profile 'evidencedesk'`.
   - IDs: none — config load fails before any run exists.
   - Repro: `repros/config_name_profile.py` (echo).
7. **Orchestration overhead is large and opaque at call time.**
   - Expected: a trivial one-tool turn costs ~2 provider calls (decide +
     answer); a typed verdict turn a similar small number.
   - Actual (all figures from captured `result.stats`): round-1 verdict
     turns cost `llm_calls: 3`, 9,922 and 8,714 input tokens,
     `tool_calls: 0`; reviewer turns `llm_calls: 3`, 5,708 / 5,933 input
     tokens; the round-1 packet step cost **`llm_calls: 14`, 43,925
     input / 16,029 output tokens, `duration_ms: 110836` (~111
     seconds)** to write one small file through the `write_packet` tool
     (`tool_calls: 2`). Round-2 two-turn workflow
     (`examples/real-model-transcript.md`): gatherer turns
     `llm_calls: 5`, 16,309 / 16,327 input tokens, `tool_calls: 2`;
     verdict turns `llm_calls: 3`, 6,559 / 6,664 input tokens; reviewer
     turns `llm_calls: 3`, 5,446 / 5,449 input tokens. Isolated probes
     during development were in the same range (one-tool turn 5 calls /
     ~11.9k input tokens; packet-write probe 6 calls / ~18.9k). The
     standalone repro (`repros/orchestration_overhead.py`, one trivial
     `lookup_order` tool) measured `llm_calls: 6`, 15,298 input tokens,
     `tool_calls: 1`, 14.7s wall (thread
     `repro-overhead:08f6fcd4350c4408a1197442295cebee`, run
     `6bb8e6aae84643a2ac81dc76ac8a33d5`).
     Metadata breaks calls down by purpose (entry, freshness_classify,
     reflect, ...) but there is no documented knob to trim phases for
     simple programmatic use. On a 10-requests/minute free tier this caps
     throughput at ~2 turns/minute — builders need pacing guidance or a
     lean mode.
   - IDs: stats were captured, thread/run IDs were not printed in the
     round-1 transcript.
   - Repro: `repros/orchestration_overhead.py` (real model; prints
     `result.stats` + IDs for one trivial tool turn).
8. **Reply text carries runtime markup.**
   - Expected: `result.text` is the reply text only, safe for an
     application to display or store verbatim.
   - Actual: `result.text` is prefixed `"<agent-name>: "` even for
     programmatic use (echo repro: `'default: Say hello'`), and one
     real-model packet-write reply also included `<confident_complete/>`
     and a `<session_work_summary>` block. Fine for a chat surface;
     surprising for an SDK result.
   - IDs (echo repro re-run 12 Dec 2026):
     `thread_id: repro-result-text:56ebd78f76434ea2ab8f9f2982055d83`,
     `run_id: 1b79fcfb7faa43afa527ab40bcb7bf81`.
   - Repro: `repros/result_text_markup.py` (echo).
9. **`openminion doctor` floods INFO bootstrap logs.**
   - Expected: doctor prints its diagnostic report; bootstrap logs at
     WARNING+ by default, or INFO behind a `--verbose` flag.
   - Actual: 80 INFO tool-registrar bootstrap lines on stderr accompany
     a 29-line report on stdout (measured 12 Dec 2026, echo config,
     exit 0, `doctor: OK (ok=22 warn=3 fail=0)`). Interleaved in a
     terminal, the report is buried.
   - IDs: n/a (CLI, no agent run).
   - Repro: `repros/doctor_log_flood.py` (echo config, counts lines).

## Not tested

- Cortensor Portal / Gemma4 (no access; participants without access are not
  penalised per the rules). EvidenceDesk points at Portal by changing
  three environment variables (`EVIDENCE_DESK_BASE_URL`,
  `EVIDENCE_DESK_MODEL`, `EVIDENCE_DESK_API_KEY`). The Cortensor-themed
  scenario (`demo/run_cortensor_demo.py`) verifies claims against the
  live Hackathon #5 docs page by URL; that is docs-as-source, not Portal
  inference.
- Handoffs (`Handoff`), streaming (`run_stream`), cancellation
  (`cancel_event`), skills, scheduling, MCP — out of scope for this workflow;
  delegation is covered via `subagent`, approval via `approval_callback`.
- Memory module: duplicate memory is application-owned SQLite by design
  (exact claim identity needs deterministic matching, not recall).
