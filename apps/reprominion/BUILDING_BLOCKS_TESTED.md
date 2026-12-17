# OpenMinion building blocks tested

What ReproMinion actually uses from OpenMinion 0.1.27, what worked, and the
rough edges observed while building it. Evidence paths are under `demo/` and
`out/`.

| Block | Where in the code |
|---|---|
| `Agent` | `reprominion/workflow.py` (intake, planner, memory, verifier, publish) |
| `@tool` + scopes | `reprominion/agents.py` (`fetch_github_issue` READ_ONLY, `run_repro_script` WRITE_SAFE, `publish_comment` dangerous) |
| `forced_tools` | intake (`fetch_github_issue`), memory (`memory.search`/`memory.write`), verifier (`run_repro_script`), publish (`publish_comment`) |
| Structured output (Pydantic) | `ReproPlan` in `reprominion/models.py`, `Agent(output_type=ReproPlan)` |
| Sessions | issue-scoped `session_id`; one planner Agent reused across retry attempts |
| Memory | native `memory.search` / `memory.write` tools, per-issue recipe key `fact:repro-<repo>-<issue>` |
| Skills | `.agents/skills/issue-reproduction/SKILL.md`, `openminion skill ingest` / `admit`, `skill.get` at runtime |
| Delegation | `subagent(...)` determinism verifier, timeout bounded, re-runs the script via a tool |
| Approval callback | `ApprovalGate` deny-by-default; scoped allow for `memory.write` / `run_repro_script`; dangerous `publish_comment` deny + allow demo |
| Streaming / progress | `Agent.run_stream(..., on_delta=...)` in intake and planner; PhaseStatus events written to `run.log` |
| `ProviderError` handling | rate-limit detection + backoff, fallback agent profile, graceful intake degradation |
| Diagnostics | `openminion doctor --check-turn --json` (`demo/doctor.json`) |

## Agent + `@tool` + scopes + `forced_tools`

**How used.** `fetch_github_issue(repo, number)` is decorated
`@tool(name="fetch_github_issue", min_scope="READ_ONLY", idempotent=True)` and
registered on a short-lived intake `Agent` with
`forced_tools=["fetch_github_issue"]`. It calls the GitHub REST API and writes
`out/<issue>/issue.json`; the workflow afterwards reads the cache the tool wrote,
so the READ_ONLY tool is the actual evidence path.

**What worked.** The tool was called exactly once (`tool_calls=1`, `llm_calls=6`
in the recorded intake), ran without an approval prompt thanks to READ_ONLY, and
the returned JSON reached the model cleanly. `forced_tools` also works well for
plain-text agents.

**Rough edges.**
- A forced tool call plus `output_type` on the same agent was fragile: with
  `tools=[lookup_order], forced_tools=[...], output_type=Out` the runtime
  returned a closure-judge message (`[act] closure judgment unavailable...`) or
  raw text wrapped with an `openminion: ` prefix, which then failed JSON
  validation. ReproMinion keeps the tool phases (intake, memory, verifier,
  publish) and the typed-output planner in separate agents.
- Calling `Agent(output_type=Review)` **without** a `tools=` argument exposed
  built-in tools to the model (it tried `exec.run (python -m pytest --version)`
  and returned a policy confirmation prompt). Passing `tools=[]` intentionally
  disables application tools and fixed it. Documented SDK examples that omit
  `tools` may hit this.

## Structured output (Pydantic `ReproPlan`)

**How used.** The planner is `Agent(instructions=PLANNER_INSTRUCTIONS,
output_type=ReproPlan, tools=[], session_id=...)`; the instructions and prompt
describe the JSON keys because the schema contract is not visible to the model.
The final `performed` script and criteria come from `result.output`.

**What worked.** With `tools=[]`, validation and recovery (`_extract_json_object`)
work; invalid plans raise `AgentOutputValidationError`, which ReproMinion turns
into an `INCONCLUSIVE` attempt and a retry prompt containing the validation
error.

