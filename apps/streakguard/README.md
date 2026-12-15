# StreakGuard

**A timezone-aware check-in streak auditor built on the OpenMinion 0.1 Python SDK.**
It tells you which daily streaks are safe, which are about to reset, and which
already broke — before the reset, not after.

Built for **Cortensor Hackathon #5**. Demo video: _link added at submission_.

## Why

Daily check-in programs (points, streaks, snapshot eligibility) punish one
missed day, and their day boundary is rarely your timezone. A 06:30 WIB
check-in is still "yesterday" in UTC; count UTC days and a perfect 7-day
streak silently reads as broken, bonus and all. StreakGuard computes every
streak in each project's own timezone, names the missed days, and reports
hours until the local reset.

## Proof

Deterministic core, no model needed:

```bash
python app.py --offline --now 2026-12-16T02:00:00Z
```

On the bundled example that reports Loqua at a 7-day streak with the
1,000-point bonus reached (3,100 points), PushChain with 2026-12-15 named as
the missed day, and SimpleChain at risk with 15 hours to reset.

Agent run (real model, OpenMinion runtime):

```bash
./run.sh --now 2026-12-16T02:00:00Z
```

## How it uses OpenMinion

- `@tool(min_scope="READ_ONLY", idempotent=True)` — `analyze_streaks`, the
  deterministic audit. The model must call it (`forced_tools`) and may only
  explain its output; it never computes dates itself.
- `@tool(min_scope="WRITE_SAFE", dangerous=True)` — `save_report`, the only
  write path, gated by OpenMinion's action policy through
  `approval_callback`. Deny the approval and nothing is written.
- Explicit `session_id` for continuity, `timeout_seconds` per run, and
  `ProviderError` / `TurnTimeoutError` handled as first-class outcomes.

See [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md),
[docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md), and
[docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md).

## Setup

Python 3.11+.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # openminion==0.1.25
.venv/bin/python -m unittest discover -s tests -v
```

Configure one real provider (any OpenMinion-supported backend works;
the demo was recorded against a free OpenAI-compatible endpoint, and the
same config shape works for Ollama, OpenRouter, or Cortensor Portal):

```bash
.venv/bin/openminion setup --provider ollama --model qwen2.5:1.5b --no-chat
# or: openminion setup --provider cortensor-portal --no-chat
./run.sh
```

Approval-gated save, both paths:

```bash
./run.sh --save out/report.md --approve yes   # writes after approval
./run.sh --save out/report.md --approve no    # writes nothing
```

## Input format

`examples/projects.json` — per project: `name`, `timezone`, `daily_points`,
`bonus_streak_days`, `bonus_points`.
`examples/checkins.csv` — `project,timestamp` with ISO-8601 timestamps
(UTC `Z` or any offset; naive values are treated as UTC).

## Limitations

- It audits a log you give it; it does not fetch check-ins from project
  sites or wallets.
- Verdicts are only as fresh as the log and the `--now` you audit against.
- The model explains; if the provider is down, `--offline` still produces
  the full deterministic report.

## Disclosure

Built with AI assistance, as the hackathon explicitly allows. All numbers in
the demo come from the deterministic core and its tests, not from the model.
MIT licensed.
