<p align="center">
  <img src="docs/screenshots/patchscout-logo.png" alt="PatchScout logo" width="84" />
</p>

<h1 align="center">PatchScout</h1>

<p align="center">
  <strong>Pre-merge PR &amp; dependency risk triage agent built on OpenMinion <code>0.1.24</code></strong><br/>
  Cortensor Hackathon #5 · MIT License · Real model-backed execution + Flight-Recorder UI
</p>

<p align="center">
  <a href="https://cecon123.github.io/patchscout/">Live Flight-Recorder Dashboard</a> ·
  <a href="https://cecon123.github.io/patchscout/patchscout-demo.mp4">HD Demo Video</a> ·
  <a href="BUILDING_BLOCKS_TESTED.md">Building Blocks Tested</a> ·
  <a href="WHAT_WE_LEARNED.md">What We Learned (SDK Feedback)</a>
</p>

---

## What PatchScout Does

Engineering teams routinely merge subtle security regressions (`verify=False`, `shell=True`, dynamic `eval()`, bare `except:`) and untested modules when PR reviews rush. **PatchScout** is a real, reproducible 5-stage triage workflow built on the **OpenMinion `0.1.24` Python SDK** that inspects a local git repository end-to-end without ever mutating source files:

```mermaid
flowchart LR
    R[Target Git PR] --> S1["1. Tool Discovery\n3x @tool(READ_ONLY)\n+ forced_tools"]
    S1 --> S2["2. Structured Verdict\nAgent(output_type=TriageReport)\nPydantic v2"]
    S2 --> S3["3. Session Proof\nShared session_id + thread_id\nvs Isolated Control"]
    S3 --> S4["4. Handoff Gate\nHandoff + approval_callback\nDeny vs Allow-Once"]
    S4 --> S5["5. Executive Review\nsubagent(timeout=90s)\nBounded Summary"]
    S5 --> UI["Flight-Recorder UI\nrun-trace.json + report.md"]
```

### Live Dashboard Previews

| Flight Recorder (Verdict + Findings + Read-Only Tools) | Sessions & Handoff Approval Gate | OpenMinion 0.1.24 SDK Findings |
| --- | --- | --- |
| ![Flight Recorder](docs/screenshots/flight-recorder.png) | ![Sessions & Handoffs](docs/screenshots/guardrails.png) | ![SDK Findings](docs/screenshots/sdk-findings.png) |

---

## OpenMinion `0.1.24` Building Blocks Exercised

PatchScout tests **8 OpenMinion SDK primitives** in a single reproducible CLI run (full table and telemetry in [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)):

1. **`APIRuntime.from_config_path()`** — Single application-owned runtime shared across 5 `Agent` contexts with clean `runtime.close()` teardown.
2. **`@tool(min_scope="READ_ONLY", idempotent=True)`** — Three sandboxed read-only tools: `inspect_git_diff`, `scan_hazard_patterns`, and `check_test_pairing`.
3. **`Agent(forced_tools=[...])`** — Guarantees all three deterministic audit tools execute before model synthesis.
4. **`Agent(output_type=TriageReport)`** — Pydantic v2 structured output (`decision`, `risk_score`, `summary`, `findings[]`, `required_checks[]`).
5. **Durable `session_id` + `thread_id` vs Isolated Control** — Proves multi-turn state continuity and zero cross-session bleed.
6. **`Handoff` + `approval_callback`** — Demonstrates operator `deny` (blocked before target runs) and single-use `allow_once` approval to `remediation_writer`.
7. **`subagent(parent, timeout_seconds=90)`** — Bounded executive merge recommendation by `release_reviewer`.
8. **`provider_capability_matrix()` & `openminion doctor --check-turn`** — Runtime capability inspection (`openai`, `cortensor`, `ollama`) and live connectivity validation.

---

## Quick Start (Reproduce in 60 Seconds)

### 1. Install dependencies (Python 3.12+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Run deterministic unit tests (offline)

```bash
pytest -v
```

### 3. Configure a provider (no hardcoded secrets)

PatchScout ships sanitized config templates using `api_key_env` references in `examples/`:

- **OpenAI (`gpt-4.1-mini`):**
  ```bash
  export OPENAI_API_KEY="sk-..."
  openminion --config examples/agents.openai.json doctor --check-turn
  ```
- **Google Gemini (`gemini-flash-lite-latest`):**
  ```bash
  export GEMINI_API_KEY="..."
  openminion --config examples/agents.gemini.json doctor --check-turn
  ```
- **Cortensor Portal (`gpt-oss-20b`):**
  ```bash
  export CORTENSOR_API_KEY="..."
  openminion --config examples/agents.cortensor-portal.json doctor --check-turn
  ```

### 4. Generate the reproducible risky PR fixture and run PatchScout

```bash
python -m patchscout demo-fixture --dir /tmp/patchscout-demo-pr
python -m patchscout analyze \
  --repo /tmp/patchscout-demo-pr \
  --config examples/agents.openai.json \
  --out examples/live-run
```

This writes:
- `examples/live-run/run-trace.json` — full stage telemetry, `capability_matrix`, `@tool` audit log, `TriageReport`, session proof, handoff approval decisions, and executive summary.
- `examples/live-run/report.md` — human-readable Markdown PR review report.

### 5. View the Flight-Recorder Dashboard locally

```bash
cp examples/live-run/run-trace.json web/public/run-trace.json
cd web && npm install && npm run dev
```

---

## Repository Structure

```text
patchscout/
├── patchscout/
│   ├── cli.py              # CLI: demo-fixture & analyze commands
│   ├── fixture.py          # Reproducible 2-commit risky PR repo generator
│   ├── schemas.py          # Pydantic v2 TriageReport, RiskFinding, StageTrace
│   ├── tools.py            # 3 READ_ONLY @tool functions + audit trace log
│   └── workflow.py         # 5-stage OpenMinion 0.1.24 orchestration
├── examples/
│   ├── agents.openai.json
│   ├── agents.gemini.json
│   ├── agents.cortensor-portal.json
│   └── live-run/           # Real model-backed run-trace.json + report.md
├── tests/
│   └── test_patchscout.py  # 3 unit tests covering tools, Pydantic, approval gate
├── web/                    # Anti-AI-Slop Flight-Recorder trace inspector UI
├── BUILDING_BLOCKS_TESTED.md
├── WHAT_WE_LEARNED.md      # 6 reproducible OpenMinion 0.1.24 SDK findings
├── STATUS.md
└── LICENSE                 # MIT
```

---

## License

MIT — see [`LICENSE`](LICENSE).
