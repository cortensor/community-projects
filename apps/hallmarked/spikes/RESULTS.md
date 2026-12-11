# Spike results

Statuses: `confirmed` / `changed` / `not found` for facts; `worked` / `worked with workaround` /
`failed` / `not supported` / `not run: <reason>` for runs. File references are to
`openminion` tag `v0.1.25` (commit `19ec40cd`) unless stated.

## Summary for plan 2

All runs used OpenMinion 0.1.25 on Linux. No live model ran: no provider keys were set, and the
local Ollama model fails inside OpenMinion (S2). Every "worked" below is **echo only** unless it
says otherwise.

| Block | Role in Hallmarked (spec section 10) | Outcome | Evidence |
|---|---|---|---|
| Execution | every worker and judge turn is `Agent.run` | worked (echo); fresh home needs `openminion config init` first | S3 |
| Models | multi-provider roster incl. Portal `oss-20b` | not run: no keys; Ollama failed (thinking-model check, system-message order #483) | S2 |
| Structured output | `output_type=Review` | worked via first-object recovery; fails if another JSON object comes first; `list[...]` returns characters silently | S3, S7 |
| Separate-process workers | one process + `OPENMINION_HOME` per worker | worked (echo): no collisions, concurrent | S4 |
| Skills | rubric `SKILL.md` used by workers | worked (echo) after `skill ingest` + `skill admit` with verification flags, only when the message names the skill | S5 |
| Memory | lessons from failed checks | not made to work with default config: pinned block stored but never reaches the turn (`memory_dynamic_retrieval_enabled=false` untried) | S5 |
| Tasks | scheduled canary | create worked; runs need the daemon (not started) | S5 |
| MCP | publish Hallmarked tools; second agent as client | custom `@tool` publishing not achieved (entry-point registrar path untested); built-in tools publish and the OpenMinion client calls them; policy still gates calls | S6 |
| Delegation (`Handoff`) | probe | `ok: True` hard-coded; known as #774 | S7 |
| Diagnostics | `doctor` preflight in every bundle | worked: `doctor --json` gives clean JSON on stdout | S1, S2 |

**Spec facts that changed or were added:** `Agent` has two more parameters
(`subagent_context`, `delegated_memory_request`); `examples/sdk/` has four more examples;
`OPENMINION_HOME` is a home folder (config at `$OPENMINION_HOME/.openminion/agents.json`); the SDK
does not default a missing config; `list[...]` output types are coerced with `list(text)`; Gemma
is not in the SDK.

**Decisions plan 2 needs:**
1. Worker model: one process per worker, own `OPENMINION_HOME`, `config init` at start (S4).
2. Rubric skill: ingest and admit into each worker home, and name it in the worker message; keep
   the rubric text in `instructions` as well until a live run shows the skill changes output (S5).
3. Memory: use the fallback (lessons in the prompt); memory was not made to work, not shown broken (S5).
4. Offline SDK tests: possible with `echo`, but the test review must be the only JSON object and
   under 12,000 characters (S3). This rests on prose-wrap recovery, promised only for 0.1.x
   (`API_COMPATIBILITY.md:85-87`): pin the OpenMinion version.
5. Output parsing: keep Hallmarked's own strict `parse_review` on `result.text` as the source of
   truth; treat `result.output` as a convenience (S3, S7).
6. MCP: try the entry-point tool registrar first; fall back to a small standalone MCP server;
   OpenMinion stays the client (S6).
7. Portal: concurrency 1, as planned; untested here.
8. Blocking input: at least one working live provider (keys, or an Ollama model whose template
   accepts OpenMinion's message order) before any "works" claim leaves "echo only".

## S1. Install and version facts

| Fact | Status | Evidence |
|---|---|---|
| Released version | 0.1.25 (latest on PyPI, 2026-12-06) | `uv tool install openminion`; `openminion --version` |
| Installed wheel equals tag `v0.1.25` | confirmed | `diff -rq` of `src/openminion` vs site-packages: only README and data files differ |
| Spec's reading commit `a9a798c` vs release | `a9a798c` is 17 commits after `v0.1.25`, no changes under `src/` | `git rev-list --count v0.1.25..a9a798c`; `git diff --stat v0.1.25 a9a798c -- src` empty |
| `Agent(instructions, output_type, runtime, config_path, agent_id, model, tools, forced_tools, handoffs, name, session_id, ...)` | confirmed, plus `subagent_context`, `delegated_memory_request` | `api/agent.py:69-84` |
| `Handoff` tool always returns `ok: True`, no approval callback passed | confirmed by reading | `api/handoff.py:168-181` (`handoff.target.run(message)`; `return {"ok": True, ...}`) |
| `TASK_CONTEXT_MAX_CHARS = 12_000` | confirmed | `modules/brain/constants.py:21` |
| Portal preset: openai adapter, `https://api.cortensor.app/v1`, `CORTENSOR_API_KEY`, `oss-20b`, 480 s | confirmed | `modules/llm/setup_catalog.py:128-141` |
| Portal not retried; simultaneous requests can give `502 router_v4_correlation_mismatch` | confirmed | `docs/getting-started.md:290-297` |
| GitHub tools `github.fetch_pr`, `fetch_diff`, `post_pr_review` | confirmed (also list_prs, fetch_checks, fetch_comments, merge_pr, commit_files, create_release, workflows) | `tools/github/plugin.py:56`, `:194` |
| `examples/sdk/` contents | changed: also `application_runtime.py`, `error_handling.py`, `provider_switching.py`, `tool_agent.py` | `ls examples/sdk` |
| `output_type` validated after the fact, first `{...}` only, no schema sent | confirmed by reading: `model_validate_json(text)`, then `_extract_json_object` returns the first decodable JSON object only; no `model_json_schema` use in `api/` | `api/agent.py:253-284`, `:443-456` |
| Non-pydantic `output_type` | new: coerced with `output_type(text)`; for `list[X]` this would be `list(text)` | `api/agent.py:280`; run in S3 |
| `OPENMINION_HOME` | confirmed; it acts as the home folder: config lands in `$OPENMINION_HOME/.openminion/agents.json` | `base/constants.py:3`; `openminion config init` output |
| `run_stream` events `tool_started`, `tool_completed`, `status`; `budget_event` | `budget_event` emitted from brain loop, not `api/` | `modules/brain/loop/tools/engine.py`; run in S3 |
| `subagent(parent, ...)` | confirmed; `timeout_seconds`, `deadline_iso`, memory grant params | `api/handoff.py:250-262` |
| Permission modes | confirmed values `default`, `readonly`, `auto` (`BYPASS = "auto"` alias found) | grep of `src/openminion` |
| `approval_callback` | confirmed on `Agent.run` | `api/agent.py:294` |
| `echo` provider is the default | confirmed | `openminion doctor --json`: `"provider": "echo"`, 22 ok, 3 warn, 0 fail |
| `openminion mcp serve`, daemon `POST /v1/turn` | present | `cli/commands/mcp_parser.py`, `api/server/streaming.py` |
| Tasks `NotImplementedError` paths | present | `modules/task/runtime/lifecycle_schedule.py`, `modules/task/cron_payloads.py`, `modules/task/runtime/lifecycle_models.py`; detail in S5 |
| Gemma anywhere in the SDK | not found | `grep -ri gemma src/openminion` |
| Turns above 12,000 chars return a clarifying question | changed: a canned refusal (`This request is too long to start as a task ...`) returned as a completed run, not a clarifying question; known as #804 | S3 case 5 |
| Shared-runtime `@tool` turns serialised by a registry lock | not yet checked | S4 |
| `doctor --json` output | stdout is clean JSON; INFO logs go to stderr | `openminion doctor --json 2>err >out` |

Providers offered by `openminion setup --list-providers`: openai, anthropic, openrouter,
ollama (local, no credential, `http://127.0.0.1:11434`), cerebras, groq, cortensor-portal,
cortensor-router (direct, `http://127.0.0.1:8080`), minimax, kimi, zai, zai-coding, deepseek,
qwen-dashscope, gemini, xai, mistral, together, custom OpenAI- and Anthropic-compatible.

## S2. Provider quick-starts

Isolated `OPENMINION_HOME` per provider under `/tmp/om-spike/`.

| Provider / model | Command | Outcome | Evidence |
|---|---|---|---|
| `echo` | `openminion run "hello"` | worked: prints `openminion: hello`, exit 0, 13.0 s wall time (cold start) | |
| `echo` | `openminion doctor --check-turn --json` | worked: ok=25 warn=3 fail=0 | warns: identity profile missing, untrusted-content boundary posture, security summary |
| `ollama` / `hf.co/HauhauCS/Qwen3.5-9B-...:Q4_K_M` (local, thinking + tools capable) | `openminion setup --no-chat --provider ollama --model <m> --check-provider` | failed: `provider.connection_smoke: ollama response did not include text or tool calls` after 39.8 s | Root cause reproduced with curl: the smoke check sends `max_output_tokens=128` (`cli/commands/doctor.py` ~line 893, mapped to Ollama `num_predict` at `modules/llm/providers/ollama/adapter.py:280`); the model spends all 128 tokens thinking and returns `content=''`, `done_reason=length`. Same prompt with `num_predict=1024` or `think:false` returns `ok`. Rough edge: smoke check is unusable for thinking models. Also its remediation text prints a literal `{model}` placeholder. |
| same Ollama model | `openminion run "Reply with the single word: ok"` | failed: exit 2, `PROVIDER_ERROR ... ollama request failed with HTTP 500: ... raise_exception('System message must be at the...` | Model template rejects any request with two system messages or a non-leading system message (reproduced with curl: two system messages → same error; one leading system message → `ok`). Inferred, not captured: OpenMinion's turn sends more than one system message or a non-leading one. Not yet checked with a model whose template allows several system messages (e.g. `llama3.1`, the preset's recommended model; pulling it is a 4.7 GB download, not done). |
| openai, anthropic, openrouter, groq, cerebras, gemini, deepseek, mistral, together, xai, others | — | not run: no key | no `*_API_KEY` set in the environment |
| `cortensor-portal` / `oss-20b` | — | not run: no key | `CORTENSOR_API_KEY` not set |
| — (home `/tmp/om-spike/home2`) | `openminion run` with `daemon_auto_start=true` (default) | side effect: left a persistent `openminion.daemon serve` process for the home (`/tmp/om-spike/home2`) running ~2 h until stopped with `openminion daemon stop` | Hallmarked workers do not call `openminion run` (they use `Agent.run` in-process) |

Consequence for plan 2 so far: no live provider works on this machine yet. `echo` works for
offline paths.

## S3. `echo` provider with `output_type`

Script: `spikes/s3_echo_output_type.py` (provider `echo`, `output_type=hallmarked.models.Review`).
Run: `uv run --no-project --with openminion==0.1.25 --with-editable ./ python spikes/s3_echo_output_type.py`.

| Case | Outcome | Note |
|---|---|---|
| Fresh `OPENMINION_HOME` without `config init` | failed: `ConfigManagerError: config file not found: <home>/.openminion/agents.json` | The SDK does not default; callers must run `openminion config init` (or pass `config_path`/`runtime`) first. |
| 1 valid review JSON (control) | worked: returned `Review` with 1 finding | `echo` replies `openminion: <user text>`, so the whole reply is not JSON; validation succeeds only through the first-object recovery (`api/agent.py:263-271`). |
| 2 review wrapped in prose | worked: returned `Review` | Same recovery path. |
| 3 a small JSON object before the review | failed: `AgentOutputValidationError` (validated `{"note": "draft"}`, missing fields) | Bug candidate 2 reproduced: `_extract_json_object` returns the first decodable object only (`api/agent.py:443-456`), so a valid later object is never tried. |
| 4 top-level list, `output_type=Review` | failed as expected: the first finding object is recovered and fails `Review` | No way to return a list through a pydantic model. |
| 5 13,201 characters then a valid review | failed: reply is `This request is too long to start as a task: it has 13,201 character…`, then `AgentOutputValidationError` | Confirms the reported fact: turns above `TASK_CONTEXT_MAX_CHARS` (12,000) get a canned refusal that then fails output validation. |
| 6 top-level list, `output_type=list[Finding]` | **silent wrong result**: returned a `list` of 157 single characters (`['o', 'p', 'e', ...]`), no exception | New bug: non-pydantic `output_type` is coerced with `output_type(text)` (`api/agent.py:280`); `list[Finding]("...")` is `list(str)`. Worse than candidate 2: the caller gets a wrong value instead of an error. |
| `result.stats` (case 1) | `{'input_tokens': 0, 'output_tokens': 0, 'cache_read_tokens': 0, 'llm_calls': 4, 'tool_calls': 0, 'tool_errors': 0, 'duration_ms': 179}` | One `echo` turn counts 4 LLM calls. |

Consequence for plan 2: the real `Agent` path can be tested offline with `echo` (spec section 13
confirmed), but only because of the first-object recovery: an offline test review must be the
only JSON object in the text, and stay under 12,000 characters. Workers must not use a list
`output_type`.

## S4. Separate-process workers

Scripts: `spikes/s4_worker.py`, `spikes/s4_two_workers.py` (two processes started together,
`OPENMINION_HOME` per worker, own session id, provider `echo`).

| Check | Outcome |
|---|---|
| Both processes exit 0 | worked |
| Each output contains its own text and not the other's | worked |
| Each home contains only its own session (other worker's session id in none of its 20 files) | worked |
| Turns overlapped in time (true concurrency, not serialised) | worked: overlapped; 1.89 s and 1.87 s per worker including startup |
| Default home `~/.openminion` untouched | worked: not created, not changed |
| Same check on a live model | not run: no working live provider on this machine (S2) |
| Shared-runtime `@tool` turns serialised by the tool registry lock (reported fact) | not checked: plan 2 uses one process per worker, so this path is not on its critical route |

Consequence for plan 2: one process per worker with its own `OPENMINION_HOME` (after
`openminion config init`) shows no shared-state collision on `echo`. Needs one confirming run on
a live provider before the claim is "works" rather than "echo only".

## S5. Skills, memory and tasks

Isolated home `/tmp/om-spike/home-skill`, provider `echo`. Skills, memory and tasks are not
`Agent` constructor arguments (`api/agent.py:69-84`); each attaches through the home's stores,
written by CLI commands.

**Skills: worked when the skill is named; echo only.**

| Step | Outcome | Evidence |
|---|---|---|
| `openminion skill ingest --file <dir>/SKILL.md --scope global --trust trusted_local` | worked, state `pending admission`; parse warnings `h2_flattened_into_parent` for our `##` sections, `companion_metadata_unavailable` | |
| `openminion skill admit --skill-id hallmarked_code_review --version-hash <h> --expected-active-version-hash none --target-status verified --reason spike` | failed: `status.requires_verification` | needs the three verification flags |
| same plus `--verification-check manual_review --verification-result passed --verification-evidence-ref <ref>` | worked: `verified`, active | `none` for "no active version" is a magic string (`modules/skill/cli_admission.py:38`) |
| `Agent.run("Review this diff.")` | skill not selected | `working_state.active_skill_id` null |
| `Agent.run("Use the hallmarked-code-review skill to review this diff.")` | skill selected | telemetry `skill.shortlisted`, `skill.prerouting`, `skill.selected`; `skill_runs` row; `working_state.active_skill_id = hallmarked_code_review`; marker found in `context.manifest.created` events. Selection is by intent/name matching (`modules/brain/bootstrap/skill/pipeline.py:515`, `:549`). |
| Visible from Python | no: `AgentRunResult.run_state` is empty; only the home's SQLite stores show it | `spikes/s5_skill.py` |

Consequence for plan 2: ingest and admit the rubric skill into each worker home, and name it in
the worker's message. Whether its text changes a live model's output is not shown by `echo`.

**Memory: not made to work with the default config.**

| Step | Outcome | Evidence |
|---|---|---|
| `openminion memory blocks pin active_mission "LESSON-MARKER-42 ..." --agent-id openminion` | failed: `--sqlite <path> is required when no factory override is set` | does not derive the store from `OPENMINION_HOME` |
| same with `--sqlite $OPENMINION_HOME/.openminion/memory/memory.db`, then again with `.../state/brain/memory.db` | stored (`ok: true`, row in `sophiagraph_memory_blocks` of each db) | |
| New process `Agent.run("What is the current mission?")` | block not used: `openminion status context-trace --session <id> --json` shows `memory_block_refs: []` and memory bucket `total_available: 0` on every trace | `spikes/s5_memory.py`. Not found: which store, scope ids or config the turn reads blocks from. Untried: the default `agents.json` has `runtime.memory_dynamic_retrieval_enabled: false`; no positive control (a block known to reach a turn) was run. |

Consequence for plan 2: use the spec's fallback (lessons file passed in the prompt). Memory
stays a probe target in plan 4.

**Tasks: create worked; runs need the daemon.**

| Step | Outcome | Evidence |
|---|---|---|
| `openminion cron create --instruction "canary tick TASK-MARKER-7" --every-ms 60000 --name s5-canary --json` | worked: task stored, `enabled: true` | `scheduler.state: degraded`, `reason: daemon_identity_mismatch`, note "Runs will only execute while the OpenMinion daemon is running" |
| `openminion cron run --job-id <id> --json` | queued only: `state: queued`, `started_at: null`, `output: {}` | nothing executes without the daemon |
| Daemon-hosted run | not run: would leave a long-running service; tasks are first in the spec's cut order | |
| `NotImplementedError` paths | present for cron on linked tasks and several lifecycle hooks | `modules/task/runtime/lifecycle_models.py:199, 244-256`; `modules/task/runtime/lifecycle_schedule.py:244` (payload replacement) |

Consequence for plan 2: none (canary scheduling belongs to plan 4); fallback per spec is system
cron.

## S6. MCP publishing

Server home `/tmp/om-spike/home-mcp`, client home `/tmp/om-spike/home-client`, provider `echo`.

| Step | Outcome | Evidence |
|---|---|---|
| `openminion mcp serve` with default config | publishes nothing: raises `runtime.mcp_publish must be enabled with visible tools` | `cli/commands/mcp.py:741-761`; `runtime.mcp_publish.enabled` defaults to `false` (`base/config/mcp.py:501-525`) |
| Set `runtime.mcp_publish = {enabled: true, include_tools: []}` in `agents.json`; raw JSON-RPC `initialize` + `tools/list` over stdio | worked: server `openminion 0.1.25`; 181 tools listed, including `exec.run`, `file.write`, `git.commit`. `tools/call` keeps policy: `exec.run` and `file.write` return `Denied by policy: operation requires explicit confirmation` (`isError: true`, nothing written), while `file.mkdir` executes (directory created). | Rough edge: an empty `include_tools` publishes every runtime tool, not none (`tools/mcp/server/published.py:427-430`); calls run through the normal registry and policy path (`published.py:447-497`). Transport is stdio only. |
| `include_tools: ["time.*"]` | worked: 9 `time.*` tools published | |
| Client: `openminion mcp add spikesrv --trusted --env OPENMINION_HOME=<server home> --command <openminion> mcp serve` | worked; the `--` form from the help text (`--command ... stdio command after --`) is rejected: `unrecognized arguments: -- ...` | Rough edge: help text and argument parsing disagree |
| `openminion mcp browse spikesrv` | worked: lists the 9 tools with schemas and posture | |
| `openminion tools run mcp.spikesrv.openminion_tool_time_now --json '{}' --runtime-source inproc` | worked: `ok: true`, `verified: true`, returns UTC and unix time | Client tool names are flattened (`mcp.<server>.openminion_tool_time_now`; the dotted remote name gives `tool_not_found`). Posture changes across the hop: remote `READ_ONLY` / `read_only` becomes client `WRITE_SAFE` / `local_mutation` (stricter, not unsafe). |
| Publish a custom Python `@tool` (Hallmarked's own tool) through `mcp serve` | not found through the routes tried, and one route is untested: `mcp serve` publishes the runtime registry only; `scaffold tool` writes into OpenMinion's own source tree (`src/openminion/tools/`); `scaffold plugin` produces a message-hook plugin (`on_message`/`on_response`), not a tool provider; authored tools have no create command (`toolctl` lists/promotes only). Untested: `APIRuntime` loads tool plugins from the entry-point group `openminion.modules.tool.runtime.plugins` (`ToolModuleRegistrar`; `api/core/infrastructure.py:162-175`, `modules/tool/runtime/plugins.py:18-62`), so a separately installed package may be able to register tools that `mcp serve` then publishes. | `openminion scaffold tool|plugin`, `openminion toolctl --help` |
| A second `Agent` calling the tool through MCP | not run: `echo` makes no tool calls and no live provider works here (S2) | |

Consequence for plan 2/4: publishing `request_verified_review` and `verify_bundle` through
`openminion mcp serve` was not achieved; the entry-point registrar route is the next thing to try,
and the spec's fallback (a small standalone MCP server) remains available. OpenMinion as the MCP
client works. Always set
`include_tools` explicitly when enabling `mcp_publish`.

## S7. Bug candidates and issue drafts

Duplicate searches: `gh issue list --repo openminion/openminion --state all --search "<q>"` for
`output_type list`, `structured output first JSON object`, `_extract_json_object`, `output_type`,
`handoff ok`, `ollama thinking`, `ollama empty response`, `connection check thinking`,
`mcp_publish include_tools`, `System message must be at the beginning`, `list(text)`,
`generic output_type`, `coerce output`, `num_predict`, `max_output_tokens 128`, `doctor ollama`,
`mcp serve publishes`, `publish all tools`, `multiple system messages`, `Agent provider per agent`,
`subagent deadline` (2026-12-06), and `gh pr list --repo openminion/openminion --state all --search "<q>"` for
`output_type list`, `_coerce_output`, `TypeAdapter`, `ollama think`, `num_predict`, `connection check`,
`mcp_publish`, `include_tools`, `12,000 characters`.

| Candidate | Reproduced? | Duplicate? | Draft |
|---|---|---|---|
| 1. `Handoff` reports `ok: True` on failure; no approval/timeout/cancel passed | partly: `ok: True` is hard-coded and `run_state` is passed through; a target that raises propagates the exception (not `ok: True`); a target that refuses an over-long task returns `ok: True` with `run_state: completed`, because the runtime itself reports the refusal as completed. Approval drop not shown (needs a tool-calling model). `spikes/bug1_handoff_ok.py` | **yes: #774** ("Handoff cannot bound or approve the delegated target run") | none |
| 2A. Recovery tries only the first JSON object | yes, with control (`spikes/bug2_structured_output.py` case A) | **yes: open PR #738** ("scan all balanced JSON object spans in Agent._coerce_output"); related #567, #803. First-object-only is the documented 0.1.x behaviour (`API_COMPATIBILITY.md:85-87`). | none |
| 2B. `output_type=list[Model]` silently returns a list of characters | yes, with control (case B) | none found | `spikes/issues/output-type-list.md`; **filed as openminion/openminion#1004** (2026-12-06, user approved) |
| 3. No public per-agent provider choice | still applies by reading: `Agent.__init__` has no provider parameter (`api/agent.py:69-84`) | none found | not drafted (no script) |
| 4. `subagent()` deadline converted to a fixed duration once | still applies by reading: `_bounded_timeout_seconds(timeout_seconds, deadline_iso)` at creation (`api/handoff.py:294`) | none found | not drafted (no script) |
| 5. Long prompts get a canned reply that then fails output validation | yes (S3 case 5: `This request is too long to start as a task: it has 13,201 characters`) | **yes: #804** ("... over 12,000 characters returns a canned 'restate the task' reply as a completed run") | none |
| New: Ollama connection check fails for thinking models | yes, root cause with curl (S2) | none found; related #898 | `spikes/issues/ollama-thinking-connection-check.md` |
| New: Ollama turn HTTP 500 "System message must be at the beginning" | yes (S2) | likely #483 (memory and self-awareness system segments emitted after the user turn); cause inferred, request not captured (S2) | none; S2 output could be added to #483 as a second symptom |
| New: empty `mcp_publish.include_tools` publishes all 181 tools | yes (S6) | none found (issues and PRs) | `spikes/issues/mcp-publish-empty-include.md` (rewritten after review: policy still gates exec/write; not a security report); **filed as openminion/openminion#1005** (2026-12-06, user approved) |

Filed with the user's yes: #1004 (output_type list), #1005 (mcp_publish empty include_tools). Nothing else has been filed, commented or posted; each remaining draft needs the user's explicit yes.
