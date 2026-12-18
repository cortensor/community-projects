# BriefSmith — a research brief agent on OpenMinion 0.1

**Cortensor Hackathon #5 submission** · Solo project by listy · Built with the
OpenMinion 0.1 Python SDK (verified against `openminion 0.1.23` from PyPI)

## The problem

Ask a bare LLM about a topic and it will happily invent dates, numbers, and
sources. For a research brief that someone might act on, that is the worst
possible failure mode — the output *looks* authoritative precisely when it is
fabricated.

## What BriefSmith does

BriefSmith produces a short, structured research brief on any topic, grounded
in evidence that a reviewer can re-check:

1. **Facts first (plain code, not the model).** `briefsmith.py` queries
   Wikipedia's public REST APIs (summary + search, no API key) and saves the
   raw evidence bundle to `facts.json`. If the exact title has no article,
   it falls back to the top search hit — and records that it did.
2. **The model reasons over the facts.** An OpenMinion `Agent` receives the
   facts plus two **read-only** tools (`lookup_wikipedia`, `fetch_page_text`)
   it may call to fill gaps. Its instructions forbid inventing any source,
   date, number, or name that is not in the facts or a tool result.
3. **A checkable brief.** Output is Markdown with fixed sections
   (Overview / Key facts / Sources), and `facts.json` stays next to it, so
   every claim can be traced back to the evidence.

The provider is *not* hardcoded: the agent profile comes from OpenMinion's
`agents.json` (created by `openminion setup`), so the identical script runs
against an OpenRouter free model, a local Ollama model, or the Cortensor
Portal.

## Quick start

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Pick ONE provider route:

**A. OpenRouter free model (recommended, $0)**

```bash
# 1. Create a free OpenRouter account and an API key (manual step, see below)
# 2. export OPENROUTER_API_KEY=<redacted>
openminion setup --provider openrouter \
  --model nvidia/nemotron-3-ultra-550b-a55b:free --no-chat
```

**B. Local Ollama model (no account, no key, $0)**

```bash
ollama pull qwen2.5:1.5b && ollama serve   # in a second terminal
openminion setup --provider ollama --model qwen2.5:1.5b --no-chat
```

> **Slow-hardware note (learned the hard way):** one agent turn makes several
> model requests. The SDK's default chat turn timeout is 90 s
> (`runtime.chat_turn_timeout_seconds` in `.openminion/agents.json`); on a
> small shared-CPU VM that was not enough for a local 1.5B model and runs
> died with `TurnTimeoutError`. Raising the value to `900` let the identical
> run complete in ~3 minutes. In 0.1.23 the
> `OPENMINION_TURN_TIMEOUT_SECONDS` environment variable did **not** change
> the embedded Python SDK path — the config value did.

**C. Smoke test without any model (plumbing only)**

```bash
openminion config init --provider echo   # echoes the prompt; proves wiring
```

Run it:

```bash
python briefsmith.py "Large language model" --out brief.md
cat facts.json   # the evidence the brief was grounded in
```

## OpenMinion SDK workflow (what the code uses)

- `from openminion import Agent, tool` — the agent is a context manager:
  `with Agent(instructions=..., tools=[...], session_id=...) as agent:`
  and one call, `agent.run(prompt)`, returns a result with `.text` and
  `.session_id`.
- Custom tools are plain functions decorated with
  `@tool(min_scope="READ_ONLY", idempotent=True, tags=("read_only",))`.
  The scope declaration matters: the generated config's action policy
  defaults to `default_action: "require_confirm"` with
  `allow_read_only_without_prompt: true`, so a tool's declared scope is what
  lets the runtime run it unattended. (Observed honestly: the small local
  model used for the offline run answered from the prompt facts and never
  invoked the tools — `tool_request_count=0` in the turn outcome — so tool
  invocation is verified as registration/offering, not yet as a live call.)
- Provider/model selection lives **outside** the code, in the agent profile
  (`agents.json`) written by `openminion setup --provider ... --model ...`.
  Swapping providers = one setup command, zero code changes.
- Sessions are durable and local: re-running with the same `--session` id
  continues the same stored session.

## Building blocks tested

Summary (full notes in `feedback-notes.md`):

- ✅ Agent execution + durable sessions (echo smoke run + real Ollama run)
- ✅ Provider abstraction (echo / Ollama exercised live; OpenRouter preset
  verified up to its credential boundary)
- ✅ `openminion setup`, `config init`, `config show`, `doctor` diagnostics
- ⚠️ Custom tools registered and offered, but the 1.5B local model never
  invoked them — see the notes
- ⚠️ Findings and friction (turn timeout, proxy-env failure mode, result
  prefix, docs drift): see `feedback-notes.md` (Building Blocks Tested +
  What We Learned)

## Demo

Silent, captioned demo video (real local-model run, 2026-12-18):
[`docs/demo/briefsmith-demo.mp4`](docs/demo/briefsmith-demo.mp4).
Example output from that run: [`examples/brief.md`](examples/brief.md)
with its evidence bundle [`examples/facts.json`](examples/facts.json).

Submission notes: [`docs/SDK_WORKFLOW.md`](docs/SDK_WORKFLOW.md) ·
[`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md) ·
[`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md)

## License

MIT
