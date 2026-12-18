# Building Blocks Tested

OpenMinion Python SDK 0.1.27, Python 3.12, Linux.

## Used and worked

- `Agent` facade: construction with `config_path`, `instructions`, `tools`,
  and an explicit `session_id` worked as documented.
- `@tool` decorator: typed Python functions became model-callable tools.
  Recording calls inside the tool body gave evidence the model cannot fake.
- `AgentRunResult`: `text` and `run_id` were present on every run, including
  echo runs, which made per-task evidence easy to attach.
- Per-run `timeout_seconds`: accepted on every task run.
- Echo provider: `openminion config init --provider echo` produced a working
  credential-free runtime. Useful for CI smoke tests.
- Provider catalog: `openminion setup --list-providers` clearly lists the
  credential environment variable per provider, including Cortensor Portal
  and the direct Cortensor Router.
- `Handoff`: constructed and wired, but in earlier real-model runs the peer
  tool was never recorded as called. Iteration 2 forces the delegate tool
  by its resolved name on the host and forces `lookup_record` by name on
  the peer, and the peer must return a tool-only record token. The rerun
  result is recorded in the submit pack, pass or fail.
- `subagent`: a bounded child agent with one tool completed its task and
  the tool call was recorded the same way as a main-agent call.
- `run_stream`: the `on_delta` callback fired during a tool task, so the
  checker can require deltas above zero plus the recorded call.
- Typed `output_type`: a pydantic verdict model came back as a typed
  output object. Invalid replies raise `AgentOutputValidationError`, which
  the suite records as a failed task instead of crashing.
- `MemoryBundle` and `OpenMinionConfig`: JSON and dict roundtrips kept
  items, metadata, and `default_agent` exactly.
- `APIRuntime.from_config_path`: `tool_inventory_report` listed the
  registered tools and `runtime_posture` returned a dict, both without a
  model call. Useful judge-facing diagnostics.

## Broke or surprised us

1. Custom OpenAI-compatible endpoint check failed with
   `InvalidURL: Invalid port: ':1]'` when the shell exported a `no_proxy`
   value containing IPv6 entries such as `[::1]`. Clearing `no_proxy` changed
   the failure, which points at proxy environment parsing in the HTTP layer.
   Reproduce: export a `no_proxy` containing `[::1]`, then run
   `openminion setup --no-chat --provider custom-openai-compatible
   --base-url https://example.com/v1 --model x --check-provider`.
   Expected: provider check reaches the endpoint or reports a clean HTTP
   error. Actual: `InvalidURL` before any request.
2. Zero-key custom endpoints still require a credential. Setup refuses a
   custom OpenAI-compatible endpoint without `OPENAI_COMPATIBLE_API_KEY`,
   even when the endpoint needs no key. A documented `--no-credential` path
   would help local and free endpoints.
3. Session recall across separate `Agent` instances with the same
   `session_id` did not recall a code word seeded in the previous instance
   in our run. Keeping one `Agent` for the suite is the workaround we ship.
   If cross-instance resume is intended, the quickstart should show it.
4. Echo runs report `inference_steps` and a run id even though no model is
   called, and forced tools are not executed under echo. The docs do warn
   that echo cannot prove tool use, but the metadata still looks like a real
   run at a glance. An explicit `provider_is_model: false` marker in result
   metadata would prevent false confidence.
5. Clearing `no_proxy` entirely breaks localhost providers. With an empty
   `no_proxy`, requests to a local OpenAI-compatible bridge at 127.0.0.1
   went through the shell HTTP proxy and every turn timed out with no
   request reaching the bridge. Setting `no_proxy=127.0.0.1,localhost`
   fixed it. Combined with finding 1, proxy handling is the sharpest
   onboarding edge we hit: IPv6 entries crash setup, an empty value hangs
   local endpoints.
6. Free-tier rate limits shape suite design. One task turn sends several
   provider calls with large tool context, so a twelve-task suite hits
   input-token-per-minute limits on a free tier. The suite ships a
   `--task-delay` flag to space tasks instead of failing them.
7. Doctor warns about a missing identity bundle on a fresh setup. The
   remediation is clear, but a first-time builder cannot tell whether the
   warning blocks qualification. A severity note in doctor output would help.

## Not tested

- Cortensor Portal and Gemma4: no access during the build window. Portal is
  optional for qualification, so the suite runs against any configured
  provider and the same checks apply when Portal access is available.
- Cortensor Portal streaming and native tool calls: listed as experimental
  in the provider catalog, not exercised without Portal access.

## Real-model runs, 17 Dec 2026

- Nemotron 3 Ultra 550B through NVIDIA NIM, OpenMinion 0.1.27, twelve
  tasks: first run 7/12, second run 8/12 after harness fixes. SDK probes
  4/4 in both runs.
- Session recall failed with a shared `session_id` alone and passed once
  the second turn used `resume=True`. Same session id is not continuity;
  resume is the switch. This is the sharpest SDK finding in the suite.
- Structured JSON verdict failed as prose first, then passed with an exact
  shape example in the prompt. Typed `output_type` passed once and failed
  once with `AgentOutputValidationError` when the model returned extra
  fields. Typed output is stricter and less forgiving than prompt JSON.
- Evidence citation and tool recovery failed with zero recorded tool
  calls: the model answered lookup questions from memory. The checker
  caught it because evidence lives in the tool, not the reply.
- Streaming passed with 28 deltas and a recorded tool call. Subagent
  arithmetic passed. Tool chain passed with the exact sequence.

8. `forced_tools` is `list[str]`, and objects fail silently. Passing
   decorated tool objects instead of names raised no error at Agent
   construction, and forced lookup tasks then answered from memory with
   zero recorded calls. A type check or a warning for non-string entries
   would have caught this at construction. This was our harness bug, found
   by reading the installed 0.1.27 signature, and the fix is names only.
9. Guessable lookup answers defeat evidence tasks. Release status values
   such as current and superseded are easy for a model to answer from
   memory. Record tokens that exist only in tool results make the
   recorded call the only path to a passing reply.


## Iteration two findings, 17 Dec 2026

- forced_tools takes tool names as strings. Passing tool objects never
  matches a registered name, so forced tasks could answer from memory with
  zero recorded calls.
- Guessable lookup answers prove nothing. Record tasks now require citing
  an unguessable token that only lookup_record returns, with the exact
  recorded call checked outside the model.
- The generated delegate tool transfer_to_release_checker is classified as
  a write with unknown reversibility. The default action policy asks for
  confirmation, so the peer never runs in a headless harness. A narrow
  auto rule for that one tool name fixes it; every other tool keeps the
  operator policy.
- Replies arrive prefixed with "openminion: ". Structured output checks
  strip that runtime prefix before parsing one bare JSON object.
- Qwen4-35B-A3B via NVIDIA NIM, OpenMinion 0.1.27: gap subset 5/5 twice,
  full suite 12/12, SDK probes 4/4. Tests: 26 passed.
