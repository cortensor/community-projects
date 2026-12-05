# What We Learned — feed-digest-minion on OpenMinion 0.1.25

Feedback from building and repeatedly running a real (if small) OpenMinion
application: a feed-to-digest agent with an approval-gated file write, on a
fully local stack (Ollama + qwen2.5:3b, CPU only). Everything below was
observed in logged runs; the run-by-run table is in
`BUILDING_BLOCKS_TESTED.md`.

## What worked well

1. **Scope-gated tools are the right primitive.** Declaring read tools with
   `min_scope="READ_ONLY"` and leaving the write tool at the default scope
   gave us "reads flow, writes ask" with zero policy code. For
   human-in-the-loop agents this is exactly the correct default shape, and
   the approval callback (tool name, args, id) carries enough context to
   render a useful prompt.
2. **Setup is genuinely quick.** `openminion setup --provider ollama
   --model ... --no-chat` produced a working project config
   non-interactively, and the SDK's public surface (`openminion`,
   `openminion.api`) was enough — we never had to import internals.
3. **Sessions just work.** Same-session follow-up turns remembered the
   digest, and continuation turns could build on items listed earlier.
4. **Errors that are errors are typed.** `ProviderError` /
   `TurnTimeoutError` with codes made application-side handling clean —
   where they were raised (see below for where they weren't).
5. **Config discovery fails loudly.** Running outside the project directory
   raises a clear `ConfigManagerError` instead of silently using defaults.

## What hurt, in order of damage

### 1. The freshness guardrail fires on application-provided data — and reports success

Our agent's only "news" is items the application fetched and handed over
through tools. The runtime's freshness gate nevertheless intercepted turns
and returned a canned refusal ("Missing live-data evidence for a
freshness-sensitive answer…") **as a normal, successful reply**: no
exception, no marker in the result, the model never calls a tool. Prompt
rephrasing (removing "today"/dates, stating the items are provided source
material) reduced but did not eliminate it — 3 of 5 later main turns were
still refused. The only reliable detection is "the expected tool side
effect didn't happen".

Suggestions:
- Expose the gate in the result object (e.g. `result.stop_reason =
  "freshness_gate"`) instead of disguising it as assistant text.
- Let applications declare tool outputs as grounded evidence for the turn,
  or scope the gate off for agents that don't browse.
- A config flag (`guardrails.freshness: off|warn`) would have saved us
  hours; right now there is no documented knob.

### 2. Five timeout layers, and the obvious knobs don't move the binding one

We hit, in sequence: the 60 s provider request timeout (requests dying at
exactly 1m0s in the server log while our `provider_config_overrides`
timeout was silently ignored), then the 300 s brain-turn budget, which
neither `run(timeout_seconds=...)` nor `OPENMINION_TURN_TIMEOUT_SECONDS`
extended — only editing `runtime.brain_turn_timeout_seconds` in
`agents.json` did. The stop then arrived as reply text ("Stopped: turn
time limit reached (300s/300s)"), not an exception.

Suggestions:
- One documented "turn budget" that `run(timeout_seconds=...)` actually
  sets, or a warning when a passed timeout exceeds a lower hard cap.
- Make `provider_config_overrides` either work for `timeout_seconds` or
  reject unknown/ineffective keys loudly. Silent no-op config is the worst
  kind.
- Timeout messages should name the layer and the limit ("provider request
  exceeded providers.ollama.timeout_seconds=60"), not just
  `TIMEOUT: ollama request timed out`.

### 3. Failures disguised as replies make applications lie to their users

Twice, our CLI printed "No digest was saved" for runs whose real story was
different (a written file disowned by an early return; an approved tool
call dropped at a budget boundary). We fixed our side by judging
completion purely on tool side effects. But an SDK-level `stop_reason` /
structured outcome would keep every application from having to learn this
the hard way.

### 4. Approval waits consume the turn budget

In the recorded interactive run, the operator approved `save_digest` ~2 s
after the prompt — and the turn budget expired in the same window, so the
approved call never executed, indistinguishable from a denial. Human
latency shouldn't race the model's clock: pause the budget while an
approval callback is pending, or reserve a post-approval grace window to
execute an approved call.

### 5. Small models narrate plans instead of calling the final tool

Run 4: the model listed items, picked eight, wrote "I will proceed to
compile a digest" — and the turn ended, satisfied. `forced_tools` only
constrains the first call. A `required_final_tool` / "turn must end with a
tool call" option would serve the whole class of pipeline agents. Our
workaround (same-session continuation turns: "you have not saved anything;
call the tool") works and is worth documenting as a pattern.

### 6. Diagnostics stop one layer above the root cause

`doctor --check-turn` and `agent-check --json` detected our broken
provider call but surfaced only a wrapped `PROVIDER_ERROR`; the true cause
— a bracketed IPv6 entry in `NO_PROXY` (`[fd00::1]`) making the HTTP stack
parse `:1]` as a port for `http://127.0.0.1:11434` — took manual digging,
and the exposed cause chain ended in a misleading "no running event loop"
context. Please propagate the innermost exception message into doctor
output. (Separately: the NO_PROXY parsing itself deserves a fix or a
validation warning — bracketed IPv6 entries are legal and common in
corporate/sandbox environments.)

### 7. Session context growth is a silent performance cliff

Reusing one session across runs grew single provider calls from ~1 min to
~6 min until a continuation turn died on its limit. Nothing in the result
object told us the context was ballooning; we inferred it from server
logs. A `stats` field for context tokens per call, or a session-size
warning, would make this visible before it kills a run. We now default to
fresh sessions for unattended runs (added a `--session` option).

### 8. Smaller things

- Plain-text replies arrive prefixed with the agent name
  ("openminion: …"). Harmless, but applications that show raw text to
  users will want a documented way to get the unadorned body.
- The `.openminion/` tree (multiple SQLite DBs: identity, state,
  telemetry, policy, ops, retrieve) is heavy for a three-tool quickstart
  app. A "lite" profile would lower the barrier for small tools.
- `doctor`'s generic untrusted-content warning fires regardless of
  content; constant warnings train users to ignore warnings.
- Output quality of a 3B local model is what it is — our saved digest
  (see `examples/`) is a rough field dump rather than the requested
  summary format. That's a model limit, not an SDK complaint; the SDK
  plumbing carried it faithfully.

## The one-sentence version

The tool/approval/session primitives are well shaped and pleasant to build
on; the runtime's *failure semantics* — gates and budget stops disguised
as successful replies, layered timeouts with silent no-op knobs — are
where a real application bleeds time, and where structured stop reasons
would pay for themselves immediately.
