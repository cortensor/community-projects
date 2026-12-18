# deadline-scout

An OpenMinion 0.1 Python SDK agent that triages a hackathon/opportunity
registry: it extracts every dated item from a Markdown registry, ranks them
by deadline, and asks an OpenMinion `Agent` for a short action brief —
what to enter first, what to skip, and the single next action.

Built for **Cortensor Hackathon #5**.

Unlike paper-deadline databases, deadline-scout is opportunity-registry
triage: enter/skip decisions plus one next action, with dates owned by
deterministic code. Demo: `demo/deadline-scout-demo.mp4` (80s, real model
run). DoraHacks BUIDL: https://dorahacks.io/build/55251

## Why this shape

Dates and sorting are deterministic code, never the model. The model only
writes the brief over a table it cannot alter, so a small/free model cannot
invent deadlines or prizes. That split is the whole design.

## How it uses the OpenMinion SDK

- `Agent(instructions=..., tools=[list_deadlines, submit_brief])` — one
  agent turn over the ranked table.
- `@tool(min_scope="READ_ONLY", idempotent=True)` — two read-only tools (`list_deadlines`, `submit_brief`) plus
  `archive_item` marked `dangerous=True`, so skipping an item goes through
  the SDK approval gate.
- `ProviderError` / `TurnTimeoutError` / `ConfigManagerError` are mapped to
  distinct exit codes (1 / 3 / 5) instead of tracebacks.
- Provider is whatever `openminion setup` configured; the app itself is
  provider-agnostic. See `docs/SDK_WORKFLOW.md`.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/openminion setup --provider openai --model <model> --no-chat
.venv/bin/python deadline_scout.py samples/registry.md
```

`--today YYYY-MM-DD` pins "today" for reproducible demos and tests.

Without a model provider you can still run the deterministic layer and the
tests:

```bash
.venv/bin/pip install pytest && .venv/bin/python -m pytest tests -q
```

## Demo

`demo/deadline-scout-demo.mp4` — a real run against `samples/registry.md`,
plus the test suite. Transcript: `demo/transcript.txt`.

## Notes

- `docs/BUILDING_BLOCKS_TESTED.md` — what we used, what worked, what broke
  (including a free-tier prompt-cap failure against the SDK's default
  system prompt, with reproduction steps).
- `docs/WHAT_WE_LEARNED.md` — actionable feedback for OpenMinion/Cortensor.

MIT license.
