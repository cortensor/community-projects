# VetMinion

Bounty & hackathon legitimacy vetting agent built on the **OpenMinion 0.1
Python SDK** (`openminion==0.1.26`) for Cortensor Hackathon #5.

- **Source repository (full code, tests, examples):**
  https://github.com/muse-ebyy-agent/vetminion
- **DoraHacks BUIDL:** https://dorahacks.io/build/54176
- **Demo video (72s, real-model run transcripts):** `demo/vetminion-demo.mp4`
  in this folder, also in the source repo at `demo/vetminion-demo.mp4`
- **Feedback notes:** `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md`
  in this folder

## What it does

Give it a listing (URL or file). It loads the listing, extracts deterministic
facts (prize pool, winner slots, entry fees, deposit/volume traps, wallet
pairing asks, AI-generated bans, KYC, payout asset, staking locks), scores
them with a transparent rubric, recalls prior vettings from a durable ledger,
and produces a structured verdict — **gas / conditional / skip** — with
evidence quotes. Nothing is written to disk until a human approves the exact
bytes (sha256 shown at the approval prompt).

Zero-budget builders drown in listings. Most are fine; some quietly require
entry fees, deposits, trading volume, third-party wallet pairing, or ban
AI-generated entries outright. VetMinion encodes those standing rules as a
deterministic rubric the model explains but cannot override, so every verdict
is grounded in quotable evidence from the listing itself.

## Install & run

Python 3.11+.

```bash
git clone https://github.com/muse-ebyy-agent/vetminion
cd vetminion
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Real-model run (Z.ai free tier `glm-4.7-flash` supports function calling and
structured output; other OpenMinion providers work the same way, e.g.
`--provider cortensor-portal` with `CORTENSOR_API_KEY`, `--provider ollama`,
`--provider groq`):

```bash
export ZAI_API_KEY=<your free key>
python -m vetminion vet "https://superteam.fun/earn/listing/create-and-earn-with-transit-share-your-trading-experience" --approval ask
```

Offline demo (no API key; echo mode installs a disclosed deterministic
completer because the echo provider never emits tool calls on its own — the
SDK still executes tools, enforces the action policy, persists the session,
validates structured output, and asks approval before writing):

```bash
python -m vetminion vet examples/transit-listing.txt --provider echo --approval yes
python -m vetminion vet examples/cortensor-h5.txt --provider echo --approval yes
python -m vetminion vet examples/fee-trap-listing.txt --provider echo --approval yes
python -m vetminion history
python -m vetminion doctor
python -m pytest -q   # 8 passed
```

## How the OpenMinion SDK is used

- **Agent + tools:** `Agent(instructions, output_type=Verdict, tools=[...])`
  with five `@tool` functions. Read-only tools declare
  `min_scope="READ_ONLY", idempotent=True` and run without a prompt under the
  default action policy; `write_brief` goes through the approval callback.
- **Reference-based tools:** the runtime truncates large tool outputs in the
  model context, so `load_listing` stores text server-side and returns a
  `listing_id` + preview; extract/score work from the id.
- **Structured output:** the final answer is coerced into a Pydantic
  `Verdict`; on `AgentOutputValidationError` the CLI retries once with the
  validation error fed back to the model.
- **Sessions & memory:** runs take a `--session-id`; OpenMinion persists the
  session in its state DB, and `recall_history` reads the project ledger so
  repeat sponsors are recognized.
- **Diagnostics:** `vetminion doctor` wraps `openminion status readiness`
  and `openminion doctor --check-turn --json`.
- **Timeouts:** hosted turns get 300 s (tool-calling turns on free hosted
  models can exceed 180 s); echo gets 120 s.

## Example results

Real runs live in `examples/output/` in the source repo. Headline results:
Transit listing → **gas (75/100)**; Cortensor Hackathon #5 itself →
**conditional (50/100)** (token payout + staking lock + possible KYC);
synthetic fee-trap → **skip (0/100)**.

MIT licensed. Built for Cortensor Hackathon #5 (OpenMinion Builder Challenge).
