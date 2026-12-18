# Cortensor Night Shift

[![CI](https://github.com/bck-stack/night-shift/actions/workflows/ci.yml/badge.svg)](https://github.com/bck-stack/night-shift/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

Night Shift is a PyClaw (OpenMinion) agent that has watched the Cortensor network unattended since 3 Dec 2026. Every 15 minutes it records the explorer, dashboard and Portal signals; every morning it posts a short report to a public Telegram channel, and no number reaches the channel unless it matches the stored data. It is also a field report on running an OpenMinion agent for 7 days without a human: what held up, what broke, and the fixes we sent upstream.

**7-day unattended run (VM, 3 Dec 08:02 to 10 Dec 08:02 UTC):** 4,055 collections OK and 1 failed (an upstream timeout, [item 10](docs/FIELD-REPORT.md#found-in-the-second-days-report-and-logs-4-dec-2026)); 7 of 7 morning reports delivered, every posted number taken from the store; 0 crash restarts, 1 in-loop recovery; peak memory 199 MB of a 700 MB cap; 38 Cortensor Portal requests from 5 to 10 Dec. Numbers, Portal results and cost in [the 7-day run](docs/FIELD-REPORT.md#the-7-day-run-3-dec-0802--10-dec-0802-utc); every process start in the [field report](docs/FIELD-REPORT.md#process-starts-on-the-vm-all-planned).

**Demo video (2 min):** https://youtu.be/NE9oUW226Rg: the week on the channel, the checks behind each number, the Portal probe, /watch and /ask for node operators, and the upstream fixes.

**Try it in 3 minutes:** read the [Telegram channel](https://t.me/s/cortensor_night_shift), open the [status page](https://bck-stack.github.io/night-shift/status/), then run one live collection and a grounded report with no key:

```bash
git clone https://github.com/bck-stack/night-shift && cd night-shift
uv run --python 3.12 night-shift collect
uv run night-shift report --no-telegram --no-model
```

Every judging criterion with its evidence is on one page: [`docs/JUDGES.md`](docs/JUDGES.md).

## For the Judges

- **What it is**: An autonomous **PyClaw (`openminion==0.1.26`)** operations monitor for the Cortensor network that collects 15-minute telemetry into SQLite, verifies morning digests twice before posting to Telegram ([`t.me/cortensor_night_shift`](https://t.me/cortensor_night_shift)), answers operator questions with stored facts only (`night-shift ask` and Telegram `/ask`, polled every 10 s), triages anomalies via an `investigator` handoff behind a human approval gate (`night-shift incidents` / `approve` / `reject`), and watches individual miner nodes via `/watch <address>`.
- **Live channels & status**: Telegram digest channel ([`t.me/cortensor_night_shift`](https://t.me/cortensor_night_shift)) and public status page, republished every hour from the running VM: https://bck-stack.github.io/night-shift/status/ (generator: `night-shift status-page --out docs/status`, publisher: [`deploy/publish-status.sh`](deploy/publish-status.sh)).
- **Upstream contributions**: two PyClaw (`openminion`) bugs found while building Night Shift were filed and confirmed by a maintainer, and each got a fix pull request: `memctl consolidate` needed a model key even with nothing to do ([issue #969](https://github.com/openminion/openminion/issues/969), [PR #982](https://github.com/openminion/openminion/pull/982)), and the `--demo` help promised a behaviour `run` does not have ([issue #968](https://github.com/openminion/openminion/issues/968), [PR #983](https://github.com/openminion/openminion/pull/983), approved, merged as `e5741fc8` and released in openminion 0.1.26 on 10 Dec 2026). PR #982 is still in review. Details in [`docs/FIELD-REPORT.md`](docs/FIELD-REPORT.md#bugs-found).
- **Portal status (honest)**: a Cortensor Portal key (`https://api.cortensor.app/v1`) has been live on the VM since 4 Dec 2026 23:11 UTC. OpenRouter (Gemini 2.5 Flash-Lite) keeps drafting the report, because in our measurement Portal models took 39 to 49 s for a short report and did not finish the full draft inside the 90 s turn limit; every morning report also runs the same prompt on Portal (`oss-20b`) side by side, after the report is sent, and logs latency and grounding ([field report](docs/FIELD-REPORT.md#cortensor-portal-measured-before-switching-it-on-4-dec-2026-2305-utc)).

### How to Test in a Few Minutes

You need Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/) (`curl -LsSf https://astral.sh/uv/install.sh | sh` on Linux and macOS). Run every step from the repository root, in the shell where you activated the environment in step 1. Checked on Ubuntu 24.04 and Windows 11 from a fresh clone on 10 Dec 2026.

1. **Install and run the test suite (no API keys required; the suite takes about 2 minutes)**:
   ```bash
   uv venv --python 3.12
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   uv pip install -e ".[dev]"
   cp .env.example .env
   pytest -v
   ```
   Expected summary: `253 passed` (all collectors, grounding checks, anomaly rules, approval gates, supervisor recovery, verifier subagent, fallback chain, `/watch`, `/ask`, fast command polling, SQLite payload pruning, and status page tests run offline against recorded real fixtures and local mock HTTP servers).

2. **Offline replay of the recorded sample soak (`runs/sample-soak/`, ~37 minutes of 5-minute collection cycles, 61 events)**:
   ```bash
   night-shift replay runs/sample-soak
   ```
   Expected output excerpt: `"total_events": 61`, `"ok": 53`, `"fail": 0`, `"p50_ms": 684.09`, `"peak_rss_mb": 144.91`, `"drifts": []`.

3. **One live collection cycle + grounded report + operator Q&A (no API key required)**:
   ```bash
   night-shift collect
   night-shift report --no-telegram --no-model
   night-shift ask --no-model "What is the current block time and active node count?"
   ```

4. **Model-backed report with an OpenRouter model**:
   Set `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` in `.env`, then run:
   ```bash
   night-shift report --no-telegram --fallback-chain
   ```

---

## OpenMinion SDK Workflow

1. **Deterministic collection**: plain Python collectors (`collectors.py`) run every 15 minutes and store raw numbers in SQLite (`storage.py`). Routine telemetry never costs a model call.
2. **Agent turns only where a model helps**: `Agent.run` writes the morning digest, an `investigator` handoff triages anomalies, and a read-only `verifier` subagent audits the digest. Providers fail over Portal -> OpenRouter primary -> OpenRouter backup -> Ollama -> deterministic report.
3. **Checks before anything is posted**: the model writes the report; every number must match stored data (`verify_report_grounding`), each fixed line must carry its own metric (`report_lines_match_metrics`), the layout must hold, and the verifier must answer `APPROVED` or `CORRECTED`. If any check fails, the deterministic report built from the same numbers is sent instead, with the reason recorded. The Portal, "What changed" and "Incidents" lines are computed from stored values and placed into the draft.
4. **Human approval for incident notes**: the publishing tool is `@tool(dangerous=True)`; notes wait for `approval_callback` and expire on a UTC deadline.
5. **Memory and maintenance**: each delivered report is stored as a fact in the `agent:night-shift` memory scope and read back the next morning; `memctl consolidate` runs daily, `openminion doctor --json` hourly.

The **Building Blocks Tested** and **What We Learned** notes are in [`docs/FIELD-REPORT.md`](docs/FIELD-REPORT.md#building-blocks-tested): all ten building blocks the hackathon names are covered, nine of them used in the running agent (skills are not used, and the table says why), each with the file or test that shows it.

## Architecture & Core Capabilities

1. **Deterministic Signal Collection (`collectors.py`, `storage.py`)**: Polls Cortensor Explorer (`explorer.cortensor.network/api/v2/stats`, `/blocks`), compact Dashboard endpoints (`db-be-mainnet1.cortensor.network/active-nodes-count`, `/active-nodes-stats`, `/all-node-version-summary`), and Cortensor Portal `/health`, storing raw JSON snapshots and rolling baselines in SQLite. See [`docs/SOURCES.md`](docs/SOURCES.md).
2. **Dual-Verified Telegram Morning Digest (`agent.py`, `grounding.py`, `telegram.py`)**: Summarizes daily changes against 7-day rolling baselines and OpenMinion memory continuity, checks every number against SQLite (`verify_report_grounding`), and audits the draft with a read-only `verifier` PyClaw subagent before sending.
3. **Verifier check, staged and real**: in [`runs/sample-soak/verifier_correction_example.json`](runs/sample-soak/verifier_correction_example.json) a deliberately wrong draft (`"Active nodes surged to 450 online with 99.8% uptime. Portal latency improved 40% overnight."`) goes through both checks: the numeric check flags `450` and `40%`, and the verifier subagent blocks it because the stored reading is 19 active nodes. A verifier reply without a verdict is audited once more in a fresh session, as happened in this run. Five real morning reports from the VM, with their verdicts and token counts, are in [`runs/vm-morning-reports/`](runs/vm-morning-reports/). Model text is sent only after an explicit `APPROVED`/`CORRECTED` verdict with every number grounded; otherwise the deterministic report built from the same stored numbers goes out (see FIELD-REPORT, 3 Dec).
4. **Provider Fallback Chain & Portal Side-by-Side Comparison (`config.py`, `agent.py`)**: Automatically fails over across `cortensor-portal` (when keyed) -> `openrouter` primary (`OPENROUTER_MODEL`) -> `openrouter` backup -> local `ollama` -> deterministic grounded formatter. When `CORTENSOR_API_KEY` is configured, every Nth report runs a side-by-side Portal latency/grounding check and logs `Portal requests served this week` to the status page.
5. **Human-Gated Incident Investigation (`incidents.py`)**: Flags Portal downtime, active-node drops (`>30%` below rolling mean), block-time spikes (`>2x` baseline), and multi-collector outages; delegates triage to `investigator` via OpenMinion `Handoff`; and gates public alerts behind `@tool(dangerous=True)` + `approval_callback` with strict UTC TTL expiry.
6. **Per-Node Operator Watch & Live `/ask` (`watch.py`, `agent.py`)**: Supports `/watch <0xAddress or 64-hex nodeId>`, `/unwatch`, `/status`, and `/ask <question>` (at most 5 an hour per chat and 20 an hour over all chats; the agent picks which stored records answer the question and the reply is those records, so its own wording, and any number it gets wrong, never reaches the chat) in Telegram private chats, polled every 10 seconds inside the supervisor between 15-minute collection cycles (capped at 10 addresses per chat, storing only public node addresses and chat IDs). Verified live on `db-be-mainnet1`: `/all-node-version-summary` + `/leaderboard` return HTTP 200 per-node state, while legacy `/stats/node/{address}` returns HTTP 404.
7. **Unattended Endurance Supervisor (`diagnostics.py`, `endurance.py`, `deploy/`)**: Daily UTC log rotation, 200 MB disk-cap pruning (preserving `sample-soak/` and `openrouter-20-turns/`), 7-day SQLite `raw_json` payload pruning (`prune_old_snapshot_payloads`, preserving all metrics), exponential outage backoff (`5s..300s`), atomic `heartbeat.json` & `supervisor_state.json` resume, and `MemoryMax=700M` systemd service for Debian 12 `e2-micro`.
8. **Cortensor Trust-Layer Probe (`night-shift trust-probe`)**: Probes `api.cortensor.app/v1/validate`, `api.cortensor.app/validate`, and `bardiel.tech/api/validate`; documents that unauthenticated public `/validate` JSON endpoints return HTTP 404 today, so numeric verification is enforced locally.

## Evidence & Field Evaluation

- [`docs/EVIDENCE.md`](docs/EVIDENCE.md) — Claim-to-evidence index and error/incomplete-work handling matrix
- [`docs/FIELD-REPORT.md`](docs/FIELD-REPORT.md) — PyClaw (`openminion`) `0.1.24 -> 0.1.25 -> 0.1.26` evaluation, OpenRouter 20-turn metrics, and bug log
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — Component diagram and SQLite/memory split
- [`docs/DEMO.md`](docs/DEMO.md) — 3-minute walkthrough
- [`docs/sample-report.md`](docs/sample-report.md) — Phone-formatted Telegram morning digest rendered from live metrics
- [`deploy/README.md`](deploy/README.md) — Linux `e2-micro` systemd deployment guide

## Honest Limits

- **Committed sample vs. live run**: `runs/sample-soak/` (61 events, ~37 minutes on 2 Dec) is the small offline sample that `replay` checks in CI. The 7-day run (3 Dec 08:02 to 10 Dec 08:02 UTC) runs on the always-on Linux VM (`deploy/night-shift.service`); its figures are on the status page and in the field report.
- **Portal is measured, not primary**: Portal runs side by side on every report from 5 Dec; it does not draft the posted report because its response time does not yet fit the turn limit: the side-by-side Portal turn (`gemma4` through a full OpenMinion turn) timed out at 120 s on every morning from 5 to 8 Dec, 4 of 4, while the direct daily probe of the same model answered on some days (figures in the field report). Since 8 Dec 19:39 UTC the side-by-side turn uses `oss-20b`, the model that answered the daily probe 6 of 6 times, and runs after the report is sent, so a slow Portal turn cannot delay the morning report; `gemma4` stays in the daily probe.
- **Public trust-layer `/validate` not open without auth**: Corgent/Bardiel validation requires authenticated router access; local SQLite numeric checks and the `verifier` subagent guard report accuracy in the meantime.
- **Native OpenMinion `schedule` requires daemon**: In `single-process` mode `APIRuntime.scheduler_readiness()` reports `daemon_unreachable`, so Night Shift runs its own lightweight Python supervisor loop (`night-shift supervise`) to stay within `~145 MB` RSS.

## License

[MIT License](LICENSE)
