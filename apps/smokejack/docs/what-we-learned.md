# What we learned building on OpenMinion 0.1.4 to 0.1.25

Feedback from building Smokejack on the Python SDK, in the order a new builder hits it. Every item says what
we saw. Issue numbers are on `openminion/openminion`. All numbers come from runs with `xiaomi/mimo-v2.6-flash`
through OpenRouter, so times are specific to that model and provider.

## 0. What changed between 0.1.4 and 0.1.5

Timeline of the reports we filed from this project: found and reported on 14 October, confirmed by the maintainer the
same day, fixed in 0.1.5 on 15 October. We then re-ran Smokejack on 0.1.5 (`smokejack compare`, table in the README).

| Issue | What | 0.1.5 |
| --- | --- | --- |
| #248 | `@tool` hidden from the model | closed; `quickstart` and `tool_agent` pass, the exposure probe takes the `native` path |
| #249 | `str` tool return is empty | closed; not re-tested by Smokejack |
| #251 | provider failure returned as success | closed; `error_handling_bad_key` passes (exit 1, `provider failed`) |
| #257 | handoff tools hidden | closed; the tool is exposed now (see N3 below for what happens next) |
| #258 | turn keeps running after a timeout | closed; one timeout in `error_handling` stopped at 94 s for a 90 s limit |
| #260 | `TurnTimeoutError` not exported | closed; imports from `openminion.api`, `error_handling.py` catches it |
| #259, #261, #262 | `tool()` options, `resolve_approval`, `risk_levels` | closed upstream; not exercised by Smokejack runs |
| #269 | `Agent(tools=[])` gives every tool | open on 0.1.5; fixed in 0.1.6 (`tools=[]` means no tools; checked on 0.1.7 with a live turn: 0 tool calls) |
| #270 | `approval_callback` not called for confirmations | open on 0.1.5 (0 callback approvals, 2 text confirmations); fixed in 0.1.6 (0.1.7 report: 1 callback approval, 0 text) |

