# TriageDesk

A small, repeatable GitHub issue-triage agent built on the **OpenMinion 0.1
Python SDK** (`openminion==0.1.27`) for **Cortensor Hackathon #5**.

Give it a raw issue (title + body). It forces two deterministic, auditable
tools to run first, then a real model turns their output into a typed triage
verdict a maintainer can act on immediately:

- issue type, severity, and suggested labels
- exactly which repro information is missing
- possible duplicates from a known-issue corpus
- a short, friendly first-reply draft asking for the missing pieces

The model never invents labels or severities: scoring is plain Python in
`triage_tools.py`, covered by offline tests. The model does the reading,
tool orchestration, and writing.

## Setup

Requires Python 3.11+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Configure one real model provider (any OpenMinion provider works; the demo
used Groq's free tier - Cortensor Portal, OpenRouter, and Ollama use the
same path):

```bash
export GROQ_API_KEY=...        # your own key, never commit it
openminion setup --no-chat --provider groq --model openai/gpt-oss-20b
openminion doctor --check-turn
```

> Note: `openminion setup` recommended `llama-3.3-70b-versatile` for Groq,
> but that model returned HTTP 404 (no longer available) in our run - see
> `docs/WHAT_WE_LEARNED.md`. Pick a model your provider actually serves.

Credential-free wiring check only (NOT a model-backed run):

```bash
openminion config init --provider echo --force
openminion run "hello"
```

## Run

```bash
./run.sh
# or directly:
python app.py --followup \
  --title "Agent crashes on startup after upgrade" \
  --body "Since upgrading the agent crashes on startup with a config error and does not work at all."
```

Output is a validated JSON verdict (`TriageVerdict`), plus the OpenMinion
`session_id` / `run_id` on stderr. `--followup` runs a second turn in the
same session to show continuity. Sample inputs: `examples/sample_issues.json`.

## How the SDK is used

See `docs/SDK_WORKFLOW.md`. In short: `Agent` context manager, `@tool`
decorated read-only tools with `min_scope="READ_ONLY"`, `forced_tools`,
explicit `session_id`, Pydantic `output_type`, per-run `timeout_seconds`,
fail-closed `approval_callback`, and typed `ProviderError` /
`TurnTimeoutError` / `AgentOutputValidationError` handling.

## Tests (offline, no model)

```bash
python tests/test_tools.py
```

## Notes for judges

- `docs/BUILDING_BLOCKS_TESTED.md` - what we exercised, what worked, what broke
- `docs/WHAT_WE_LEARNED.md` - actionable feedback for OpenMinion / Cortensor
- `docs/DEMO_SCRIPT.md` - the 1-5 minute demo video script
- AI-assisted development was used; the workflow, tools, and evidence are ours
  to explain and reproduce.
- Portal / Gemma4 were not used (optional for qualification; no access).

MIT licensed. No secrets in this repo.
