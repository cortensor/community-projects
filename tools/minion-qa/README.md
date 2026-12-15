# MinionQA

**Release-readiness, preflight, and regression verification agent built with the OpenMinion 0.1 Python SDK.**

MinionQA audits local repositories and remote GitHub `owner/repo` targets for packaging completeness, secret hygiene, OpenMinion provider reachability, and bounded test execution—producing typed `QAReport` verdicts (`SHIP` / `HOLD` / `FAIL`) backed by a SQLite regression ledger linked to OpenMinion `session_id`, `trace_id`, and `run_id`.

---

## Architecture

```text
CLI (`minion-qa`)
 ├── probe   ──▶ Zero-token `agents.json` + `/models` (or Cortensor `/status`) probe
 ├── history ──▶ Application-owned SQLite `QALedger` (score & verdict regression tracking)
 └── audit
      ├── `--runtime agent` ──▶ `openminion.Agent(output_type=QAReport, forced_tools=..., approval_callback=...)`
      └── `--runtime api`   ──▶ `APIRuntime.submit_turn()` + `handle.stream()` + `resolve_approval()`
                                  │
                                  ▼
                       OpenMinion `@tool` Layer
                       ├── `qa_collect_evidence` (`READ_ONLY`, `idempotent=True`, `observed_at`)
                       └── `qa_execute_tests`    (`WRITE_SAFE`, approval-gated via `ActionPolicy`)
```

---

## Features

- **Dual OpenMinion SDK Surfaces:**
  - **High-level `openminion.Agent`:** `output_type=QAReport` Pydantic validation, `forced_tools`, `run_stream()` progress deltas, and `approval_callback`.
  - **Low-level `openminion.api.APIRuntime`:** `submit_turn()` idempotent submission, `handle.stream(timeout_s=...)` typed `TurnChunk` events, interactive `chunk.kind == "approval"` (`phase == "requested"`) resolution (`allow_once` / `deny`), and deterministic `try/finally runtime.close()`.
- **Policy-Gated Test Execution:** `qa_execute_tests` is intentionally *not* marked `READ_ONLY`, causing OpenMinion's `ActionPolicy` to pause before running bounded `compileall` + `pytest`/`unittest` checks unless explicitly approved (`--approve-exec`).
- **Secret Hygiene & Cortensor Readiness:** Detects inline `api_key` values in `.openminion/agents.json`, exposed PAT/API keys, missing `README.md` / `LICENSE` / packaging manifests, and Cortensor `community-projects` files (`PROJECTS.yml`, `STATUS.md`, `RELEASE.md`), while filtering synthetic test fixtures and EIP-1967 storage slot constants.
- **Cross-Run Regression Ledger:** Persists every run in `.minion_qa_state/ledger.db` linking `request_id` with OpenMinion's `session_id`, `trace_id`, and `run_id` to compute `regression_delta` (`+N / -N points vs <prior_verdict>`).
- **Resilient Structured Recovery:** Recovers valid `QAReport` payloads even if a model wraps JSON in prose or leaks an open-weights tool envelope (`{"name": "respond", ...}` / `{"tool_calls": [...]}`).

---

## Installation

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Configure your OpenMinion agent (never commit real keys):

```bash
cp .env.example .env
# Set OPENAI_API_KEY in .env or configure .openminion/agents.json with api_key_env
```

---

## CLI Usage

### 1. Zero-Token Provider Probe

```bash
minion-qa probe --config .openminion/agents.json
```

### 2. Audit via `openminion.Agent` (`output_type=QAReport`)

```bash
minion-qa audit . --runtime agent --agent qa --config /path/to/agents.json
```

Audit a remote GitHub repository:

```bash
minion-qa audit openminion/openminion --runtime agent --agent qa --config /path/to/agents.json
```

### 3. Audit via `APIRuntime.submit_turn()` with Policy-Gated Test Execution

```bash
minion-qa audit . --runtime api --agent qa --config /path/to/agents.json --run-tests --approve-exec
```

### 4. Inspect Regression History

```bash
minion-qa history
```

### 5. Machine-Readable JSON / File Export

```bash
minion-qa audit . --json --out docs/demo/qa-report.json
```

---

## Testing

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

---

## OpenMinion 0.1.26 SDK Findings

While building MinionQA against real models (`gemini-3.1-flash-lite`, `gemini-2.5-flash`, `gemini-3-flash`, and open-weights fallback mode), we documented several concrete SDK behaviors and fixes in [`docs/SDK_FINDINGS.md`](docs/SDK_FINDINGS.md).

---

## License

MIT — see [`LICENSE`](LICENSE).

---

## Hackathon #5 Documentation & Upstream Contributions

- **Building Blocks Tested:** [`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md)
- **What We Learned (Actionable SDK Feedback):** [`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md)
- **Detailed SDK Field Notes:** [`docs/SDK_FINDINGS.md`](docs/SDK_FINDINGS.md)
- **Verified Outputs:** [`docs/demo/sample-audit.json`](docs/demo/sample-audit.json), [`examples/sample-agent-brief.txt`](examples/sample-agent-brief.txt), [`examples/sample-api-brief.txt`](examples/sample-api-brief.txt)
- **Demo Video (1m 12s):** [`docs/demo/minion-qa-demo.mp4`](docs/demo/minion-qa-demo.mp4)
- **Upstream OpenMinion Contributions:**
  - Bug report: [openminion/openminion#1168](https://github.com/openminion/openminion/issues/1168)
  - Fix PR: [openminion/openminion#1169](https://github.com/openminion/openminion/pull/1169) (`fix(api): scan subsequent JSON objects and respond envelopes in Agent._coerce_output`)
  - Closure-gate report: [openminion/openminion#1170](https://github.com/openminion/openminion/issues/1170)
  - Closure-gate bridge fix PR: [openminion/openminion#1194](https://github.com/openminion/openminion/pull/1194) (`fix(llm): preserve JSON-valued text fields in bridge argument normalization`)
