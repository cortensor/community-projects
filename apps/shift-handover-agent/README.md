# ShiftHandover Agent

A small, working agent built with the **OpenMinion 0.1 Python SDK** for
**Cortensor Hackathon #5**. It turns one dryer-line shift log (CSV) into a
verified handover brief for the next shift.

## Why this workflow

Shift handover is where plants lose information: a temperature excursion at
11:00, a missing feed-meter reading, a note that the burner was at max. The
next shift reads a wall of numbers and misses the one thing that matters.

ShiftHandover splits the job the safe way:

- **Deterministic tools own the numbers.** `analyze_log` parses the CSV,
  checks every reading against the safe operating envelope, flags excursions
  (warning vs critical), missing readings, and per-parameter statistics.
- **The model owns the interpretation.** It must call the tool first
  (`forced_tools`), copy the status verbatim, correlate excursions with
  operator notes, and return a typed `HandoverBrief` — headline, critical
  flags, likely cause chain, ordered next-shift actions.
- **The operator owns the write.** Saving the report goes through
  OpenMinion's approval policy (`WRITE_SAFE` tool + `approval_callback`);
  `--yes` pre-approves for CI/demo only.
- **Session continuity.** A follow-up question in the same session answers
  from context without re-uploading the log.

## Quickstart

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Configure one real, tool-capable model provider (free tiers work):
openminion setup --no-chat          # e.g. Groq / Cerebras / Gemini / Ollama
openminion doctor --check-turn

# Run the demo workflow on the bundled sample log:
python agent.py examples/sample_shift_log.csv --yes
```

No model handy? Verify the deterministic half first (no model call):

```bash
python agent.py examples/sample_shift_log.csv --offline-check
python -m pytest tests -q
```

## Example output (sample log)

The sample log contains a late-morning excursion: inlet temperature peaks at
226 °C (limit 210), outlet at 102 °C (limit 95), product moisture at 5.9 %
(limit 5.0), plus one missing feed-rate reading. The analyzer reports
`CRITICAL` with 6 critical and 1 warning excursion; the agent turns that into
a brief whose headline, flags and actions the next shift can act on, then
asks the operator before writing `handover_report.md`.

## Input format

CSV with header:
`timestamp,inlet_temp_c,outlet_temp_c,chamber_press_kpa,feed_rate_kg_h,product_moisture_pct,operator_note`

Limits live in `analyzer.py` (`LIMITS`) — edit them for your equipment.

## Project layout

- `agent.py` — OpenMinion SDK agent: tools, typed output, session, approval
- `analyzer.py` — deterministic excursion analysis (no model)
- `examples/sample_shift_log.csv` — demo data with a real excursion story
- `tests/test_analyzer.py` — 4 tests for the deterministic core
- `docs/SDK_WORKFLOW.md` — how the SDK is used, step by step
- `docs/BUILDING_BLOCKS_TESTED.md` — what worked, what broke
- `docs/WHAT_WE_LEARNED.md` — actionable feedback for OpenMinion/Cortensor

## License

MIT. AI-assisted development, per hackathon rules; the workflow, limits and
sample scenario come from real dryer-line operations experience.
