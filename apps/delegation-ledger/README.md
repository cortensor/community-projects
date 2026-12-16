# Delegation Ledger

Hand a task to an agent. Get a brief back. Approve it or reject it, and
the decision is filed as a receipt in a hash-chained ledger, with the
model, the tools it called, the session, and the run on record. Any
receipt can be verified against the chain and replayed on any route.

Built on the OpenMinion 0.1 Python SDK (pinned `openminion==0.1.25`)
for Cortensor Hackathon #5. AI-assisted development, as the brief
allows. The workflow is issue and operations triage, one of the
suggested build ideas, with the delegation itself made auditable.

## Why this exists

Agent frameworks can run a task. Fewer can answer, a week later, who
decided what, with which model, using which tools, and whether the
record was edited since. Delegation Ledger makes that receipt the
product. The agent gathers evidence with tools first, writes a brief,
and nothing enters the ledger until a human approves or rejects it.
Either decision is filed, so rejections are on record too.

## Run it (no key needed)

You need Python 3.11+ and a local model through Ollama.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:1.5b        # about 1 GB, CPU is fine
python -m delegation_ledger serve
# open http://127.0.0.1:8765
```

Press "Use the sample task", then "Delegate this task". On a 2-core
server with qwen2.5:1.5b a run takes roughly two to three minutes.
The run log is live: phases, tool calls, and timings as they happen.
When the brief lands, approve or reject it to file the receipt.

CLI, same flow without the browser:

```bash
python -m delegation_ledger run --route ollama --decision ask
python -m delegation_ledger list
python -m delegation_ledger verify
python -m delegation_ledger routes
```

## Model routes

The SDK provider is chosen per run. The app writes a minimal
`agents.json` for the route and passes it to `Agent(config_path=...)`.
Secrets are never written into config files; keyed routes name the
environment variable the SDK reads.

| Route | Model | Needs |
|---|---|---|
| `ollama` | qwen2.5:1.5b (set `LEDGER_OLLAMA_MODEL` to change) | Ollama running locally |
| `cortensor-portal` | oss-20b at api.cortensor.app | `CORTENSOR_API_KEY` |
| `cortensor-router` | gpt-oss-20b, direct router completions | `CORTENSOR_API_KEY`, a router |
| `openrouter` | openai/gpt-4.1-mini | `OPENROUTER_API_KEY` |
| `openai` | gpt-4.1-mini | `OPENAI_API_KEY` |
| `pollinations` | openai-fast, zero key | nothing, but see the rate-limit finding |
| `echo` | echo | nothing. Wiring check only, not a model |

Cortensor Portal access is coordinated with the hackathon team and is
optional for qualification. This project was built and demoed without
a Portal key, so the Portal and Router routes are wired from the
documented presets and unit-tested for config shape, but not exercised
against the live service. That gap is stated plainly in
docs/BUILDING-BLOCKS.md rather than papered over.

## How a run works

Phase A, evidence. An `Agent` with three decorated tools
(`search_ledger`, `extract_signals`, `fetch_reference`), forced tools,
an explicit session id, `run_stream` progress, an `approval_callback`
that allows read-only tools and would deny anything else on record,
and a typed `output_type` evidence schema.

Phase B, brief. A second `Agent` on the same session writes the
verdict, priority, summary, next steps, and risks from the ticket, the
evidence, and deterministic signals extracted locally. Optional:
typed brief output, and a bounded `subagent` risk review.

Then the human decides. Filing hashes the task, brief, tool log,
signals, route, model, session, run, and decision together with the
previous receipt hash (SHA-256 chain in SQLite). `verify` recomputes
the whole chain. Replay re-runs a filed task and files a new receipt
pointing at the original. Receipts export as Markdown.

Small models miss schemas. When typed output fails validation, the
SDK preserves the raw text on `AgentOutputValidationError`; the app
parses that instead and labels the fallback on the receipt. Nothing
about a fallback is hidden from the person approving it.

## OpenMinion SDK workflow, in short

Public surface only, from the package root: `Agent`, `tool`,
`subagent`, `ProviderError`, `TurnTimeoutError`,
`AgentOutputValidationError`. Decorated tools carry
`min_scope="READ_ONLY"` and `idempotent=True`. Sessions are explicit
per run, with an option to keep one session across tasks. Provider
presets were read from `openminion setup --list-providers --json`.
Full findings, including the routing behaviour that shaped the
two-phase design, are in docs/BUILDING-BLOCKS.md.

## Tests

```bash
python -m unittest discover -s tests -v
```

14 tests: signal extraction, hash chain linking, tamper detection,
search and filter, brief parsing and labelled fallback, provider
config shape (key env named, never valued), SSRF guard on the fetch
tool, and the HTTP API surface.

## Layout

- `delegation_ledger/` the app: `agent_runner.py` (SDK path),
  `ledger.py` (hash chain), `providers.py` (routes and config),
  `signals.py`, `server.py`, `__main__.py` (CLI)
- `web/` the desk UI, vanilla HTML, CSS, JS, no build step
- `tests/`, `examples/` probe scripts from the findings
- `docs/` verified brief, building blocks tested, build report
- `screenshots/`, `demo/` demo script and video

## Licence

MIT. See LICENSE.
