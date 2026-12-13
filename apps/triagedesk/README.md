# TriageDesk

A local-first **issue-triage agent** built with the **OpenMinion 0.1 Python
SDK** for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail).

TriageDesk works through a folder of Markdown issue reports and, for each
one, decides a **category** (bug / feature / question / docs / other), a
**priority** (P0–P3), **labels**, a one-line summary, and a concrete next
action — then records the decision in a ledger and produces a digest.
Everything runs on your own machine against a local model (Ollama); no issue
data leaves the box.

## Why this project

Issue triage is the workflow the hackathon brief names explicitly, and it is
a natural fit for OpenMinion's building blocks:

| Building block | How TriageDesk uses it |
| --- | --- |
| Agent execution | One `Agent` runs a multi-step turn: list → read → classify → record, per issue |
| Tools | Three custom `@tool` functions (`list_issues`, `read_issue`, `record_triage`) |
| Permissions | Read tools are `min_scope="READ_ONLY"` and run freely; the write tool is policy-gated and needs approval |
| Sessions | A durable `session_id` keeps the session resumable across runs and processes (the model's free-form recall of past work proved best-effort — see BUILDING_BLOCKS.md, finding 10; the ledger is the reliable record) |
| Memory / state | A file ledger makes triage idempotent — re-runs only process new issues |
| Diagnostics | `openminion doctor` / `status readiness` verify the setup |

See [BUILDING_BLOCKS.md](BUILDING_BLOCKS.md) for what worked and what did
not, and [LEARNINGS.md](LEARNINGS.md) for product feedback.

## Quick start

Prerequisites: Python 3.11+, [Ollama](https://ollama.com/download) for the
local model.

```bash
./setup.sh                 # venv + OpenMinion 0.1.25 + Ollama-backed config
ollama pull qwen2.5:3b     # ~1.9 GB local model (any Ollama model works)
.venv/bin/python -m pytest -q     # 14 tests, no model needed
.venv/bin/python run_demo.py --yes
```

`run_demo.py --yes` auto-approves the agent's writes so the demo runs
hands-off. Drop `--yes` and the run stops at every `record_triage` call and
asks you to approve it — that prompt *is* OpenMinion's action policy doing
its job.

More modes:

```bash
.venv/bin/python run_demo.py --recall   # same session: "what did you triage?"
.venv/bin/python run_demo.py --digest   # print the digest, no model call
```

Outputs land in `triage_state/` (`ledger.json`, `digest.md`). To triage your
own issues, drop `.md` files with the same front-matter format as
`sample_issues/` into a folder and pass `--issues <folder>`.

## How the SDK workflow fits together

1. **Config** — `openminion config init --provider ollama` writes
   `.openminion/agents.json`; `setup.sh` retargets it to `qwen2.5:3b` with a
   CPU-friendly timeout. No credentials are needed for Ollama.
2. **Tools** — `triagedesk/tools.py` declares two read-only tools and one
   write tool with `@tool`. The tools are thin wrappers over
   `triagedesk/store.py`, a plain-Python, unit-tested core.
3. **Agent** — `triagedesk/agent.py` builds
   `Agent(instructions=..., tools=..., session_id="triagedesk-main",
   config_path=...)`.
4. **Run** — `run_demo.py` calls `agent.run(message,
   approval_callback=..., timeout_seconds=...)`. The approval callback
   receives every write-tool request before OpenMinion executes it.
5. **Digest** — after the turn, the host renders `digest.md`
   deterministically from the ledger, so the artifact is stable even if the
   model's prose varies.

## Project layout

```
run_demo.py            demo entry point (triage / recall / digest modes)
setup.sh               one-shot environment setup
triagedesk/
  store.py             model-free core: parsing, ledger, digest (tested)
  tools.py             OpenMinion @tool wrappers
  agent.py             Agent construction + instructions
sample_issues/         five example issue reports
tests/                 pytest suite (14 tests, no model required)
BUILDING_BLOCKS.md     building blocks tested: worked / didn't
LEARNINGS.md           what we learned + actionable feedback
SUBMISSION.md          DoraHacks BUIDL draft + submission checklist
```

## Notes

- Default model is a small local model on purpose: the project demonstrates
  the SDK workflow end-to-end on modest hardware. Any provider in
  `openminion setup --list-providers` (OpenAI, Anthropic, Groq, Cortensor
  Portal, …) can be swapped in through the config.
- License: Apache-2.0 (same as OpenMinion).
