# RegimeDesk — Market Regime Research Agent

A small, working [OpenMinion 0.1](https://github.com/openminion/openminion)
Python SDK agent that produces a daily crypto **market-regime briefing**:
it fetches live public market data, classifies the regime
(Risk-On / Neutral / Risk-Off) from four independent signals, challenges
its own call with a skeptic subagent, remembers yesterday's verdict, and
saves the briefing only after operator approval.

Built for **Cortensor Hackathon #5** by Swarnnim Agnihotri.

## What a run produces

```markdown
# Market Regime Briefing — Risk-Off

**Risk-Off (low confidence): BTC dominance 55.24%, market cap $1.710T
(-0.574% 24h), breadth 45.0% advancers.**

## Signal votes

| Signal | Value | Vote | Reading |
|---|---|---|---|
| btc_dominance | 55.24% | risk-off | capital hiding in BTC; alts out of favour |
| market_cap_change_24h | -0.574% | neutral | market cap roughly flat on the day |
| stablecoin_share | 15.44% | risk-off | large stablecoin share: cash parked defensively |
| breadth_advancers | 45.0% | neutral | mixed participation across top assets |

## What changed
Regime unchanged versus the previous briefing (Risk-Off, 2026-12-08T02:51Z).

## Skeptic check
No signal actively dissents, but market_cap_change_24h, breadth_advancers
sat in the neutral band. … Weakest signal: btc_dominance sits closest to
its band edge (0.24 away) … Flip trigger: Breadth advancers rising above
60% while BTC dominance falls under 55%.
```

A full real run is in [`examples/sample-briefing.md`](examples/sample-briefing.md).
Research aid only — not financial advice.

## Why this agent

The hackathon suggests research-brief and monitoring agents. A regime
briefing is a workflow a trader actually repeats daily, it needs live
data (so tools matter), it benefits from memory (what changed since
yesterday?), and a directional market call deserves an adversarial
second opinion (delegation). The deterministic classifier keeps the
verdict reproducible and auditable: every number in the briefing traces
to a CoinMarketCap response field, and the model never invents figures.

## OpenMinion SDK workflow

One durable session (`regimedesk-daily`), three phases:

1. **Draft** — the main `Agent` runs with `forced_tools=["fetch_global_metrics"]`,
   then calls `fetch_breadth`, `classify_regime` (passing the two tool
   outputs unchanged), and `recall_briefings`, and returns a typed
   draft `RegimeBriefing` (Pydantic `output_type`).
2. **Skeptic** — a bounded `subagent()` child receives the draft
   evidence and returns a typed `SkepticNote`: strongest counter-case,
   weakest signal, one concrete flip trigger.
3. **Finalize** — the main agent (same session) incorporates the skeptic
   note, calls the approval-gated `save_briefing` write tool
   (`WRITE_SAFE`, non-idempotent → `approval_callback`), and returns the
   final typed briefing. `run_stream` progress events and run `stats`
   are reported as diagnostics.

Building blocks exercised: agent execution, tools with risk scopes,
forced tools, permissions/approvals, sessions, memory (session +
app-owned JSONL store), typed output, delegation, streaming events,
provider/timeout/validation error handling, and model/provider
switching. Per-block evidence is in
[`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md); product
feedback in [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md).

### The classifier (deterministic, in `regimedesk/regime.py`)

| Signal | Risk-On | Neutral | Risk-Off |
|---|---|---|---|
| BTC dominance | < 48% | 48–55% | > 55% |
| Total mcap 24h Δ | > +2% | −2%…+2% | < −2% |
| Stablecoin share | < 10% | 10–15% | > 15% |
| Breadth (% advancers, top 100) | > 60% | 40–60% | < 40% |

Verdict = majority direction (a Risk-On/Risk-Off tie resolves to
Neutral). Confidence: 4/4 agree → high, 3/4 → medium, else low.

### Data source

CoinMarketCap's **keyless** public API
(`https://pro-api.coinmarketcap.com/public-api`): no key, no credits,
no card. The client retries HTTP 429 / rate-limit error codes with
15s/30s/60s backoff and fails loudly otherwise — the agent reports
"data unavailable" instead of fabricating a verdict.

## Setup and run

Requires Python 3.11+.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # openminion==0.1.25

# Environment diagnostics (SDK version, CMC reachability)
.venv/bin/python -m regimedesk check

# Full briefing run (offline scripted model by default, $0)
.venv/bin/python -m regimedesk run --auto-approve yes --out examples/sample-briefing.md

# Interactive approval for the save write (default)
.venv/bin/python -m regimedesk run

# Stored briefing history (the agent's long-term memory)
.venv/bin/python -m regimedesk history

# Tests (51 tests: unit + full offline integration)
.venv/bin/python -m unittest discover -s tests
```

### Model paths

The default provider is a **deterministic local scripted endpoint**
(`regimedesk-scripted-1`) served in-process over the documented
OpenAI-compatible provider route. It is a test double for the *model*
only: every OpenMinion building block executes for real, which makes
runs reproducible at $0 with no keys. (OpenMinion 0.1.25's built-in
`StubProvider` cannot be selected from config — see
`BUILDING_BLOCKS_TESTED.md`, finding B1.)

Swap in a live model with no code change:

```bash
# Cortensor Portal (needs CORTENSOR_API_KEY)
CORTENSOR_API_KEY=... .venv/bin/python -m regimedesk run --provider cortensor-portal

# OpenRouter free model (needs OPENROUTER_API_KEY)
OPENROUTER_API_KEY=... .venv/bin/python -m regimedesk run --provider openrouter

# Z.ai free model (needs ZAI_API_KEY)
ZAI_API_KEY=... .venv/bin/python -m regimedesk run --provider zai

# Local Ollama (no key; needs a fast model/GPU — a 3B model on a
# 1.5-vCPU VM timed out inside the runtime's internal calls, see
# BUILDING_BLOCKS_TESTED.md B4)
.venv/bin/python -m regimedesk run --provider ollama --model qwen2.5:3b
```

Credentials are read from the environment by OpenMinion's provider
presets; none are stored in this repo.

## Repository layout

```
regimedesk/
  cmc.py            Keyless CoinMarketCap client (stdlib only, 429 backoff)
  regime.py         Deterministic 4-signal regime classifier + breadth
  tools.py          OpenMinion @tool functions (4 read-only, 1 approval-gated write)
  schemas.py        Pydantic output types: RegimeBriefing, SkepticNote
  store.py          JSONL briefing store (long-term memory)
  agent.py          Three-phase workflow wiring, approvals, fallback render
  scripted_model.py Deterministic offline model endpoint (OpenAI-compatible)
  render.py         Markdown briefing renderer
  cli.py            run / history / check commands
tests/              51 unittest tests incl. full offline integration runs
examples/           Real generated briefing from a live-data run
```

## Safety and honesty rules

- The write tool is approval-gated; denying approval persists nothing
  and the briefing says so.
- If market data cannot be fetched after retries, the agent returns a
  "data unavailable" briefing — never a fabricated verdict.
- If model output fails schema validation, the run falls back to a
  deterministic render from live tool evidence and labels it as such.
- Every briefing carries: *Research aid only — not financial advice.
  Verify before acting.*

## License

MIT — see [`LICENSE`](LICENSE).