**Rough edges.**
- On one real run the provider returned a self-designed schema
  (`{"schema_version": "1.0", "package": {"name": "openminion", "version":
  "0.1.27"}, "objective": ..., "strategy": ..., "script": ...,
  "expected_assertion": ...}`) instead of the `ReproPlan` fields; on another it
  returned `{"verdict": "REPRODUCED", "rationale": ..., "script": ...,
  "task_update": {...}}`. The model was clearly not seeing the Pydantic field
  names. ReproMinion added a tolerant `model_validator(mode="before")` (maps
  `objective`/`rationale`/`summary` → `bug_summary`, `package` dict →
  name+version, `expected_assertion` → `expectation`, unwraps `plan` objects,
  defaults criteria; the script itself is still strictly required) and
  `recover_plan_from_text()` runs it on `AgentOutputValidationError.raw_text`
  (stripping the `openminion: ` prefix). The exact raw assistant message is
  preserved from the runtime session store as
  `demo/1219/model_raw_attempt-1.json` and the recovered plan as
  `demo/1219/model_plan.json`; the REPRODUCED verdict was computed by the real
  sandbox from that recovered plan.
- Final reply text sometimes carries an `openminion: ` prefix (see
  `_extract_json_object` recovery in `api/agent.py`); strict
  `model_validate_json(result.text)` would fail, the brace-extraction fallback
  usually saves it.
- Latency: a single planner turn on the free TokenRouter deepseek model took
  minutes because the runtime performs several internal LLM calls per turn
  (entry / freshness / reflect / skill selection) on top of the user prompt.

## Sessions

**How used.** `session_id=f"reprominion-{repo_slug}-{issue}"` on the planner
`Agent`; the same Agent instance handles every retry attempt, and the retry
prompt repeats the previous script and sandbox log.

**What worked.** Context persisted across attempts in one workflow run; the
session id appears in `verdict.json`/`run.log` via `result.session_id`.

**Rough edges.**
- Sessions are owned by the agent profile that created them. When the primary
  planner raised `ProviderError` (NVIDIA rate limit) and ReproMinion tried
  `Agent(agent_id="fallback", session_id=<same>)`, the runtime rejected the
  turn: `Session '...' belongs to agent 'openminion', not 'fallback'; use a new
  session_id for 'fallback'`. The workflow now uses a separate
  `...-fallback` session id; a transparent fallback therefore starts a fresh
  conversation and needs the full prompt (ReproMinion always sends the full
  prompt, so this is contained).

## Memory

**How used.** A recall turn uses `tools=["memory.search"],
forced_tools=["memory.search"]` and its excerpt is added to the planner prompt
when a prior recipe exists. After a `REPRODUCED` verdict a save turn uses
`tools=["memory.write"], forced_tools=["memory.write"]` with
`ApprovalGate(default="deny", allow_tools={"memory.write"})` to store a `fact`
record keyed `fact:repro-openminion-openminion-1219`.

**What worked.** Save + search roundtrip worked with the native tools; the save
turn reported `tool_calls=1`, the gate recorded one `allow_once` decision, and a
later search returned the stored recipe. The record showed up in the runtime's
own memory store.

**Rough edges.**
- `memory.write` is `WRITE_SAFE` with `idempotent=False`, so the default policy
  requires confirmation even in a headless SDK flow; without an approval
  callback the turn just ends with a "Policy confirmation required" message
  (`tool_calls=0`). Passing a scoped `ApprovalGate` solves it, but the failure
  mode is silent unless you inspect `result.stats`.
- Tool calls are expensive: memory save took 7 LLM calls (~26 s) and memory
  search 8 LLM calls (~48 s) in our probes on a fast model.

## Skills

