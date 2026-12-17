# SDK bug reports

**Status (2026-12-17):** report 7 is filed as [openminion/openminion#1258](https://github.com/openminion/openminion/issues/1258) and report 4 as [#1259](https://github.com/openminion/openminion/issues/1259). For report 1 the Ollama server-log evidence was added to [#725](https://github.com/openminion/openminion/issues/725#issuecomment-7808603070), and for report 3 the memory evidence to [#1080](https://github.com/openminion/openminion/issues/1080#issuecomment-7808604264). Report 5 is covered by #790/#802 and report 6 by #1021, so they are not filed again; report 2 is not filed yet. The per-wheel acceptance evidence is a separate thread, [#1217](https://github.com/openminion/openminion/issues/1217). Reports 1 to 3 were written from what Fixwatch's extractor hit on 2026-12-15; 4 to 7 come from the building-block probes and the summarize agent on 2026-12-16. The evidence files named here (the Ollama server log and the SDK's own `memory.db`) are local to the machine that ran the extractor and are not committed.

Setup for reports 1 to 3: `openminion==0.1.27` from PyPI, Python 3.12 via uv, Windows 11, Ollama 0.40.22 with `qwen3:8b` on an RTX 4050 (6 GB). Agent config written by `openminion setup --provider ollama --model qwen3:8b --no-chat`, with the two timeouts raised as in the README.

## 1. Ollama prompts are silently cut to about 2,000 tokens, and OpenMinion can't raise `num_ctx`

Related: openminion#725 ("Ollama: no way to set the context window (`num_ctx`)").

**Steps**

1. On a 6 GB GPU, run any `Agent(...).run(...)` with an Ollama provider whose prompt (SDK scaffold plus instructions plus user message) is over about 2,000 tokens. Fixwatch's `uv run fixwatch extract --issue 384` is one such run: about 1,000 tokens of issue text on top of the SDK scaffold.
2. Watch `%LOCALAPPDATA%\Ollama\server.log` (or `~/.ollama/logs/server.log`).

**Expected**

The full prompt reaches the model, or OpenMinion raises or warns that the prompt is larger than the model's context.

**Actual**

Ollama logs `msg="vram-based default context" total_vram="6.0 GiB" default_num_ctx=4096` at start, then for each long request:

```
level=WARN source=llama_server.go:350 msg="truncating input prompt" limit=2050 prompt=4168 keep=4 new=2050
```

During the extractor runs on 15 Dec, 109 of the 356 requests in that log were cut this way. Prompt sizes were about 4,100 to 9,600 tokens, and each was cut to 2,050, keeping 4 tokens from the start and dropping the middle, where the system scaffold, the instructions and the issue text sit. Nothing reaches the caller: `Agent.run` returns a normal reply and `result.stats` shows nothing unusual. On the first #384 run (before the 12k-context Modelfile; `data/extract_log.json` now holds a later rerun) the agent made 7 LLM calls with 15,529 input tokens in total (about 2,200 per call), called `read_fix` once, then answered in prose ("The bug has been confirmed and is in scope for a fix...") without ever calling `try_check`. That reply reads like a model that never saw its instructions, which fits the truncation. We count it as a symptom of this report, not as a separate SDK bug.

The SDK has no way to pass the value: `OllamaProviderConfig` (`openminion/base/config/providers.py`) has no `num_ctx` field, and the Ollama adapter (`modules/llm/providers/ollama/adapter.py`) sends only `temperature`, `top_p`, `num_predict` and `stop` in `options`.

**Version**

openminion 0.1.27, Ollama 0.40.22.

**Workaround**

Bake the context into a model and point OpenMinion at it:

```
# ollama/Modelfile
FROM qwen3:8b
PARAMETER num_ctx 12288
```

```
ollama create qwen3-8b-12k -f ollama/Modelfile
```

Then set `providers.ollama.model` and `agents.openminion.model_connections.ollama.models` to `qwen3-8b-12k`. Earlier server logs on the same machine with a 12,288 context show no truncation.

**Suggestion**

Add `num_ctx` (or a generic `options` dict) to `OllamaProviderConfig`, and warn when the Ollama response reports fewer prompt tokens than were sent.

## 2. Ollama's default `tool_call_strategy: "fallback"` never shows the model the tool argument schema

No upstream issue found for the Ollama case.

**Steps**

1. Define a tool with typed arguments, for example `@tool(dangerous=True) def try_check(code: str, version: str) -> str`.
2. Run an `Agent` with that tool on an Ollama provider, leaving `tool_call_strategy` at its default.
3. Inspect the request sent to Ollama (or read `build_fallback_tool_call_instruction` in `modules/llm/providers/tool_calling/contracts.py`).

**Expected**

The model gets the argument names and types, either as a native `tools` payload or in the text instruction.

**Actual**

`OllamaProviderConfig.tool_call_strategy` defaults to `"fallback"`. The OpenAI, OpenRouter, Groq, Cerebras and Cortensor configs in the same file default to `"hybrid"` or `"native"`. With `fallback` the adapter sends no `tools` payload. It adds a text instruction instead, which lists each tool only as `- <name>: <description>` and asks for `{"tool_calls":[{"name":"<tool_name>","arguments":{}}]}`. The parameter schema is never shown. In Fixwatch the 8B model then had to write a multi-line Python script as an escaped JSON string inside free text. We saw code arrive escaped twice and scripts pasted into the reply instead of a tool call, and Fixwatch added two workarounds for that (`normalise()` and `run_reply_code()` in `fixwatch/extract.py`).

**Version**

openminion 0.1.27.

**Workaround**

Set `"tool_call_strategy": "hybrid"` under `providers.ollama` in `agents.json`. Hybrid sends native `tools` with the schema and still parses text tool calls as a backup.

**Effect**

Only #384 was re-run after the change, so this is one issue, not a measurement. `data/extract_log.before.json` holds the first run and `data/extract_log.json` the rerun; the other three logged issues (#446, #474, #478) are identical in both files because they were not re-run. Before (default context and `fallback`): NO_RUNNABLE_REPRO after 7 LLM calls, 15,529 input tokens and 3.7 minutes. The agent's one tool call was `read_fix`, and it never called `try_check`. After (the README setup: the 12k Modelfile, `hybrid` and memory off): 16 LLM calls, 83,466 input tokens and 16.7 minutes. All 3 tool calls were `try_check` runs on 0.1.10, and each exited 1 with `ConfigManagerError: config file not found` and no `BUG:` line, so the result is CANNOT_REPRODUCE. The agent did start calling the tool, but because the context window and memory setting also differ between the two runs, we can't credit that to `hybrid` alone, and the yield is still 0.

**Suggestion**

Default Ollama to `hybrid`, or include each tool's parameter schema in the fallback instruction.

## 3. With `memory_enabled` on, post-completion critiques from one run are fed into unrelated runs

Related: openminion#1080 (a stored `post_completion_critique` pushes facts out of the memory block) and #925 (an over-length critique voids a valid closure verdict).

**Steps**

1. Leave `runtime.memory_enabled` at its default (`true`).
2. Run the same agent on several unrelated tasks, each with its own `session_id`. Fixwatch ran `fixwatch extract` on #384, #446, #474, #478 and a few earlier probes, with `session_id="fixwatch-extract-<issue>"`.
3. Open `<OPENMINION_HOME>/memory/memory.db` read-only and run `select scope, type, count(*) from memory_records group by 1, 2`.

**Expected**

A caller that gives each task its own session does not get notes from other tasks in its prompt, or memory writes are opt-in for SDK `Agent` use.

**Actual**

After those runs, `memory_records` held 86 rows. 25 were `type = post_completion_critique`, `source = agent_inferred`, scoped `agent:openminion` rather than to a session. They were written after each turn by the closure step (`modules/brain/execution/closure/base.py`) and are rendered back into later prompts as `summary=... lessons=...` (`modules/brain/adapters/context/bridges/memory.py`). The SDK's event log (`state/openminion.db`, table `events`) has 58 `memory.context.built` events. 43 of them put at least one memory record into the prompt, up to 20 per turn. The summaries are about other issues: async handlers not awaited (#612), positional-only parameters (#474), BlobStoreFS (#484), and "The check script failed due to a missing module 'openminion.freshness'". Some state outcomes that Fixwatch's own model-free check rejected. They take up prompt space that, on a small context, is already being cut (report 1), and they make two runs of the same issue depend on what ran before.

**Version**

openminion 0.1.27.

**Workaround**

Set `"memory_enabled": false` under `runtime` in `agents.json` and move the old `memory/` folder aside so the stored critiques are not read again.

**Suggestion**

Scope post-completion critiques to the session by default for SDK `Agent` runs, or document that agent-scoped critiques are shared across all sessions of an agent id.

## 4. A provider that raises the public `ProviderError` loses its error code, and the call is retried 9 times

Filed upstream as [openminion/openminion#1259](https://github.com/openminion/openminion/issues/1259).

Found by the building-block probes, not the extractor. No related upstream issue found.

Probe: `probes/models__custom_provider_error_code_kept.py`.

Probe result: FAIL on every release from 0.1.10 to 0.1.27 and dev (CI run [50053945600](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50053945600), 2 runs per cell, [BLOCKS_MATRIX.md](BLOCKS_MATRIX.md)).

**Version:** openminion 0.1.27 (also 0.1.20 and 0.1.24), Python 3.12, Windows 11. Offline: the echo provider is patched in-process.

**Steps**

```python
# after: python -m openminion config init --provider echo
from openminion import Agent, ProviderError
from openminion.modules.llm.providers.echo import adapter as echo

calls = []
def bad_key(self, request, config):
    calls.append(1)
    raise ProviderError("bad key", code="AUTH_ERROR", details={"request_id": "req-9"})
echo.EchoProvider.complete = bad_key

with Agent(session_id="s") as agent:
    try:
        agent.run("hello", timeout_seconds=120)
    except ProviderError as e:
        print(e.code, e.details, len(calls))
```

**Expected:** `ProviderError` with `code == "AUTH_ERROR"`, `details` keeping `request_id`, and one provider call (auth failures are not retried). That is what happens when a built-in provider reports the same failure through the internal `LLMCtlError("AUTH_ERROR", ...)` (probe `models__provider_error_code_kept` passes: code and request_id arrive, one call for AUTH_ERROR).

**Actual:**

```
PROVIDER_ERROR {'reason_code': 'provider_error'} 9
```

The message reads `PROVIDER_ERROR: The configured model provider failed before it could return a decision (ProviderError: AUTH_ERROR: bad key). Please retry or switch models.` The provider's code, its details (request_id) and the right user message ("rejected authentication ... check the provider credentials") are lost, and the call is retried 9 times because PROVIDER_ERROR is retryable.

**Cause (0.1.27 source):** `modules/llm/runtime/flow.py`, the provider round trip, keeps the code only for `LLMCtlError`; every other exception, including the public `ProviderError` with its own `code`, becomes `code="PROVIDER_ERROR", message=f"{type(exc).__name__}: {exc}"`. Built-in providers raise `LLMCtlError`, so only provider plugins (loaded through `modules/llm/providers/plugins.py` entry points) and in-process providers that use the public, documented `openminion.ProviderError` are hit.

**Suggested fix:** in that `except Exception` branch, map a `ProviderError` with a known code through `_safe_code(exc.code)` and keep `exc.details`, like the `LLMCtlError` branch.

**Upstream:** no existing issue found (searched OpenMinion/openminion for "ProviderError code", "PROVIDER_ERROR AUTH_ERROR", "provider error code lost", "custom provider ProviderError", "LLMCtlError ProviderError", "plugin provider", "auth error retried"). Closest is #326 (closed; rate limit after a tool returned as completed text), a different path.

## Note (not a bug): no `Agent.arun`

No released wheel (checked 0.1.20, 0.1.24, 0.1.27, dev) has an async `Agent.arun`; the sync `run` / `run_stream` are the only entry points. No probe was written for it.

## 5. Tool results longer than 16 items are cut silently

Found by `fixwatch summarize` on 2026-12-16. Related: openminion#790 (the 1,200-character string limit).

**Steps:** return a list of 36 dicts from a `@tool` to an `Agent` on `openminion==0.1.27`.

**Expected:** the model sees all 36 items, or the tool author gets an error or warning that the result was too big.

**Actual:** the model sees 16 items followed by the string `...[20 more item(s)]`. The limit is `TOOL_MESSAGE_SEQUENCE_LIMIT = 16` in `modules/brain/constants.py`, applied in `modules/brain/loop/tools/messages.py`. Nothing on the tool side can see or configure it. In Fixwatch's first real summarize run the model copied the marker into its draft and left out 20 of 36 issues; the fact checker rejected the draft. Workaround: `list_issues` now pages 12 items at a time.

## 6. A run whose dangerous tool succeeded ends with a failure message

Found by `fixwatch summarize` on 2026-12-16.

**Steps:** run an `Agent` whose `@tool(dangerous=True)` is approved and completes (Fixwatch's `write_draft`), on `openminion==0.1.27` with Ollama `qwen3:8b`.

**Expected:** a normal final reply.

**Actual:** `result.text` is `[act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.` The draft had been written and was correct. A caller that trusts the reply would think the run failed and might retry, repeating the side effect. Fixwatch is not affected because its status comes from the recorded tool call and the fact checker, not from the reply.

## 7. `capability_report()` marks the provider that serves turns as disabled and blocked

Filed upstream as [openminion/openminion#1258](https://github.com/openminion/openminion/issues/1258).

Found by the building-block probes on 2026-12-16.

Probe: `probes/diagnostics__capability_report_selected_provider.py`

Probe result: FAIL on every release from 0.1.10 to 0.1.27 and dev (CI run [50053945600](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50053945600), 2 runs per cell, [BLOCKS_MATRIX.md](BLOCKS_MATRIX.md)).

No related upstream issue found.

**Steps**
1. `openminion config init --provider echo` (one profile, no provider allowlist anywhere in config).
2. `rt = APIRuntime.from_config_path(cfg)`; `Agent(runtime=rt).run("hello")` completes, with metadata provider="echo".
3. `rt.capability_report()["providers"]`.

**Expected:** the selected provider (echo) has `enabled: true`, empty `blocked_reason`. With no allowlist,
provider resolution treats every provider as allowed (`_resolve_effective_provider_order` uses
`not allowed or item in allowed`).

**Actual:** `effective_enabled: []`, and every item, including the selected echo, is
`enabled: false, blocked_reason: "blocked by the effective provider allowlist"`. The same happens for modes:
`modes.items` lists `act`, `respond`, ... with `enabled: false` although those modes run turns.
Cause: `api/queries/runtime_reports.py::_build_provider_items` computes `enabled = name in effective_enabled`
and does not treat an empty allowlist as "no restriction".

**Version:** every release from 0.1.10 to 0.1.27, and dev (all the same).

**Workaround:** none in the report itself. Callers should treat `effective_enabled == []` as "all allowed",
or read the provider from a real run's `metadata["provider"]`.

The same probe set also confirms upstream [#949](https://github.com/openminion/openminion/issues/949) on every release from 0.1.10 to 0.1.27 and dev: `subagent()` drops the parent's `agent_id`, so the child runs on the default profile (probe `probes/delegation__subagent_keeps_parent_profile.py`). Workaround: set `child.agent_id = parent.agent_id` before running it.
