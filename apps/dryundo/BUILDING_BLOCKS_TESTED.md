# Building blocks tested

Package: `openminion==0.1.27`, imported as `openminion.__version__`. Python 3.12. No Groq, OpenRouter, or Cortensor key was set, so every live-model sentence below is "not run". Echo, the tool decorator, sessions, subagent construction, handoff naming, structured-output failure, and `openminion doctor` were run.

The pytest file `tests/test_sdk.py` repeats the SDK checks. Doctor output is `runs/doctor/doctor.json` and `runs/doctor/doctor-check-turn.json`. The echo receipt is `runs/e2e/replay-trace.json`.

## Agent

`Agent` is keyword-only. Passing `runtime` and `config_path` together raises `ValueError: runtime and config_path cannot be used together`. A tool that is not a `@tool` function raises `TypeError` naming `openminion.tool`.

`config init --provider echo` creates one profile named `openminion`, not `echo`. `Agent(agent_id="echo")` then fails with `Unknown agent profile 'echo'. Valid profiles: 'openminion'`.

An echo turn with `forced_tools=["ping_tool"]` returned `tool_calls_count` `"0"` (a string, not an int), `provider` `"echo"`, `model` `"brain-orchestrator"`, and text starting with `openminion:`. The Python function was not called. Repro: `tests/test_sdk.py::test_echo_forced_tool_makes_no_call_and_session_is_pinned`.

`result.session_id`, `result.run_id`, and `result.thread_id` were populated. A real deny receipt in `runs/e2e/replay-trace.json` has `run_id` `0f70964d24fd404bb5b8a9dcae6a770d` and a `thread_id` of the form `dryundo-echo-…:…`. The echo text is `openminion: Decision deny for migration …`. The verdict was not taken from that text.

## @tool scopes

`inspect_schema` is `@tool(min_scope="READ_ONLY", idempotent=True)`. Its `tool_decl.min_scope` is `READ_ONLY` and `idempotent` is true.

`apply_migration` is `@tool(dangerous=True)` with no `min_scope`. `tool_decl.min_scope` is `None`, `dangerous` is true, `idempotent` is false. The decorator docstring says that shape is a local write the default policy confirms before running. We did not observe that pause on a live model, because echo never calls the tool.

Calling `apply_migration` with no grant returns `ok: false`. After `grant_apply`, it writes the real file. Repro: `tests/test_sdk.py::test_apply_tool_refuses_without_a_grant`.

## approval_callback

The public signature is `(tool_name, args, approval_id) -> bool`. In `services/brain/post_execution/mixin.py` the runtime wraps it: a plain return value is passed through `bool(...)` on the worker thread; an awaitable is bridged with `run_coroutine_threadsafe`. DryUndo's bridge is synchronous and blocks on `threading.Event`. Timeout, or any tool other than `apply_migration`, returns false. Repro: `tests/test_approvals.py`.

A browser Deny on the email-drop migration left the project file's SHA-256 unchanged (`runs/e2e/replay-trace.json`, `deny.file_unchanged: true`). That gate is DryUndo's, because echo never reached the callback. Not run: the same callback invoked by a model that actually calls `apply_migration`.

## session_id

The id we pass is the id we get back (`dryundo-echo-probe` in the test, `dryundo-echo-<project>` in the app). A second profile cannot reuse it. With two profiles in one config (`default_agent` required, or startup raises `multi-agent config requires explicit 'default_agent'`), the second turn raises:

`Session 'shared-sess' belongs to agent 'openminion', not 'groq'; use a new session_id for 'groq'.`

Repro: `tests/test_sdk.py::test_session_is_bound_to_the_agent_profile`. DryUndo therefore prefixes session ids with the provider.

The follow-up migration in the trace keeps that same session id and the verdict cites the earlier rule. The citation is the app ledger, not echo memory. Echo does not remember rules. The ledger is the record.

## output_type

`Agent(output_type=Verdict)` against echo raises `AgentOutputValidationError`. `raw_text` is `openminion: Say hello`. The SDK tries to recover a JSON object from prose first; echo has no JSON object, so validation fails. Repro: `tests/test_sdk.py::test_echo_structured_output_raises`.

`MigrationVerdict`, `RollbackPlan`, and `ReviewDecision` are the Pydantic models the live path would request. They were not filled by a model in this run. The replay verdict uses the same field names and sets `author` to `replay` beside them.

## subagent

`subagent(parent, name="rollback-author", ...)` shares the parent's runtime (`child._owns_runtime` is false) and has no `session_id` argument; the child gets its own random session id. `memory_posture="read"` raises `ValueError: developer subagent memory grants are not bound in v1`. Repro: `tests/test_sdk.py::test_subagent_rejects_memory_posture`.

Not run: `author.run(...)` against a model that returns `RollbackPlan`. The checksum proof does not trust that return value; `engine.test_rollback` executes the SQL.

## Handoff

`Handoff(target=Agent(name="reviewer"))` resolves to the tool name `transfer_to_reviewer`. Passing `name="reviewer"` resolves to `reviewer` instead. The prefix is only added when `Handoff.name` is empty. Handoff tools are built with `min_scope_default="WRITE_SAFE"` in `build_delegate_family_spec`, so they are confirmation-gated. Not run: a model actually calling `transfer_to_reviewer`. The reviewer is not on the Replay path, so the demo does not wait for a second confirmation that echo cannot perform.

## doctor

`openminion doctor --json` on a fresh echo config: summary `ok`, counts `ok: 22`, `warn: 3`, `fail: 0`, provider `echo`. Warnings:

- Identity profile is missing in IdentityCtl for agent `openminion`. Turns still run.
- External content surfaces are enabled and require explicit boundary wrappers.
- Security validate summary: critical=0, warn=1, info=14.

`openminion doctor --check-turn --message "doctor ping"` added a passing `agent.turn_smoke` (latency 156 ms, model `brain-orchestrator`, provider `echo`).

## Provider presets that were inspected, not called

`openminion setup --list-providers --json` lists `cortensor-portal` (`https://api.cortensor.app/v1`, model `oss-20b`, env `CORTENSOR_API_KEY`) and `cortensor-router` (`http://127.0.0.1:8080/api/v2/completions`). `SUPPORTED_PROVIDERS` in the runtime is `echo, openai, anthropic, claude, openrouter, cerebras, groq, ollama, cortensor`. `config init --provider` accepts `cortensor`, not `cortensor-portal`. A fresh groq block still sets model `llama-3.3-70b-versatile`. The HTTP 404 for that model was not re-checked; there was no `GROQ_API_KEY`.

## What we did not do

No live tool-calling turn, no measured Groq vs OpenRouter comparison, no upstream issue. Those are marked not run in `STATUS.md` and in the benchmark note.
