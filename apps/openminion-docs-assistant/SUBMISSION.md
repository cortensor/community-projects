# Submission — Cortensor Hackathon #5

(Prepared text for the submission PR. Not yet submitted.)

## Project

**OpenMinion Docs Assistant** — a small OpenMinion 0.1 agent that answers
questions about the OpenMinion Python SDK from a bundled Markdown corpus,
with citations, session continuity, structured output, and an approval-gated
save step.

- Public repository: https://github.com/shouxia1990/openminion-docs-assistant
- Demo video (1–5 min): https://github.com/shouxia1990/openminion-docs-assistant/releases/download/demo-video-20261206/openminion-docs-assistant-demo.mp4
- SDK: `openminion==0.1.25`, Python 3.11+
- License: MIT

## How to run

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests/ -q
openminion setup --no-chat        # pick a provider once
python -m docs_assistant demo     # four questions, one session
```

Free provider paths are documented in the README (Ollama local, OpenRouter
`:free` models, Z.ai `glm-4.7-flash`). No key is committed anywhere;
credentials come from environment variables. `python -m docs_assistant
check` runs a credential-free echo wiring check.

## SDK workflow

One process, one `Agent`, one shared session. Four decorated tools:
`search_docs`, `read_doc`, `list_docs` (all READ_ONLY and idempotent) and
`save_answer` (WRITE, not idempotent, approval-gated). The agent returns a
validated `Answer` Pydantic object (`answer`, `sources`, `confidence`) via
`output_type`. Per-run timeout is 180 s; `ProviderError`,
`TurnTimeoutError`, and `AgentOutputValidationError` are handled visibly.

## Building Blocks Tested

See `FEEDBACK.md` in the repository: agent execution, tools, scopes and
idempotency, sessions, structured output, approvals, timeouts, and provider
configuration — including what worked and what did not.

## What We Learned

See `FEEDBACK.md`: actionable product feedback from building this project
(docs staleness, approval-callback discoverability, echo-provider limits,
config-file location).
