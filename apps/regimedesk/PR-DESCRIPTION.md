# PR Draft — Cortensor Hackathon #5 submission

**Target repo:** `cortensor/community-projects` (base: `main`)
**Branch:** `dev-swarnnim`
**Title:** `[Hackathon #5] feat(apps): add regimedesk (v0.1.0, MIT, openminion==0.1.25)`
**Adds:** `apps/regimedesk/` (this project directory, verbatim)

Placeholders:
- `{{REPO_URL}}` — filled: https://github.com/swarnnim/regimedesk
- `{{BUIDL_URL}}` — DoraHacks BUIDL link (https://dorahacks.io/build/<id>), fill at submission time
- `{{VIDEO_URL}}` — filled: https://github.com/swarnnim/regimedesk/blob/main/video/regimedesk-demo.mp4 (also committed at `video/regimedesk-demo.mp4`)

---

## PR body (paste below)

## [Hackathon #5] `regimedesk` (v0.1.0, `openminion==0.1.25`)

RegimeDesk is a market-regime research agent: it fetches live public
crypto market data, classifies the regime (Risk-On / Neutral /
Risk-Off) from four independent signals, challenges its own call with a
skeptic subagent, remembers yesterday's verdict, and saves the briefing
only after operator approval. One repeatable daily workflow, built to
be run every morning.

### Links

- **Standalone public repository:** https://github.com/swarnnim/regimedesk
- **Demo video (2–3 min):** https://github.com/swarnnim/regimedesk/blob/main/video/regimedesk-demo.mp4 — same file in the repo at
  `video/regimedesk-demo.mp4`
- **DoraHacks Build:** {{BUIDL_URL}}
- **Required hackathon docs in this directory:**
  - `README.md` — setup/run instructions, SDK workflow, classifier rule table
  - `BUILDING_BLOCKS_TESTED.md` — per-block evidence + 10 findings with repro steps
  - `WHAT_WE_LEARNED.md` — the same findings as actionable product feedback

### OpenMinion SDK workflow

One session (`regimedesk-daily`), three phases: (1) main `Agent` with
`forced_tools=["fetch_global_metrics"]` fetches CoinMarketCap data via
risk-scoped `@tool` functions, classifies, recalls prior briefings, and
returns a typed draft (`output_type=RegimeBriefing`); (2) a bounded
`subagent()` skeptic returns a typed `SkepticNote` (counter-case,
weakest signal, flip trigger); (3) the main agent incorporates the
note, calls the approval-gated `save_briefing` write
(`approval_callback`), and returns the final briefing via `run_stream`
with run `stats` as diagnostics. Building blocks exercised: agent
execution, models/providers, tools, permissions, sessions, memory,
typed output, delegation, diagnostics.

### Real runs

- Live-data run, 2026-12-08: **Risk-Off (low confidence)** — BTC
  dominance 55.24%, market cap $1.710T (-0.574% 24h), breadth 45.0%
  advancers; skeptic flagged BTC dominance 0.24 from its band edge.
  Full output: `examples/sample-briefing.md`. Diagnostics:
  `llm_calls=13, tool_calls=5, tool_errors=0`, one save approval,
  113 stream events.
- The default model path is a deterministic local endpoint
  (`regimedesk-scripted-1`) over the documented OpenAI-compatible
  provider route, so the run reproduces offline at $0 with every SDK
  block executing for real. Live-model switches (Cortensor Portal,
  OpenRouter, Z.ai, Ollama) are one flag; the demo video shows the
  scripted-provider run against live CoinMarketCap data and explains
  the one-flag switch to a hosted live model.
- Tests: **51 passing** (`python -m unittest discover -s tests`),
  including full offline integration runs (approved save, memory
  recall across runs, denied-save honesty).

### Submission checklist

- [x] Public source repository + README with setup/run instructions
- [x] OpenMinion SDK workflow explained (above + README)
- [x] One working example (`examples/sample-briefing.md`) + 1–5 min demo video
- [x] Building Blocks Tested note (`BUILDING_BLOCKS_TESTED.md`)
- [x] What We Learned note (`WHAT_WE_LEARNED.md`)
- [x] MIT license, `PROJECTS.yml`, `STATUS.md`, `RELEASE.md` per repo convention

Research aid only — not financial advice. Data: CoinMarketCap keyless
public API (no key, no credits).
