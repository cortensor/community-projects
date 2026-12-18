# SDK workflow: Research Brief Agent

How this app uses the OpenMinion 0.1 Python SDK (`openminion==0.1.24`) as a
meaningful part of its runtime. Setup and run commands are in the
[README](../README.md); interface-level findings are in
[BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## Flow

```mermaid
flowchart TD
    input["Question and optional URLs or notes"] --> sdk["OpenMinion Agent.run in a fresh session"]
    sdk --> plan["Local Ollama model proposes a plan and search query"]
    plan --> tool["SDK dispatches the read-only gather_sources tool"]
    tool --> sources["Read supplied excerpts or search English Wikipedia"]
    sources --> synth["Model synthesizes a JSON brief through OpenMinion"]
    synth --> validate["CLI checks cited IDs and renders Markdown"]
    validate --> review{"Operator reviews preview"}
    review -->|y or yes| save["Write timestamped Markdown to output/"]
    review -->|Enter, no, or EOF| decline["Discard the draft"]
    save --> log["Write a JSON session log"]
    decline --> log
```

## What the SDK owns

- **Model turn and session state.** The app builds an `openminion.Agent` and
  runs it with `Agent.run` in a fresh session per brief, through the
  configured Ollama adapter (`config/ollama.json`, `qwen2.5:3b-instruct`).
  OpenMinion keeps its own session state under `OPENMINION_HOME`.
- **Scoped tool registration and dispatch.** The single tool, `gather_sources`,
  is registered with `openminion.tool` at `min_scope="READ_ONLY"` — that
  declares the minimum SDK policy scope required to call the tool; the Python
  function itself determines how it accesses data.
- **Forced evidence collection.** The run passes
  `forced_tools=["gather_sources"]`, so the model cannot synthesize a brief
  without first going through SDK tool dispatch. The tool receives the model's
  plan and search query.

## What the tool does

- When the operator supplies sources (`--url` / `--note`, up to four total),
  those are the evidence set: public HTTPS text or static HTML pages, and
  local UTF-8 notes, capped at 1,200 characters per source.
- Otherwise the tool uses the model's query to request up to two English
  Wikipedia introductory extracts.
- Each retrieved source receives a stable ID for that brief, which the brief
  must cite.

## What the app does around the SDK

- **Validation.** The model's final JSON is checked with a Pydantic schema,
  and every cited ID is verified against the retrieved evidence set before
  the Markdown preview is rendered.
- **Operator-gated save.** File writing is an ordinary CLI operation, not an
  SDK tool: the full preview prints first, and only an explicit `y`/`yes`
  writes the timestamped brief to `output/`. Enter, `no`, or EOF discards it.
- **Session log.** Each run writes a JSON log recording tool completion,
  source IDs or failures, SDK run/thread IDs when available, elapsed time,
  and the save decision — enough to audit what the SDK dispatched and what
  the operator approved.

## Configuration

- `openminion setup --provider ollama --model qwen2.5:3b-instruct --no-chat`
  writes the default provider configuration for ordinary SDK discovery; the
  demo uses the checked-in `config/ollama.json` profile (native tool calls,
  longer per-request timeout for CPU inference, no automatic extraction of
  user facts for memory).
- `--config` / `RESEARCH_BRIEF_CONFIG` selects a different SDK configuration;
  `--model` / `RESEARCH_BRIEF_MODEL` overrides the model on that profile.
  See `.env.example`.