**How used.** `.agents/skills/issue-reproduction/SKILL.md` (front matter `id`,
`name`, `version`, `description`, `tags`, `risk`) is ingested and admitted with
the CLI (`openminion skill ingest ... --scope agent --agent-id openminion
--trust trusted_local`, then `openminion skill admit --skill-id
issue-reproduction --version-hash <hash> --expected-active-version-hash ...
--target-status verified --reason ...`). At runtime a scout turn uses
`Agent(tools=["skill.get"], forced_tools=["skill.get"])` to load the stored
skill by id; `python -m reprominion install-skill` automates ingest+admit, and
`demo/skill_scout.json` records the loaded skill text.

**What worked.** Ingest/admit returned a stable version hash and
`skill list --agent-id openminion --json` showed `status: verified`, scope
`agent`. `skill.get` returned the stored Hard rules and Procedure step titles
(2 tool calls, 0 tool errors). Re-ingesting after tidying front matter moved
the version from hash A to hash B; the second admit used the previous hash as
`--expected-active-version-hash` and succeeded, so compare-and-swap works.

**Rough edges.**
- `openminion skill list --json` (without `--agent-id`) returned an empty list
  even though the agent-scoped skill was admitted. The store row is only
  visible when the agent id is supplied.
- Front matter keys `when_to_use` / `outputs` and `## Step ...` headings
  produced many parser warnings (`h2_flattened_into_parent`,
  `unknown_front_matter_key`, `portable.name_invalid`); using `name:
  issue-reproduction` and `### Step N` removed all but
  `companion_metadata_unavailable` and `admission.pending`.
- `skill.get` was slow (~90 s, 8 LLM calls) in the scout probe. ReproMinion
  therefore loads the skill once per demo (`demo/skill_scout.json`) and keeps
  the per-issue planner prompt small; the admitted skill also remains available
  to the runtime's own `skill_selection` step.

## Delegation (bounded subagent)

**How used.** After a first `REPRODUCED`, the parent opens
`Agent(name="coordinator", tools=[])` and creates
`subagent(parent, name="determinism-verifier",
instructions=VERIFIER_INSTRUCTIONS, tools=[run_repro_script], timeout_seconds=150)`.
The child calls the WRITE_SAFE `run_repro_script` tool (approval-gated through
`ApprovalGate(allow_tools={"run_repro_script"})`) which executes `repro.py` a
second time in a fresh sandbox directory and writes `out/<issue>/run2.log`. The
parent then compares the second run against the criteria deterministically.
If the subagent fails or does not call the tool, the parent re-runs the script
itself and marks the step degraded (`extras.verifier.second_run_source`).

**What worked.** The subagent ran the tool once (`tool_calls=1`,
`llm_calls=7`, ~37 s), replied `DETERMINISTIC — second exit_code=1 ...`, and
the approval gate recorded the `run_repro_script` allow. The second run's
result was read back from the shared recorder rather than trusted from prose.

**Rough edges.**
- `subagent()` accepts `tools=` and `output_type=` but has **no
  `forced_tools` parameter**, unlike `Agent`. ReproMinion sets
  `verifier.forced_tools = ["run_repro_script"]` after construction (works, but
  it is a private-ish reach into the object); a first-class parameter would be
  better.
- The parent must be an `Agent` (created with `tools=[]`), and the child's tool
  needs an approval callback passed to `verifier.run(...)`, otherwise the
  WRITE_SAFE tool blocks on confirmation.

## Approval callback

**How used.** `ApprovalGate` (`reprominion/approvals.py`) implements
`(tool_name, args, approval_id) -> bool`, deny by default with scoped
`allow_tools`, appends every decision to JSONL, and is passed as
`approval_callback=` to intake? no — to the memory save turn, the verifier
subagent run, and the publish gate.

**What worked.** The callback is invoked with the real tool name/args and an
approval id; denying `publish_comment` produced `Confirmation denied. The action
was not run.` with `tool_calls=0`; allowing it executed the tool, which still
dry-ran and wrote `comment.draft.md`. `Approve once` vs session semantics are
the caller's job, which is clear.

