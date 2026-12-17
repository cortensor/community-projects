# issue-triage-board

**Batch‑triage GitHub issues into a concise maintainer report** – deterministic, structured, and approval‑gated.

## What it does
- Pre‑analyzes a repository’s open issues (age, stale > 90 days, near‑duplicate titles using `difflib` ≥ 0.72).
- For each issue runs a single OpenMinion Agent turn that returns a **pydantic**‑validated payload:
  - `category`: bug | feature | question | docs | other  
  - `priority`: P0 | P1 | P2 | P3  
  - `labels`, `duplicate_of`, `summary`, `next_action`
- Computes a JSON memory diff (new/changed/unchanged) versus the previous run.
- Renders a deterministic markdown report.
- Saves the report only when the user approves a **dangerous** tool (`save_report`) in a final forced‑tool turn. Without `--approve-write` the report is printed to stdout.

## Quickstart

```bash
# 1️⃣ Create a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2️⃣ Install dependencies
pip install -r requirements.txt   # openminion==0.1.26, pydantic, pytest, etc.

# 3️⃣ Configure OpenMinion provider (example: Groq)
openminion setup --provider groq --model openai/gpt-oss-120b --no-chat

# 4️⃣ Export provider key (never commit!)
export GROQ_API_KEY=your_key_here   # or GEMINI_API_KEY / OPENROUTER_API_KEY

# 5️⃣ Run a demo with the offline fixture
python triage_board.py \
    --fixture examples/issues.json \
    --limit 4 \
    --config .openminion/agents.json \
    --approve-write   # omit to see the report on stdout only
```

### Live GitHub run (optional)

```bash
export GITHUB_TOKEN=your_pat
python triage_board.py \
    --repo octocat/Hello-World \
    --limit 20 \
    --config .openminion/agents.json \
    --approve-write
```

### Dry‑run (heuristic classifier only, no model calls)

```bash
python triage_board.py --dry-run --fixture examples/issues.json
```

### Test suite

```bash
pytest -q
# 9 passed
```

## How it works (pipeline)

1. **Config load** – reads `.openminion/agents.json`.
2. **Pre‑analysis** – deterministic checks (age, stale, duplicate detection).
3. **Per‑issue Agent turn** – one turn per issue, same `session_id`, `output_type` set to the pydantic schema.
4. **Validation & retry** – if the model returns raw JSON (`task_update`) the turn is retried once.
5. **Memory diff** – JSON diff against the previous run is stored.
6. **Report rendering** – deterministic Jinja2 template produces `report.md`.
7. **Forced tool turn** – `save_report` (dangerous) is invoked; an `approval_callback` decides whether to write the file or just echo.

## OpenMinion usage summary

- Provider: Groq (gpt‑oss‑120b) – free tier, timeout increased to 240 s (`timeout_seconds=240`).
- Model calls per issue: ~2‑3 (brain loop + closure judge).
- Turn timeout: default 90 s too low → overridden per run.
- Tools: `fetch_issues` (opt‑in via `--tools-proof`), `save_report` (dangerous, approval‑gated).

## Approval / Deny behavior

- `--approve-write` passes `True` to the `approval_callback`; the report file is written.
- Without the flag the callback returns `False`; the tool aborts and the report is printed.

## Repository layout

```
issue-triage-board/
├─ triage_board.py          # CLI entry point
├─ agents/                  # OpenMinion agent definitions (JSON)
├─ examples/
│   └─ issues.json          # Offline fixture
├─ docs/
│   ├─ SDK_WORKFLOW.md
│   ├─ BUILDING_BLOCKS_TESTED.md
│   └─ WHAT_WE_LEARNED.md
├─ tests/
│   └─ test_triage.py
├─ .env.example
├─ README.md
├─ LICENSE
└─ PROJECTS.yml
```

## Limitations

- Free‑provider latency: each issue turn can take 60‑240 s; total runtime scales linearly.
- `fetch_issues` tool often fails on free models – it is optional.
- `NO_PROXY` containing bracketed IPv6 (`[::1]`) crashes provider calls; set `NO_PROXY=localhost,127.0.0.1`.

## License

MIT – see `LICENSE`.

## Hackathon note

Built for **Cortensor Hackathon #5** (Dec 2026) with AI assistance (human‑directed, all runs verified locally).  
Owner: @JUNNN26, version **v0.1.0**, created 2026‑12‑14, status **active**.

---

Demo video (to be added): `docs/demo/issue-triage-board-demo.mp4`
