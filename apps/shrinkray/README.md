# shrinkray

Least-privilege action-policy compiler for OpenMinion agents.

> OpenMinion agents often register every available tool. shrinkray records one real workflow run, compiles a tighter least-privilege `action_policy` that still allows that workflow, proves the result in OpenMinion's own `PolicyCtl`, and writes the config only through an approval-bound gate.

- **Track / goal:** Cortensor Hackathon #5, least-privilege agent policy compilation
- **Capabilities:** trace correlation, monotonic policy synthesis, `PolicyCtl` replay, grounded analysis, approval-gated apply, local workbench UI
- **Live UI preview:** [cipoklean.eu.cc/shrinkray](https://cipoklean.eu.cc/shrinkray/) (permanent read-only preview; run `shrinkray ui` locally for live Approve/Deny and model runs)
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

An OpenMinion agent's `action_policy` controls whether a tool call is allowed automatically, requires confirmation, or is denied. A broad default config leaves unused write, exec, and destructive tools available to the model.

`policy.db` records the real enforcement outcome for each invocation. shrinkray uses that ledger plus its own argument-level trace to compile exact rules, then checks the result with the same parser and policy engine OpenMinion uses at runtime. The result is a config that preserves the observed workflow and blocks unobserved elevated capabilities.

## How It Works

```text
RECORD
  OpenMinion agent + sample tools
  policy.db decisions + trace.jsonl argument hashes
        |
        v
COMPILE
  Deterministic Python reads the recorded invocations
  emits exact action_policy rules + tightened budgets
        |
        v
VERIFY
  Real PolicyCtl replays every invocation
  unobserved elevated tools must DENY
  base restrictions must not become looser
        |
        v
ANALYZE
  Model writes bounded risk evidence
  deterministic citation grounding checks tool names
        |
        v
APPLY
  PublishGate binds resolved paths + candidate SHA-256
  approval_callback grants once; atomic write follows
        |
        v
HARDENED RE-RUN
  Record again under the new policy and inspect decisions

shrinkray ui -> local read/verify/apply workbench on 127.0.0.1
```

## Architecture & Capability Mapping

| Module | OpenMinion 0.1.26 surface exercised |
|---|---|
| `cli.py` | `record`, `compile`, `verify`, `analyze`, `apply`, `demo`, and `ui` orchestration; session selection, inventory input, report output, and process exit status |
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

Open `http://127.0.0.1:8765`. Without a generated `demo/` directory, the workbench automatically loads the sanitized `tests/fixtures/live_run/` snapshot (bundled inside installed wheels as `shrinkray/fixtures/live_run/`) in read-only mode, including the config diff, replay rows, analyzer output, and scorecard.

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

To audit an existing OpenMinion run, point `compile` or `verify` at its `policy.db`:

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
6. Demo configs contain `api_key: ""` and resolve the key at runtime through `api_key_env: NEAR_API_KEY`; keys are never written to generated config or evidence files.
7. The deny path is tested end to end: a denied apply leaves the target config byte-identical.

Scope boundary: `max_calls_per_run` and `max_calls_per_tool` are parser-validated and enforced by OpenMinion's runtime, not replayed in `PolicyCtl`. Grounding checks cited tool names against inventory and observations; it does not verify prose arithmetic.

## Engineering Highlights & SDK Feedback (Verified)

- **67 offline tests pass**, including compile/verify paths and a sanitized real-live-run fixture.
- The live run produced **5 logical invocations** from 6 `policy.db` rows after approval-pair deduplication; all **5/5** invocation arguments matched by hash.
- Real `PolicyCtl` verdicts measured **7/7 tools unblocked before -> 4/7 after**, with `ALLOW 3 -> 3`, `REQUIRE_CONFIRM 4 -> 1`, and `DENY 0 -> 3`.
- Hardened re-run enforcement logged `CONFIG_RULE_AUTO` for reads and `CONFIG_RULE_ASK -> EXPLICIT_ALLOW` for the approved write.
- Replay uses the real in-memory `PolicyCtl`; no mocked OpenMinion policy engine is used.
- The local web workbench passed the browser design gate with `GATE: PASS` and uses the same `PublishGate` code path for UI approve/deny actions.

Confirmed OpenMinion bugs are now tracked upstream; `WHAT_WE_LEARNED.md` separates those from documentation and DX feedback. Highest-signal items:

- `PolicyCtl.register_risk("tool_name", spec)` silently ignores bare tool names ([openminion#1181](https://github.com/openminion/openminion/issues/1181)).
- `policy_decisions.session_id` is rewritten to `<sid>::conv:<sid>:<hex>`, so exact session filters miss recorder rows.
- Invocation hashes use arguments exactly as passed, so default-valued arguments can produce different hashes; shrinkray records both variants.
- The echo provider's non-tool-calling limitation is documented in the programmatic quickstart, but `forced_tools` still silently no-ops for this workflow shape; see [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Repository Structure

```text
shrinkray/
├── src/shrinkray/
│   ├── cli.py            # record | compile | verify | analyze | apply | demo | ui
│   ├── agents.py         # OpenMinion agents + trusted PublishGate
│   ├── compiler.py       # deterministic monotonic policy synthesis
│   ├── replay.py         # real PolicyCtl replay and red-team probes
│   ├── trace.py          # policy.db reads and invocation reconstruction
│   ├── tracing.py        # JSONL argument trace and dual invocation hashes
│   ├── report.py         # console/Markdown/JSON scorecards
│   ├── grounding.py      # analyzer citation grounding and repair prompt
│   ├── config_io.py      # validation, diffs, backups, atomic writes
│   ├── web.py            # local workbench HTTP/API server
│   ├── static/           # browser workbench assets, static snapshot, share image
│   ├── fixtures/live_run/# bundled sanitized offline workbench fixture
│   └── sample_tools.py   # 7-tool over-provisioned workspace fixture
├── fixtures/sample_repo/ # small repository used by the demo workflow
├── tests/
│   ├── fixtures/live_run/# sanitized policy.db/trace/config evidence
│   └── *.py              # 67 offline tests
├── docs/
│   ├── screenshots/      # console and replay workbench captures
│   └── demo-evidence/    # report.md/json, analysis.json, hardened-rerun.md
├── scripts/setup_demo_config.py
├── BUILDING_BLOCKS_TESTED.md
├── WHAT_WE_LEARNED.md
├── STATUS.md
├── RELEASE.md
└── demo/                 # generated run artifacts (gitignored)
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