Result on the same model and check file: 2 of 9 steps passed on 0.1.4, 6 of 9 on 0.1.5. Of the 4 steps that moved from
FAIL to PASS, three are tied to issues above (#248 twice, #251) and one (`sessions`) depends on the model and passed in
all three 0.1.5 runs. The three steps still failing are two model-dependent ones (`structured_output`, `error_handling`)
and `delegation_handoff`.

New on 0.1.5 (draft, not filed): **N3, the handoff call stops at a policy confirmation.** With #257 fixed,
`transfer_to_researcher` reaches the model and gets called, then the turn ends with "Policy confirmation required ...
Risk: financial, Side effects: external_account". In 3 of 4 runs we saw this; in the fourth the model did not call the
tool. So the documented handoff example still does not finish in a default setup, and with #270 open the caller has no
callback for the confirmation. Smokejack reports the step as failing for a new reason ("unexplained (fixed in 0.1.5:
#257)"). The cause of the "financial" label is not traced (we guess the run-scoped handoff family has no registered risk).

### 0.1.7

The 0.1.7 run (`smokejack-out/compare-015-017.md`) has the same pass/fail table as 0.1.5: 6 passed, 3 failed. #269 and
#270 are fixed in 0.1.6 and Smokejack now takes the native path for both. `delegation_handoff` failed again, but the
model never called the tool, so N3 was neither seen nor ruled out.

One new finding, not filed: a tool that returns a dict with a `status` key (for example `{"status": "done"}`) runs its
body, but the runtime reads `status` as the tool outcome and reports `Tool execution failed` for any value other than
`ok`, `success` or `running`. Smokejack's own `save_issue_draft` did this. The tools now return `{"ok": ...}`.

Smaller 0.1.5 observation: `structured_output.py` and `sessions.py` still end in a traceback when a turn times out; only
`error_handling.py` catches `TurnTimeoutError`.

## 1. The exposure-profile model surprises SDK users

A function decorated with `@tool` and passed to `Agent(tools=[...])` is registered, but the model never
sees it: the exposure service hides every tool that has no exposure profile (`profile_inactive`). Nothing
fails. The model answers in prose and the example "works". The first sign is `tool_schema_count=0` on the
`entry` call in telemetry. This is #248 (fixed in 0.1.5; on 0.1.4 it reproduces).

`Handoff` tools hit the same rule (`transfer_to_researcher` is hidden, #257), so the official handoff
example could not work either on 0.1.4. On 0.1.5 the handoff tool is exposed, see section 0.

What would help: say in the SDK docs that a tool needs a profile, or make `Agent(tools=[...])` register one.
Smokejack probes the exposure service and registers a default-active profile only when a tool is hidden; the
report says which path was used (`exposure_profile` on 0.1.4, `native` on 0.1.5).

Related: `@tool` returning `str` yields an empty output (#249), and `tool(fn, dangerous=True)` drops the
options (#259). Return dicts, and use the decorator form.

## 2. Hidden extra model calls make turns slow and costly

A plain "say hello" turn took 12 s here. Where it went (telemetry of one turn): fact extraction 3.7 s before
the main call, the `entry` call 8.4 s, and a second `freshness_classify_fallback` call. For a turn with tools,
a closure-gate judge call ran after the loop and took 43 s on its own, and about 70 s passed between the
last tool call and the end of the final answer. A diagnosis turn with several tool calls took between 2 and 7 minutes.

The caller does not ask for any of these calls and cannot see them without reading telemetry. `agents.json` accepts
`module_configs.brain` entries that disable fact extraction, reflection and missions, and
`runtime.memory_enabled: false` turns memory off (which also made fact extraction skip itself). We did
not measure each switch on its own. We found no setting for the closure gate or the freshness classifier.

What would help: a documented "lean turn" profile for SDK use, and the count of model calls per turn on
`AgentRunResult.stats`.

## 3. Telemetry is the best debugging tool, and its flag is misleading

Every assertion in Smokejack that matters (tool exposed, tool executed, turn failed) reads the SQLite
telemetry. It was reliable and the read-only access was easy.

The generated `agents.json` has `runtime.telemetry_enabled: false`, yet SDK runs still wrote
`telemetry/telemetry.db` in every step we ran. We did not find out what the flag controls (the brain
bridge reads it, `services/brain/service.py`). Either the flag name or the default behaviour is confusing.
Content is redacted (`sensitive_content: omitted`), which is good, but it also hides the exception behind a
failed tool: a handler that raised showed only `Tool execution failed` with no type.

## 4. `approval_callback` is not what the name suggests

`Agent.run(approval_callback=...)` is accepted, and the signature suggests it decides on dangerous tools. It
was never called for an `action_policy` confirmation. The turn ends with reply text, "Policy confirmation
required ... Reply exactly yes or allow_once", and the tool runs after a second `run("allow_once")`. In the
code the callback is used for sidecar autostart. Filed as #270, fixed in 0.1.6 (the callback is called now). On 0.1.4 and 0.1.5, with `output_type=...` the confirmation text raises `AgentOutputValidationError`, which is how
`structured_output.py` failed once. Smokejack reads the prompt text and answers it; a structured pending-approval field
on the result would remove that.

Also: `resolve_approval` returns `False` silently for anything but `allow_once` and `deny` (#261), and
`risk_levels` in an MCP `approval` block is not validated (#262). The maintainer narrowed both: they are not
approval bypasses, only unclear errors.

## 5. `Agent(tools=[])` gives the model every tool

An empty list is falsy, so the SDK sends no allowlist. A turn that was meant to produce JSON only ran
`code.grep` and `file.read`. A runtime-level empty allowlist is rejected unless `tool_choice` is `none`, and
`Agent` does not expose `tool_choice`. Smokejack passes one inert tool that is hidden from the model.
Filed as #269, fixed in 0.1.6; Smokejack keeps the inert tool for 0.1.4 and 0.1.5.

## 6. `policy.yaml` is ignored by agent turns

The policy file that the tool CLI loads is not read when an SDK agent runs a turn. What decides is
`action_policy` in `agents.json` (an agent-level block wins over the top-level one), plus per-server
`approval` for MCP. `smokejack gate` therefore patches `agents.json` and never `policy.yaml`. A short note in
the docs would save a builder an afternoon.

## 7. Absolute storage path in `agents.json` leaks state across homes

`openminion setup` writes an absolute `storage.path` into `agents.json`. Copy that file into a fresh
`OPENMINION_HOME` and the "fresh" home still reads and writes the old session database. We saw a second run of an
example replay the first run's reply. Smokejack now rebases every path that points into the template's home. A
relative or home-derived default would avoid this for anyone who copies or templates the file.

## 8. Timeouts: the turn does not stop, and the error is hard to catch

At the 90 s default `chat_turn_timeout_seconds`, `Agent.run` raises `TurnTimeoutError`, but the work goes on:
in the `sessions` run, `agent.turn.failed` was logged at t=109 s and tool calls kept executing until t=161 s
(#258). `TurnTimeoutError` was not exported (#260), and the examples `structured_output.py`
and `error_handling.py` did not catch it, so they ended with a traceback when the model was slow. Both are closed in 0.1.5:
the error imports from `openminion.api`, and in one run `error_handling.py` printed `turn timed out` and exited 3. The turn failed
at 94 s for a 90 s limit. `structured_output.py` and `sessions.py` still let it end in a traceback.
With the default tools open and a small model, a 90 s limit is short: the `sessions` example passed once the
limit was 240 s.

## 9. A provider failure looks like a normal answer

With a wrong API key, `error_handling.py` printed `invalid output: openminion: The configured model provider
rejected authentication ...` and exited 2, not 1 with `provider failed`. The failure arrives as reply text, so
`ProviderError` never fired on 0.1.4 (#251). On 0.1.5 the same step exits 1 with `provider failed`. Smokejack's
`error_handling_bad_key` step checks this.

## 10. Smaller notes

- `output_type` does not send the schema to the model. You must write the JSON shape in `instructions`, and
  a small model may still answer in prose or call a tool instead (`structured_output.py` failed three
  different ways in three runs).
- `instructions` replaces the system prompt instead of adding to it.
- A model that is told no tools exist can still answer with OpenMinion's tool-envelope format
  (`{"tool_calls":[]}` or `[system: UNEXECUTABLE_TOOL_ENVELOPE]`), and the reply is then blocked or unusable.
- `Agent.run_stream` is synchronous and takes a callback; it is not an iterator.

## Cortensor note

The Cortensor documentation points to a Discord invite (`discord.gg/cortensor`) that was invalid when we
tried it in mid-October 2026. A builder who gets stuck on setup has no working place to ask. We did not run
the Cortensor provider (no node was available); all model calls in this project went through OpenRouter.
## 11. What changed from `0.1.11` to `0.1.25` (and the 3 fix PRs we landed)

- **Undeclared `@tool` risk metadata (`0.1.11`, `#284` → `#464` → merged PR `#514`):** After our `#284` report, upstream PR `#367` (in `0.1.11`) required declared risk metadata for temporary SDK and handoff tools instead of guessing from tool-name substrings. That made the official `examples/sdk/tool_agent.py` pause on confirmation because `lookup_order` had no `min_scope="READ_ONLY"`. Smokejack bisected the change to `0.1.11`, we filed `#464`, and our **PR `#514`** fixed the example + added regression tests (merged 6 Nov; `tool_agent` passes in `14.2s` on `0.1.25`).
- **Handoff confirmation UX & `--approval deny` bug (`#526` → merged PRs `#656` & `#728`):** Because `Handoff` tools still trigger `REQUIRE_CONFIRMATION` (`UNKNOWN_REVERSIBILITY`) on `0.1.15`–`0.1.25`, `examples/sdk/delegation.py --mode handoff` exited `0` without explaining why the handoff paused, and `--approval deny` misreported ordinary answers as denials. We filed `#526` and landed **PR `#656`** (clear handoff pause explanation, now visible in our `0.1.25` evidence) and **PR `#728`** (accurate handoff denial reporting + runtime tests, merged 13 Nov).
- **Model catalog drift (open PR `#921`):** Retired Gemini 2.5 OpenRouter targets remained in the brain catalog; we opened **PR `#921`** to migrate them (`18/18` hosted CI checks green).
- **MCP policy defaults:** Even on `0.1.25`, an un-annotated MCP tool like `exec_task` still defaults to `WRITE_SAFE/medium` rather than `POWER_USER/high+dangerous`, reinforcing why `smokejack gate`'s heuristic disagreement table and `tool_risk_overrides` remain directly useful to builders.
