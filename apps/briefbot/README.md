# BriefBot — a bounty-brief agent on the OpenMinion 0.1 SDK

Submitted for **Cortensor Hackathon #5**.

Give BriefBot a bounty or hackathon URL (or a pasted brief) and it returns a
structured verdict: prize pool, deadline, key requirements, risks, and a
`worth_building` / `skip` / `needs_more_info` call — grounded in the page it
actually fetched.

- **Source repository:** https://github.com/sadiomonro-boop/cortensor-briefbot
- **Demo video (85 s):** `demo/briefbot-demo.mp4` in this folder, also at
  https://github.com/sadiomonro-boop/cortensor-briefbot/blob/main/demo/briefbot-demo.mp4
- **Building blocks tested:** [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)
- **What we learned:** [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md)

## SDK workflow

One useful, repeatable workflow:

1. `fetch_page(url)` — one deterministic tool: a single HTTP GET, stripped
   to visible text (≤6,000 chars), read-only, no side effects.
2. A real model run — the OpenMinion `Agent` (instructions + forced tool
   call + Pydantic `output_type=Brief`) synthesises the verdict on a local
   Ollama model (`qwen2.5:1.5b`). No API key, no paid calls, $0.
3. Typed output — validated against a Pydantic `Brief` schema. `days_left`
   is computed deterministically in Python from the deadline, never by the
   model.

## Quick start

Requires Python ≥ 3.11 and [Ollama](https://ollama.com) running locally
(the demo model is `qwen2.5:1.5b`, ~1.1 GB, fully local).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Start Ollama and pull the model (one-time):
ollama serve &
ollama pull qwen2.5:1.5b

# Run a brief:
python -m briefbot.app "https://dorahacks.io/hackathon/2418/detail"
```

## Working example (verified live run, 15 Nov 2026, ~7 min on a CPU-only VM)

```
$ python -m briefbot.app "https://dorahacks.io/hackathon/2418/detail"
[tool_started] fetch_page url=https://dorahacks.io/hackathon/2418/detail
[tool_completed] fetch_page — 6,000 chars of page text
{
  "title": "Cortensor Hackathon #5",
  "prize_usd": 1150.0,
  "deadline_iso": "2026-12-19",
  "requirements": [
    "OpenMinion 0.1 Python SDK as a meaningful part of its runtime",
    "Completes one useful, repeatable workflow",
    "Shows a real model-backed run in a short demo",
    "Identifies the OpenMinion building blocks tested, including any bugs or rough edges found"
  ],
  "risks": ["No risks mentioned"],
  "verdict": "worth_building",
  "days_left": 35,
  "session_id": "briefbot-demo",
  "run_id": "6950639fd4f04360a4732b41d20c255c"
}
```

Full output: `demo-output.json`. Tests: 6/6 pass
(`python -m unittest discover -s tests -v`). Honest quality note: the 1.5B
model's `summary` field copies page text instead of one sentence, and its
`risks` came back as "No risks mentioned" — the structured fields (title,
prize, deadline, requirements, verdict) were correct.

## Disclaimers

- $0 spent: local Ollama model, no API keys, no paid calls, no tokens
  launched. Cortensor Portal was not tested (no access).
- The verdict is only as good as the fetched page; verify prize and deadline
  on the source page before building.