**Rough edges.**
- `forced_tools` + denied approval ends the turn cleanly; the tool never runs.
  No structured "denied" record appears in `result.stats`, so ReproMinion logs
  its own gate records to make the demo auditable.
- Without any callback, a dangerous/WRITE_SAFE tool yields a policy prompt as
  the final answer rather than an exception; callers must inspect
  `result.stats["tool_calls"]` or the text to notice.

## Streaming / progress callback

**How used.** Intake and planner calls use `agent.run_stream(prompt,
on_delta=self._on_progress, timeout_seconds=...)`. `_on_progress` records
`PhaseStatus` fields (`status_key`, `label`, `trace_id`) into `run.log`.

**What worked.** Events arrive during the turn (`analyzing → working →
executing → evaluating_completion → completed`), giving a live progress trail
and per-phase trace ids useful when a long model call stalls.

**Rough edges.** Some events are plain `dict`s (e.g. tool progress); the
example pattern `event.get(...)` in `examples/sdk/streaming_progress.py` only
works for the dict ones, while the real stream mixes Pydantic `PhaseStatus`
objects and dicts. `_on_progress` handles both with `getattr`/`type(...)`.
`run_stream` is otherwise a drop-in for `run` (same result).

## ProviderError handling and fallback

**How used.** `_draft_plan` catches `ProviderError` / `TurnTimeoutError`. If
the error looks like rate limiting (`is_rate_limit_error`, matches
`RATE_LIMITED` or HTTP 429) it waits `REPROMINION_RATE_LIMIT_BACKOFF_S`
(default 15 s) and retries the same planner once; otherwise (or after that) it
tries `Agent(agent_id="fallback", ...)` on a separate session id and records
`extras.fallback`. Intake and memory turns catch the same errors and degrade to
deterministic fetches / skipped memory with a `degraded` note.

**What worked.** A real NVIDIA `ProviderError: RATE_LIMITED ... HTTP 429` was
caught; `str(exc)` carried the code, and the first fallback attempt then
surfaced the session-ownership error described above. With the session fix and
a TokenRouter primary/fallback pair the fallback path is configured and
tested at the unit level (`is_rate_limit_error`, `_draft_plan_fallback` errors
are converted to `PlanDraftError` and become a retryable attempt).

**Rough edges.**
- The fallback profile created by `openminion setup --agent fallback ...`
  changes the global `default_agent` to `fallback` and writes an **agent-level**
  `provider_config_overrides` (with `OPENAI_COMPATIBLE_API_KEY` and the new
  base_url) in addition to the connection-level overrides. Patching only the
  connection leaves the agent-level key env pointing at the primary's key
  variable, which showed up as an `AUTH_ERROR` from the fallback provider.
  `scripts/setup_provider.sh` normalizes both levels and restores
  `default_agent=openminion`.
- Free-tier providers are slow through the full agent loop: TokenRouter
  deepseek-v4.1-flash took ~35 s for a tiny structured turn (4 internal LLM
  calls, ~6k input tokens) and longer for the planner prompt; NVIDIA
  qwen4-35b-a3b was faster on short turns but returned HTTP 429 under a
  multi-turn demo. Plan for minutes per issue, not seconds.

## Diagnostics

**How used.** `python -m reprominion doctor` runs
`openminion doctor --check-turn --json` and stores `demo/doctor.json`; the demo
manifest keeps a compact summary (severity counts + key checks).

**What worked.** The command returned 27 checks, exit 0, with
`agent.turn_smoke` OK (`latency_ms` recorded), `provider.openai.key` OK via
`env:OPENAI_COMPATIBLE_API_KEY`, and `skill.module.available` OK. It is a good
preflight for the demo.

**Rough edges.** Output is large and verbose-check oriented; the compact
summary in `reprominion.demo.summarize_doctor` is our own shaping. A
non-interactive `--json` schema for just the smoke turn would be handy for
dashboards.
