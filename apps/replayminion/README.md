# ReplayMinion — Cortensor Hackathon #5

> A lookahead-proof market replay lab for agents — decisions hash-chained
> before the future is revealed, mistakes audited into durable memory.

**Builder:** Magatti (solo)
**Source repository (public):** https://github.com/cupucepu/replayminion
**Demo video (2:08, real model-backed run):** https://youtu.be/LuNVmZftL_A
**DoraHacks BUIDL:** https://dorahacks.io/build/54859

## What it does

ReplayMinion forces an agent to decide on a deterministic market fixture
using only candles up to time t — future candles do not exist in the prompt
or the tool surface. Each BUY/SELL/HOLD decision is committed through a tool
and hash-chained into a log before the next candles are revealed, then
audited against the revealed future; punished decisions become durable
lessons injected into the next session. It helps builders prove a trading
agent is honest, and benchmark any inference provider/model on the identical
market fairly (also exposed as an MCP server). Simulated replay only — no
live trading, no profit promise.

## OpenMinion SDK workflow

OpenMinion 0.1.26 is the runtime: Agent execution per decision turn;
deterministic tools (`get_market_state`, `recall_lessons`, `place_decision`
receipt-only, `publish_report` dangerous behind an approval callback,
default deny); typed `TypedDecision` output (pydantic BaseModel); sessions
recorded when the SDK returns one; durable lesson memory across sessions.
Recorded real model run: Gemini `gemini-3.1-flash-lite` free tier via
OpenMinion provider config (8/8 decisions committed via tool in the demo
run, publish denied). Cortensor Portal access was not available during
development; the model path is a one-command switch
(`openminion setup --provider cortensor-portal --model oss-20b`).

## Run it

Offline baseline, zero keys (deterministic rule baseline, honestly labelled,
not a model):

```bash
git clone https://github.com/cupucepu/replayminion
cd replayminion
PYTHONPATH=src python3 -m replayminion.cli demo
```

Real model run: install `openminion==0.1.26`, configure your own provider
key, then `PYTHONPATH=src python -m replayminion.cli replay --brain agent`
(short demo: `--step-size 12 --max-decisions 8`). Tests:
`PYTHONPATH=src python3 -m unittest discover -s tests -v` (7/7).

## Submission checklist

- [x] Public source repository with README (setup + run instructions)
- [x] Short explanation of the OpenMinion SDK workflow (above + repo README)
- [x] One working example (offline demo + recorded real-model runs in `examples/`)
- [x] Demo video 1–5 minutes: https://youtu.be/LuNVmZftL_A
- [x] Building Blocks Tested note: [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)
- [x] What We Learned note: [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md)

## Findings highlight

F7: `NO_PROXY`/`no_proxy` containing `[::1]` silently kills the SDK's httpx
transport before any request leaves (every turn falls back; repro +
workaround in the findings note). F10: typed-output coercion runs on the
SDK's synthesized final text, so it can fail after a decision already
committed via tool. F11: a tool that returns post-reveal state leaks the
future into the deciding turn; receipt-only tool returns close it. Full
F1–F11 with repro steps in [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md).

License: MIT (see source repository).
