# DryUndo

[![DryUndo CI](https://github.com/Mzee04/dryundo/actions/workflows/ci.yml/badge.svg)](https://github.com/Mzee04/dryundo/actions/workflows/ci.yml)

Before you run a database migration, DryUndo runs it on a copy, shows exactly what data it would destroy, and proves the rollback brings every row back.

DryUndo is a SQLite migration safety proof & OpenMinion 0.1.27 agent built for **Cortensor Hackathon #5**. It copies the database, computes a logical SHA-256 checksum of schema and rows, diffs exact rows losing data, runs up + down on a fresh copy (`MATCH` vs `MISMATCH`), and pauses on OpenMinion's `@tool(dangerous=True)` `approval_callback` before touching the real database file.

- **Public GitHub Repo:** https://github.com/Mzee04/dryundo
- **Live Demo:** https://dryundo.onrender.com
- **Demo Video:** https://youtu.be/TRrOujbWzF8
- **Building Blocks Matrix (10 blocks):** [`BUILDING_BLOCKS.md`](BUILDING_BLOCKS.md)
- **One-Command Repro Scripts (7 findings):** [`findings/`](findings/)
- **What We Learned:** [`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md)
- **Demo Shot List:** [`docs/DEMO.md`](docs/DEMO.md)

## Quick Start

```sh
sh scripts/run.sh
```

Open http://127.0.0.1:8000 and click **Fire it for me** (no API key required in **REPLAY MODE** — the SQLite copy, checksums, diff, and Approve/Deny file-hash verification are 100% real).

To run a real model-backed OpenMinion 0.1.27 turn:

```sh
cp .env.example .env   # add GROQ_API_KEY or OPENROUTER_API_KEY
python3 scripts/live_run.py
```

## Verified Live Model Receipt (`runs/live/receipt.json`)

Executed against **Groq `openai/gpt-oss-20b`** on `openminion==0.1.27` (`2026-12-19T07:32:40Z`):

- **Deny Gate (`f02-drop-email`):** `session_id="dryundo-groq-live-deny"`, `run_id="86d76b6d564b42218ec7c22e2ddeb290"` — model called `run_dry_check` (1,204 rows lose `customers.email`, rollback `MISMATCH`), attempted `apply_migration`, triggered OpenMinion `approval_callback` (`approval_id="fc_c8e71e7b-5787-4a70-9fbf-c865e02a39e3"`, `decision="deny"`), and left `real.db` SHA-256 **unchanged** (`b11578d6…a26`).
- **Approve Gate (`f01-add-column`):** `session_id="dryundo-groq-live-approve"`, `run_id="03514dcff1b64eb2aedd4d34e60f8157"` — model called `run_dry_check` (0 rows lost, rollback `MATCH`), triggered OpenMinion `approval_callback` (`approval_id="fc_ad947152-4343-41b7-8003-ed6660310a73"`, `decision="approve"`), applied migration, and changed `real.db` SHA-256 to `dfb45406…f5a`.
- **SDK Metadata Finding:** Even on a live Groq `openai/gpt-oss-20b` turn, `result.metadata["model"]` reports `"brain-orchestrator"` (recorded as `sdk_reported_model` in `runs/live/receipt.json`).

## OpenMinion 0.1.27 SDK Feature Map

| SDK Feature | File | What It Does in DryUndo |
|---|---|---|
| `Agent` & `config_path` | `dryundo/agents.py`, `scripts/live_run.py` | Runs coordinator turns against Groq, OpenRouter, or echo profiles |
| `@tool(min_scope="READ_ONLY")` | `dryundo/tools.py`, `scripts/live_run.py` | Safe read-only schema inspection, dry-run diff, and rollback proof |
| `@tool(dangerous=True)` | `dryundo/tools.py`, `scripts/live_run.py` | Gates `apply_migration` behind confirmation before writing `real.db` |
| `approval_callback` | `dryundo/approvals.py`, `scripts/live_run.py` | Synchronous `(tool_name, args, approval_id) -> bool` Deny/Approve bridge |
| `session_id` pinning | `dryundo/agents.py`, `dryundo/service.py` | Provider-prefixed session IDs carrying operator rules across migrations |
| `output_type` (Pydantic) | `dryundo/agents.py` | Typed `MigrationVerdict`, `RollbackPlan`, and `ReviewDecision` schemas |
| `subagent` | `dryundo/agents.py` | `rollback-author` child agent sharing parent runtime |
| `Handoff` | `dryundo/agents.py` | Optional `transfer_to_reviewer` reviewer handoff |
| `openminion doctor` | `.github/workflows/ci.yml`, `runs/doctor/` | Automated runtime health check in CI |

## Relevance to Cortensor Builder Workflows

Cortensor node and router operators maintain local SQLite state databases tracking miners, inference sessions, and task verdicts. A bad schema migration on node state can silently wipe in-flight session tracking. DryUndo ships `fixtures/cortensor.db` (`c01-drop-session-state`: `ALTER TABLE sessions DROP COLUMN state;`) demonstrating how DryUndo catches **40 rows losing `sessions.state`** and a rollback **`MISMATCH`** before any operator approves a write.

## Tests & Benchmark

```sh
make test
make benchmark
```

- **Labelled Suite (`runs/benchmark/results.json`):** 17/17 verdicts correct, 17/17 rollback classifications correct (6 `MATCH`, 9 `MISMATCH`), 16/16 denial file-hash checks unchanged.
- **Limits:** SQLite only. Custom SQL blocks `ATTACH DATABASE` and `VACUUM INTO`. Hosted ephemeral disks reset demo projects on restart.
