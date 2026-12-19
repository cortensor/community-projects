# Garapan Watch

A read-only monitoring agent for daily testnet operations, built with the
**OpenMinion 0.1 Python SDK** for **Cortensor Hackathon #5**.

Every day a solo testnet operator runs a pile of small automations: faucet
claims, check-ins, volume pushes, XP farms, a trading bot. Each one writes
its own proof/log file, and failures hide in the noise — an emission that
quietly stopped 17 days ago, a faucet claim refused by a rate limit, a
leaderboard rank sliding. Garapan Watch reads those artifacts, flags
anomalies with deterministic rules, and asks a real model (through
OpenMinion) to write the daily brief — then stops at a human approval gate.
It never signs, spends, or posts anything by itself.

## Workflow

```
proof JSONs / strategy logs / run reports   (or bundled sample fixtures)
        |
        v
collectors.py   normalize -> ProjectStatus records        (read-only)
        |
        v
anomalies.py    deterministic rules -> Anomaly flags
                (emission_stopped, faucet_failed, volume_shortfall,
                 rank_dropped, equity_drop, run_blocked, stale_data,
                 step_skipped)
        |
        v
agent.py        OpenMinion Agent + run-scoped @tool functions
                (collect_status, detect_anomalies; READ_ONLY, idempotent)
                model narrates + prioritizes; numbers come only from tools
        |
        v
brief.py        markdown brief + human approval gate (posting = stub)
```

Design choice: **the model narrates, code decides.** Anomaly flags and every
number in the brief come from auditable deterministic code; the model only
summarizes and prioritizes what the tools returned. The agent has no tool
that can post, sign, or spend, so the approval gate cannot be bypassed by
prompt injection in a log file.

## Quickstart

```bash
python3.11 -m venv .venv   # OpenMinion 0.1.26 needs Python >= 3.11 && source .venv/bin/activate
pip install -r requirements.txt          # openminion==0.1.26

# 1) Deterministic brief from bundled sample data (no model, no key):
python -m garapan_watch.cli --sample --no-model --approve

# 2) Real model-backed run: configure any OpenMinion provider, e.g.
openminion setup --no-chat --provider gemini --model gemini-3.6-flash
#    (credential via GEMINI_API_KEY env var; or custom-openai-compatible
#     with --base-url / --model and OPENAI_COMPATIBLE_API_KEY)
python -m garapan_watch.cli --sample --approve

# 3) Your own artifacts instead of samples:
python -m garapan_watch.cli --date 2026-12-13 \
  --proof-dir ~/.airdrop-agent/proofs \
  --cardinal-log ~/workspace/airdrop-agent/cardinal/strategy.jsonl \
  --polyester-runs ~/workspace/polyester-trader/runs
```

`python -m garapan_watch` works too (same CLI). In sample mode the brief is
dated by the fixture snapshot (2026-12-13), not by the day you re-run it.
If the model provider fails, the CLI warns and still prints the
deterministic brief instead of dying. Malformed/corrupt artifact files are
flagged in the brief, never crash it.

Without `--approve` the CLI asks `Post this brief? [yes/no]`; answering no
(or no terminal at all) keeps it a local draft — it never auto-approves. Posting itself is a stub that prints what would be
sent — wire your own channel behind the gate if you want one.

Tests: `pip install pytest && python -m pytest tests/ -q` (7 tests,
including malformed-artifact and zero-claim-streak cases).

Sample output: [docs/sample-brief.md](docs/sample-brief.md) — a real
model-backed run (OpenMinion 0.1.26, free GLM-5.3-Flash via an
OpenAI-compatible endpoint) over the bundled fixtures, which are sanitized
snapshots of one real day (2026-12-13) across five testnet projects.

## OpenMinion SDK workflow used

- `Agent(instructions=..., tools=[...], forced_tools=[...], session_id=...)`
  context manager — run-scoped decorated tools, isolated session, clean
  runtime shutdown.
- `@tool(min_scope="READ_ONLY", idempotent=True)` — approval-policy
  classification for both tools.
- `agent.run(message, timeout_seconds=180)` returning `AgentRunResult.text`.
- `ProviderError` / `TurnTimeoutError` handled explicitly; the CLI
  falls back to the deterministic brief with a warning.
- Provider configured with `openminion setup --no-chat` (custom
  OpenAI-compatible endpoint); credentials only via environment variables.

Building blocks tested and rough edges found: see [FEEDBACK.md](FEEDBACK.md)
(also the "Building Blocks Tested" + "What We Learned" notes).

## Safety

- Read-only collectors; no keys, seeds, signing, spending, or mainnet.
- Sample fixtures contain no wallet addresses or secrets.
- Human approval required before anything would be posted; posting is a stub.
- AI-assisted development was used; the author can explain and demo the code.
