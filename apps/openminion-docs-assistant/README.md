# OpenMinion Docs Assistant

A small OpenMinion 0.1 agent that answers questions about the OpenMinion
Python SDK from a bundled Markdown corpus — with citations, session
continuity, structured output, and an approval-gated save step.

**Hackathon entry for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail)**
(DoraHacks, build period Oct 16 – Dec 18, 2026 PT; submission cutoff
Dec 19, 2026 15:59 Beijing time). No frontend, no multi-agent setup: one
agent, four tools, one useful workflow. The demo needs a capable model
backend: with a strong hosted model it runs end to end; small local
models are flaky with this SDK (see FEEDBACK.md finding 9).

## What it does

Ask a question about the OpenMinion SDK. The agent searches the bundled
docs (`docs/`), reads the most relevant files, and answers with citations.
Follow-up questions in the same session reuse the conversation history.
The answer is returned as a validated `Answer` object
(`answer`, `sources`, `confidence`). The agent can also save an answer to
`outputs/` — but only after the operator approves the exact write.

```text
$ python -m docs_assistant demo

=== demo 1/4: How do I install the OpenMinion SDK?
To install the SDK, create a virtual environment and run
`python -m pip install "openminion==0.1.25"` ...

Sources: 01-installation.md
Confidence: high
(session=docs-assistant run=...)
```

## Install

Python 3.11 or newer.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests/ -q
```

## Configure a provider

Run guided setup once and pick the model backend for the demo:

```bash
openminion setup --no-chat
openminion doctor --check-turn
```

Free options that work with this project:

| Path | What it needs |
| --- | --- |
| Ollama (local) | No account, no key. Install Ollama, pull a model (e.g. `llama3.1`), use the `ollama` preset. **Important:** set `providers.ollama.tool_call_strategy` to `"native"` in `agents.json` — the default `"fallback"` (text-based tool calling) fails with small models. Even with `"native"`, small local models are flaky with this SDK's task-update contract; see FEEDBACK.md finding 9. |
| OpenRouter free models | An OpenRouter account and `OPENROUTER_API_KEY`; use a model ID ending in `:free`. |
| Z.ai `glm-4.7-flash` | A Z.ai account and `ZAI_API_KEY`; the free model with function calling. Pass it explicitly — the `zai` preset defaults to the paid `glm-5.2`. |

Keep credentials in environment variables, never in source files. Use
`--home` to keep the SDK config in an isolated directory.

## Run

```bash
# One question (same session id is reused for follow-ups)
python -m docs_assistant ask "How do I install the OpenMinion SDK?"

# The canned demo: four questions in one session
python -m docs_assistant demo

# Ask and save the answer (the save needs operator approval)
python -m docs_assistant ask "Which providers can I use?" --save providers.md

# Wiring check only (echo provider, no model call)
python -m docs_assistant check
```

## How it works (SDK workflow)

One process, one `Agent`, one shared session (`docs-assistant`):

1. `build_agent()` wires four decorated tools and an `Answer` output type.
2. `search_docs` (READ_ONLY, idempotent) ranks the corpus by token overlap
   with title matches counting double; `read_doc` (READ_ONLY, idempotent)
   reads one file; `list_docs` (READ_ONLY, idempotent) lists the corpus.
3. `save_answer` (WRITE, not idempotent) writes `outputs/<name>.md` and is
   the only tool that can trigger an approval request.
4. `agent.run(question, timeout_seconds=180, approval_callback=...)`
   returns an `AgentRunResult`; the CLI prints the validated `Answer`
   (`answer`, `sources`, `confidence`) plus session and run IDs.
5. `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError`
   are caught and reported visibly; a failed validation keeps the raw text.

The docs corpus (`docs/*.md`) is a compact original summary of the SDK
concepts, written for this project — it is not a copy of the official docs.
Point `--docs` at any folder of Markdown files to answer about something
else.

## Layout

```text
docs_assistant/
  agent.py       Agent, tools, structured output, approval callback
  search.py      Offline keyword search over the corpus (unit-tested)
  __main__.py    CLI: ask / demo / check
docs/            Original notes on the SDK (the searchable corpus)
examples/        Demo questions
tests/           Offline unit tests for the search module
FEEDBACK.md      Building blocks tested + what we learned
SUBMISSION.md    Text prepared for the submission PR (not yet submitted)
```

## Building blocks tested

See [FEEDBACK.md](FEEDBACK.md): agent execution, decorated tools, scopes
and idempotency, sessions, structured output, approvals, timeouts, and
provider configuration — with the rough edges we actually hit.

## License

MIT. See [LICENSE](LICENSE).
