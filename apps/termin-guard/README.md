# TerminGuard

**The model explains. The tool decides the money.**

An OpenMinion 0.1.27 agent for one specific person: a small Indonesian
architect who must approve a contractor's *termin* (progress-payment) claim
and fears paying for work that has no evidence. TerminGuard checks the claim
against the contract milestone schedule with a deterministic tool, holds half
the payable amount when required evidence is missing, and writes an
approval-gated report. Built for Cortensor Hackathon #5.

## Why this shape

Generic chat agents let the model invent percentages. Here the money math is
a pure, unit-tested function (`termin_guard/core.py`); the OpenMinion agent
must call it first and quote its verdict exactly. The report write is a
`dangerous=True` tool behind `approval_callback`, so nothing is written
without explicit approval.

## Quick start (free, zero API keys)

```bash
python3 -m venv .venv && .venv/bin/pip install "openminion==0.1.27" pytest
.venv/bin/python -m termin_guard doctor
.venv/bin/python -m termin_guard check examples/claim.json   # deterministic, no model
.venv/bin/python -m pytest -q                               # 9 tests
# Real model-backed run (zero-key endpoint; free tier = 1 reply/45s, and one
# agent turn makes 10+ LLM calls, so run the pacing proxy first):
.venv/bin/python -m termin_guard.pacing_proxy 8791 &
POLLINATIONS_BASE_URL=http://127.0.0.1:8791/openai NO_PROXY=localhost,127.0.0.1 \
  .venv/bin/python -m termin_guard agent examples/claim.json --approve-writes
```

Example verdict for `examples/claim.json` (structure milestone, 80% claimed,
rebar checklist missing): earned 28% of contract, **payable 14%**, decision
`PARTIAL`, 50% held until evidence arrives.

## Providers

- Default: zero-key OpenAI-compatible endpoint (`text.pollinations.ai/openai`,
  model `openai-fast`) so any judge can reproduce without keys or payment.
- `--provider cortensor`: native `CortensorProviderConfig`
  (`CORTENSOR_API_KEY` env) for Portal/router access. Portal is optional for
  qualification per the hackathon docs; we had no Portal key, so the live run
  uses the zero-key path and says so honestly.

## OpenMinion workflow

`APIRuntime.from_config` → `Agent(runtime, tools=[check_termin_claim,
write_claim_report])` → `agent.run(prompt, session_id, resume,
timeout_seconds=1200, approval_callback)`. See `BUILDING_BLOCKS_TESTED.md`
for the block-by-block matrix and `WHAT_WE_LEARNED.md` for feedback.
A bundled skill lives in `skills/termin-guard/SKILL.md`.

## Demo

Demo video (2:02): https://github.com/jkislew/termin-guard/blob/main/docs/termin-guard-demo.mp4
Script: `VIDEO_SCRIPT.md`. Live run transcript: `docs/live-run-1.txt` — honest status: the zero-key
upstream currently rejects system/tool-bearing requests (alias bug,
reproduced with curl; plain chat works), so the SDK run is blocked there;
retry the command above or use `--provider cortensor` with a Portal key.

## License

MIT. Dependencies: openminion 0.1.27 (Apache-2.0), pytest (MIT).
