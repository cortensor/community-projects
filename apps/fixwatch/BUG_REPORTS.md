# SDK bug reports

**Status: drafted, not yet filed upstream.** Each report below was written from what Fixwatch's extractor hit on 2026-12-15. Where a related upstream issue exists it is linked, and the draft would go there as a comment rather than a new issue. The evidence files named here (the Ollama server log and the SDK's own `memory.db`) are local to the machine that ran the extractor and are not committed.

Setup for all three: `openminion==0.1.27` from PyPI, Python 3.12 via uv, Windows 11, Ollama 0.40.22 with `qwen3:8b` on an RTX 4050 (6 GB). Agent config written by `openminion setup --provider ollama --model qwen3:8b --no-chat`, with the two timeouts raised as in the README.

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

During the extractor runs on 15 Dec, 109 of the 356 requests in that log were cut this way. Prompt sizes were about 4,100 to 9,600 tokens, and each was cut to 2,050, keeping 4 tokens from the start and dropping the middle, where the system scaffold, the instructions and the issue text sit. Nothing reaches the caller: `Agent.run` returns a normal reply and `result.stats` shows nothing unusual. On #384 the agent made 7 LLM calls with 15,529 input tokens in total (about 2,200 per call), called `read_fix` once, then answered in prose ("The bug has been confirmed and is in scope for a fix...") without ever calling `try_check`. That reply reads like a model that never saw its instructions, which fits the truncation. We count it as a symptom of this report, not as a separate SDK bug.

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

`OllamaProviderConfig.tool_call_strategy` defaults to `"fallback"`. The OpenAI, OpenRouter, Groq, Cerebras and Cortensor configs in the same file default to `"hybrid"`, and Anthropic to `"native"`. With `fallback` the adapter sends no `tools` payload. It adds a text instruction instead, which lists each tool only as `- <name>: <description>` and asks for `{"tool_calls":[{"name":"<tool_name>","arguments":{}}]}`. The parameter schema is never shown. In Fixwatch the 8B model then had to write a multi-line Python script as an escaped JSON string inside free text. We saw code arrive escaped twice and scripts pasted into the reply instead of a tool call, and Fixwatch added two workarounds for that (`normalise()` and `run_reply_code()` in `fixwatch/extract.py`).

**Version**

openminion 0.1.27.

**Workaround**

Set `"tool_call_strategy": "hybrid"` under `providers.ollama` in `agents.json`. Hybrid sends native `tools` with the schema and still parses text tool calls as a backup. We have not yet measured how much this changes the extractor's results.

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
