# Demo Script — RegimeDesk (target 2–3 minutes)

Format: screen recording of a terminal, 1280×720 or larger, dark
terminal, font ≥ 16pt. Narrate over the recording (voice or captions).
Keep the whole video between 1 and 5 minutes. Record the live-model
segment (step 4) only after confirming the provider key works; if a
live provider is unavailable on recording day, show the provider-switch
commands and the offline run, and say so plainly.

## Script

**0:00–0:15 — Hook.**
"This is RegimeDesk, a market-regime research agent built on the
OpenMinion 0.1 Python SDK for Cortensor Hackathon #5. Every morning it
answers one question: is the crypto market Risk-On, Neutral, or
Risk-Off — and what would change the call?"

Show: `README.md` title + the sample briefing headline.

**0:15–0:30 — Diagnostics.**
Run: `.venv/bin/python -m regimedesk check`
"One command verifies the SDK version and that CoinMarketCap's keyless
API is reachable. No API key, no credits, no card — the whole workflow
runs at zero cost."

**0:30–1:15 — The run (approval moment).**
Run: `.venv/bin/python -m regimedesk run --out examples/sample-briefing.md`
(let it pause at the approval prompt)
"The agent fetches global metrics and top-100 breadth, classifies the
regime with a deterministic four-signal rule table, recalls yesterday's
briefing, and a skeptic subagent challenges the call. Before anything
is saved, the write tool stops for my approval — permissions are part
of the workflow, not an afterthought."
Press `y`. Let the briefing print.

**1:15–1:45 — Read the briefing.**
Scroll the output: signal-vote table, "What changed", skeptic check.
"Every number traces to a CoinMarketCap field — the model never invents
figures. The skeptic names the weakest signal and the exact flip
trigger, and the desk response records the counter-case instead of
hiding it. Research aid only, not financial advice."

**1:45–2:05 — Memory.**
Run: `.venv/bin/python -m regimedesk history`
"Briefings persist in a JSONL store, so tomorrow's run can say what
changed. Deny the approval and nothing is written — the briefing says
that too." (Optional 5-second cut: `--auto-approve no` diagnostics line
"approval denied … nothing persisted".)

**2:05–2:35 — Real model, same agent.**
Run one live path, e.g.:
`OPENROUTER_API_KEY=... .venv/bin/python -m regimedesk run --provider openrouter --auto-approve yes`
(or `--provider cortensor-portal` with `CORTENSOR_API_KEY`).
"The default run uses a deterministic local model so anyone can
reproduce it offline. The same agent code runs on a live model with one
flag — here is the identical workflow on a real hosted model."
Show the resulting briefing headline + diagnostics (`llm_calls`,
`tool_calls`, `tool_errors: 0`).

**2:35–2:50 — Tests and findings.**
Run: `.venv/bin/python -m unittest discover -s tests` (show "51 tests OK").
"Fifty-one tests, including full integration runs on the real runtime.
What we learned about OpenMinion's building blocks — including ten
findings with repro steps — is in BUILDING_BLOCKS_TESTED.md."

**2:50–3:00 — Close.**
"RegimeDesk: a useful daily workflow, honest about its evidence, built
on OpenMinion. Links are in the submission."

## Recording checklist

- [ ] Fresh store for the recording (`rm -rf briefings`) so "First
      briefing on record" → second run shows the memory comparison, or
      pre-seed one briefing so "What changed" is meaningful.
- [ ] Terminal scrollback shows the approval prompt clearly.
- [ ] No API keys visible on screen (export keys in a separate shell
      profile; never echo them).
- [ ] Video file also committed to the repo (`video/regimedesk-demo.mp4`)
      so judges can watch without external hosting.
- [ ] Duration between 60s and 300s; captions or narration intelligible.
