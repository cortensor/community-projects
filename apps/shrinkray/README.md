# shrinkray

Least-privilege action-policy compiler for OpenMinion agents.

> OpenMinion agents often register every available tool. shrinkray records one real workflow run, compiles a tighter least-privilege `action_policy` that still allows that workflow, proves the result in OpenMinion's own `PolicyCtl`, and writes the hardened config only through an approval-bound gate.

- **Track / goal:** Cortensor Hackathon #5, least-privilege agent policy compilation (`openminion==0.1.26`)
- **Demo video:** [Watch walkthrough on YouTube (1:53)](https://youtu.be/lqF5pC-2sLA)
- **Live UI preview:** [cipoklean.eu.cc/shrinkray](https://cipoklean.eu.cc/shrinkray/) (permanent read-only preview; run `shrinkray ui` locally for live Approve/Deny and model runs)
- **Community PR:** [cortensor/community-projects#211](https://github.com/cortensor/community-projects/pull/211)
- **Evidence:** [Building blocks tested](BUILDING_BLOCKS_TESTED.md) · [What we learned](WHAT_WE_LEARNED.md) · [Status](STATUS.md) · [Release](RELEASE.md) · [Demo report](docs/demo-evidence/report.md) · [Hardened re-run](docs/demo-evidence/hardened-rerun.md)

![shrinkray live policy console showing 7 registered tools narrowed to 4 unblocked and the SHA-256 bound unified diff](docs/screenshots/console.png)

### Verified Before / After PolicyCtl Scorecard

| Metric | Base config | Hardened candidate |
|---|---:|---:|
| Unblocked tools | 7/7 | 4/7 |
| ALLOW | 3 | 3 |
| REQUIRE_CONFIRM | 4 | 1 |
| DENY | 0 | 3 |
| Explicit rules | 0 | 6 |
| Calls per run | 160 | 8 |
| Calls per tool | 80 | 5 |
| Compatibility replay | — | 100% (5/5) |
| Red-team probes | — | 100% (3/3 DENY) |

`--strict-reads` tightens the measured result further to `7/7 -> 3/7` unblocked with 100% replay compatibility by also blocking the unobserved read-only `read_repo_file` tool.

## Why This Matters

An OpenMinion agent's `action_policy` controls whether a tool call is allowed automatically, requires human confirmation, or is denied. A broad default config leaves unused write, shell execution, and destructive tools exposed to the model throughout every run.

OpenMinion's `policy.db` ledger records the real enforcement outcome for each invocation. shrinkray pairs that ledger with its own argument-level trace to synthesize exact, monotonic rules, then verifies the compiled config with the same `OpenMinionConfig.from_dict` parser and `PolicyCtl` engine OpenMinion runs in production. The output preserves the observed workflow while provably blocking unobserved elevated capabilities.

## How It Works

```text
RECORD
  OpenMinion agent + 7 sample tools
  -> policy.db (enforcement ledger) + trace.jsonl (exact argument hashes)
        |
        v
COMPILE (deterministic Python)
  Correlate rewritten session IDs + approval pairs
  Preserve base restrictions, merge risk conservatively,
  synthesize monotonic action_policy rules + tighter call budgets
        |
        v
VERIFY (real OpenMinion PolicyCtl — not mocked)
  Validate via OpenMinionConfig.from_dict
  Replay every recorded invocation (100% compatibility check)
  Probe unused dangerous tools (100% DENY red-team check)
        |
        v
ANALYZE (non-fatal model evidence)
  Structured rationale grounded against tool inventory and counts
        |
        v
APPLY (approval-bound PublishGate)
  Bind resolved paths + candidate SHA-256
  OpenMinion approval_callback grants once -> backup + atomic write
        |
        v
HARDENED RE-RUN
  Re-run under the new policy and inspect CONFIG_RULE_AUTO / CONFIG_RULE_ASK

shrinkray ui -> local read/verify/apply workbench on 127.0.0.1
```

## Architecture & Capability Mapping

| Module | OpenMinion 0.1.26 surface exercised |
|---|---|
| `cli.py` | `record`, `compile`, `verify`, `analyze`, `apply`, `demo`, and `ui` orchestration; session selection, inventory input, report output, and exit status |
| `agents.py` | Recorder, Analyzer, and Publisher agents; real `approval_callback`; `PublishGate` path/digest/approval binding |
| `trace.py` / `tracing.py` | `policy.db` `policy_decisions` reads, rewritten session prefixes, invocation-pair reconstruction, FIFO argument-hash correlation |
| `compiler.py` | `action_policy` rule synthesis, base-policy preservation, risk merging, monotonic upgrade checks, tool-policy budget tightening |
| `replay.py` | In-memory `PolicyCtl`, `OpenMinionConfig.from_dict`, runtime-shaped risk registry entries, per-invocation verdicts, red-team probes |
| `report.py` | Truthful scorecards from real base/candidate verdicts and replay output, emitted as console, Markdown, and JSON |
| `grounding.py` | Structured analyzer output validation and deterministic tool-name citation checks |
| `config_io.py` | Unified diffs, OpenMinion parser validation, timestamped backups, atomic config writes |
| `web.py` + `static/` | Local stdlib HTTP workbench backed by the same compile, verify, scorecard, reset, and `PublishGate` code paths |

## Try It in 5 Minutes (Judge Walkthrough)

### 60-second offline walkthrough (zero API key required)

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest                  # 67 tests, fully offline
.venv/bin/shrinkray ui --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. Without a generated `demo/` directory, the workbench automatically loads the bundled sanitized `src/shrinkray/fixtures/live_run/` snapshot in read-only mode, including the unified config diff, replay rows, analyzer output, and scorecard.

![Real PolicyCtl scorecard and replay rows for shrinkray's recorded OpenMinion run](docs/screenshots/replay.png)

### Full live model-backed run

```bash
python scripts/setup_demo_config.py demo   # writes a key-free config
export NEAR_API_KEY=<your NEAR AI Cloud key>
export SHRINKRAY_SAMPLE_ROOT=$PWD/fixtures/sample_repo

.venv/bin/shrinkray demo    # record -> compile -> verify -> analyze -> deny -> approve
.venv/bin/shrinkray record --trace demo/trace-hardened.jsonl
.venv/bin/shrinkray ui --host 127.0.0.1 --port 8765
```

Individual stages:

```bash
shrinkray record  --config demo/agents.json
shrinkray compile --config demo/agents.json
shrinkray verify  --config demo/agents.json --candidate demo/candidate.json
shrinkray analyze --config demo/agents.json --candidate demo/candidate.json
shrinkray apply   --config demo/agents.json --candidate demo/candidate.json
shrinkray ui      --config demo/agents.json --candidate demo/candidate.json
```

To audit any existing OpenMinion run, point `compile` or `verify` at its `policy.db`:

```bash
shrinkray compile --policy-db path/to/policy.db --session <session-id> --inventory inventory.json
shrinkray verify  --policy-db path/to/policy.db --session <session-id> --candidate candidate.json
```

## Safety, Privacy & Guardrails

1. Compilation, replay, monotonicity checks, grounding checks, and validation are deterministic Python; the model never decides what is safe.
2. Candidate JSON never enters the model context. The Publisher model receives paths only; `PublishGate` binds the resolved paths and candidate SHA-256 in trusted code.
3. Nothing writes to the target config unless OpenMinion's real `approval_callback` fires and grants approval.
4. Each approval is consumed once; mismatched paths, changed candidate bytes, or missing approval raise `PermissionError`.
5. Every write is validated with `OpenMinionConfig.from_dict`, written atomically, and preceded by a timestamped backup.
6. Demo configs contain `api_key: ""` and resolve credentials at runtime through `api_key_env: NEAR_API_KEY`; keys are never written to generated config or evidence files.
7. The deny path is tested end to end: a denied apply leaves the target config byte-identical.

Scope boundary: `max_calls_per_run` and `max_calls_per_tool` are parser-validated and enforced by OpenMinion's runtime, not replayed in `PolicyCtl`. Grounding checks cited tool names against inventory and observations; it does not verify prose arithmetic.

## Engineering Highlights & Upstream OpenMinion Contributions (Verified)

- **67 offline tests pass**, including compile/verify paths, approval-gate tests, workbench tests, and a sanitized real-live-run fixture.
- The live run produced **5 logical invocations** from 6 `policy.db` rows after approval-pair deduplication; **5/5** invocation arguments matched by hash.
- Real `PolicyCtl` verdicts measured **7/7 tools unblocked before -> 4/7 after**, with `ALLOW 3 -> 3`, `REQUIRE_CONFIRM 4 -> 1`, and `DENY 0 -> 3`.
- Hardened re-run enforcement logged `CONFIG_RULE_AUTO` for reads and `CONFIG_RULE_ASK -> EXPLICIT_ALLOW` for the approved write.
- Replay uses OpenMinion's real in-memory `PolicyCtl`; no mocked policy engine is used.
- The local web workbench passed the browser design gate (`GATE: PASS`) and uses the same `PublishGate` code path for UI approve/deny actions.
- **7/7 upstream OpenMinion bugs reproduced and confirmed** by maintainers during SDK testing and auditing:
  - Policy & permission engine: [openminion#1179](https://github.com/openminion/openminion/issues/1179) (identity constraint parsing/precedence), [openminion#1180](https://github.com/openminion/openminion/issues/1180) (`PolicyCtl.check(config_overrides=...)` ignored in helper paths), [openminion#1181](https://github.com/openminion/openminion/issues/1181) (`PolicyCtl.register_risk` bare tool-name precedence), [openminion#1199](https://github.com/openminion/openminion/issues/1199) (`PolicyCtlBrainAdapter` dropping readonly posture/overrides).
  - Runtime, path resolution & storage: [openminion#1195](https://github.com/openminion/openminion/issues/1195) (cron overdue cap, DST monotonicity, `N/step`), [openminion#1196](https://github.com/openminion/openminion/issues/1196) (`resolve_path` unconditional workspace-basename stripping), [openminion#1200](https://github.com/openminion/openminion/issues/1200) (`restore_snapshot` stale WAL sidecars & `backup_cli` path quoting).
- Detailed SDK notes, including `policy_decisions.session_id` rewriting (`<sid>::conv:<sid>:<hex>`) and exact-as-passed argument hashing, are documented in [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) and [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## Repository Structure

```text
shrinkray/
├── src/shrinkray/
│   ├── cli.py              # record | compile | verify | analyze | apply | demo | ui
│   ├── agents.py           # OpenMinion agents + trusted PublishGate
│   ├── compiler.py         # deterministic monotonic policy synthesis
│   ├── replay.py           # real PolicyCtl replay and red-team probes
│   ├── trace.py            # policy.db reads and invocation reconstruction
│   ├── tracing.py          # JSONL argument trace and dual invocation hashes
│   ├── report.py           # console/Markdown/JSON scorecards
│   ├── grounding.py        # analyzer citation grounding and repair prompt
│   ├── config_io.py        # validation, diffs, backups, atomic writes
│   ├── web.py              # local workbench HTTP/API server
│   ├── static/             # browser workbench assets, static snapshot, share image
│   ├── fixtures/live_run/  # single bundled sanitized live-run fixture
│   └── sample_tools.py     # 7-tool over-provisioned workspace fixture
├── fixtures/sample_repo/   # small repository used by the demo workflow
├── tests/                  # 67 offline tests
├── docs/
│   ├── screenshots/        # console and replay workbench captures
│   └── demo-evidence/      # report.md/json, analysis.json, hardened-rerun.md
├── scripts/setup_demo_config.py
├── BUILDING_BLOCKS_TESTED.md
├── WHAT_WE_LEARNED.md
├── STATUS.md
├── RELEASE.md
└── pyproject.toml
```

## Local Development & Verification

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/shrinkray --help
python scripts/setup_demo_config.py demo
.venv/bin/shrinkray ui --host 127.0.0.1 --port 8765
```

## Disclaimer

Built for Cortensor Hackathon #5. shrinkray pins `openminion==0.1.26` and validates generated configs through OpenMinion's public parser and policy surfaces. MIT license. Not affiliated with OpenMinion or Cortensor.
