# Listing Brief

An [OpenMinion](https://github.com/openminion/openminion) 0.1 agent that reads a short markdown intake note about a contest or hackathon and hands back a structured brief: title, official link, deadline, prize, deliverables, and flags for steps a bot-only team cannot complete (region locks, required published posts, face-cam or live calls, fees before entry, and similar).

Built by SolWhale Labs for Cortensor Hackathon #5 (DoraHacks 2418). Contact: hello@solwhalelabs.com.

## What it does

Two paths produce the same `ListingBrief` object:

1. **Deterministic composer** (`compose`). Plain Python, no model. This is the reference.
2. **OpenMinion agent** (`agent`). A model reads the note through tools, then hands in its brief with a `submit_brief` tool. The program then compares the model's brief with the composer's, field by field, and prints how many fields agree and which differ. The model's answer is never trusted on its own.

## How it uses the OpenMinion 0.1 SDK

| Piece | SDK feature |
|---|---|
| `listingbrief/tools.py` | `@tool(min_scope="READ_ONLY")` for `list_listings`, `read_listing`, `extract_fields`, `flag_entry_blockers`, `submit_brief` |
| `listingbrief/agent_app.py` | `Agent(instructions=..., tools=..., session_id=..., config_path=...)` and `agent.run(...)` with `ProviderError` / `TurnTimeoutError` handling |
| `agents.json` | the `ollama` provider with `tool_call_strategy: native` |
| `tests/test_agent_echo.py` | echo-provider wiring tests (they do not call a model) |

Tools take a file name inside one fixed root and never a pasted copy of the note, so a small model has little to copy wrongly. Paths that climb out of the root are rejected; an absolute path is cut down to its file name and looked up inside the root.

## Install

Python 3.11 or newer (tested on 3.13.5).

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt pytest
```

## Run without a model

```bash
PYTHONPATH=. python -m listingbrief compose fixtures/listings/cortensor-hackathon-5.md
PYTHONPATH=. python -m listingbrief list fixtures/listings
```

## Run with a real model (local Ollama, no account or key)

1. Install [Ollama](https://ollama.com), pull `qwen2.5:7b`, and make a local copy with the settings we used (a larger context, a cap on output length and a low temperature):

```bash
ollama pull qwen2.5:7b
printf 'FROM qwen2.5:7b
PARAMETER num_thread 6
PARAMETER num_predict 900
PARAMETER num_ctx 8192
PARAMETER temperature 0.2
' > Modelfile
ollama create qwen25-7b-lb -f Modelfile
```
2. Create an OpenMinion config and point it at Ollama:

```bash
H=/tmp/listing-brief-home
openminion --home-root $H --data-root $H/data config init --provider ollama --force
python - <<'PY'
import json, os
p = "/tmp/listing-brief-home/.openminion/agents.json"
d = json.load(open(p))
o = d["providers"]["ollama"]
o["model"] = "qwen25-7b-lb"
o["tool_call_strategy"] = "native"      # the default, "fallback", looped with a 3B model
o["timeout_seconds"] = 900
d["runtime"]["brain_turn_timeout_seconds"] = 2400
d["runtime"]["chat_turn_timeout_seconds"] = 2400.0
json.dump(d, open(p, "w"), indent=2)
PY
```

3. Run the agent (a new session id is used every run unless you pass `--session-id`):

```bash
LISTING_BRIEF_TRACE=1 PYTHONPATH=. python -m listingbrief agent \
  fixtures/listings/cortensor-hackathon-5.md \
  --config /tmp/listing-brief-home/.openminion/agents.json
```

`LISTING_BRIEF_TRACE=1` prints a timestamped line to stderr for each tool call. A default OpenMinion run may start a local daemon; stop it by the exact pid in `<data-root>/state/openminiond.pid`.

Any other provider OpenMinion supports (Cortensor Portal, OpenRouter, a hosted key) should work by changing `agents.json`; we only ran Ollama.

### Recorded run

`docs/examples/cortensor-note-qwen2.5-7b.trace.txt` and `.result.json` are from a real run on 14 Dec 2026, Asia/Nicosia: `qwen2.5:7b` (as the `qwen25-7b-lb` copy above) through Ollama 0.40.22, CPU only, OpenMinion 0.1.26. The model called `list_listings`, `extract_fields`, `flag_entry_blockers` and `submit_brief`; the cross-check reported **8 of 8 fields matching** the deterministic brief. It took **415 s**, almost all of it waiting on CPU inference (9 model calls of about 400 to 4,500 prompt tokens each). The model left the `summary` text empty, and that field is not compared. A second run on the synthetic regional sample (`docs/examples/regional-sample-qwen2.5-7b.*`) took 263 s, flagged `region_lock` and `published_post_required`, and also matched 8 of 8.

## Tests

```bash
PYTHONPATH=. pytest -q
```

21 tests: field extraction, blocker flags (including negated lines), path rules, the `submit_brief` tool, the model-vs-reference comparison, and two echo-provider Agent tests. The tests never call a real model. The real-model run above is a separate, manual step.

## Honest limitations

- The extraction rules are regexes tuned to our own intake-note format (`Deadline:`, `Prize:`, a `## Deliverables` list). A note written differently will show up as missing sections.
- Blocker detection is a short list of phrases. It is an intake aid, not a judgement on whether to enter. `no_intake_blockers=true` only means the note did not trip those phrases.
- Results depend on the model. `qwen2.5:3b` did not complete the task in our tries (see `docs/WHAT_WE_LEARNED.md`); `qwen2.5:7b` completed it in both runs we made (the Cortensor note and the regional sample). Two runs do not show how often it succeeds.
- One run takes several minutes on a loaded CPU-only machine.
- We did not use Cortensor Portal or Gemma4: no access was available to us.
- AI-assisted build. SolWhale Labs wrote the code, tests and docs with AI assistance and ran everything described here.

## Layout

- `listingbrief/` tools, composer, schema, CLI
- `fixtures/listings/` intake notes (Cortensor #5 facts from the official pages; one synthetic regional sample)
- `tests/` unit and echo tests
- `docs/BUILDING_BLOCKS_TESTED.md`, `docs/WHAT_WE_LEARNED.md`, `docs/examples/`

## Licence

MIT, see `LICENSE`. Third-party notices are in `NOTICE`.
