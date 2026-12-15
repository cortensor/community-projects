# Cortensor Proof Auditor (`cortensor-proof-auditor`)

> Built for **Cortensor Hackathon #5 (OpenMinion 0.1)** — an OpenMinion `0.1.27` agentic security, permission-boundary, and submission-readiness auditor for Cortensor agent workflows.

## What It Solves

Builders shipping OpenMinion agents and Cortensor `community-projects` apps frequently hit three preventable failure modes before release:

1. **Credential & secret leakage** (`PA-SEC-001..003`): hardcoded API keys, Bearer tokens, or private keys committed into source or `.env` files.
2. **Unsafe execution & permission boundaries** (`PA-PERM-001..002`): `subprocess(..., shell=True)` or `eval()`/`exec()` calls bypassing explicit read-only vs. write approval gates.
3. **Insecure remote Cortensor endpoints & missing submission metadata** (`PA-CORT-001` + manifest check): plain `http://` calls to non-local Cortensor router URLs or missing `README.md` / `STATUS.md` / `RELEASE.md` / `LICENSE.md` / `PROJECTS.yml`.

`cortensor-proof-auditor` combines **deterministic static rules** (with automatic secret redaction) and a **live OpenMinion 0.1.27 `Agent` + `APIRuntime` workflow** featuring:

- Custom `@tool` bindings (`scan_workspace_rules`, `inspect_project_manifest`, and `write_audit_report` marked `dangerous=True`)
- Forced read-only tool invocation (`forced_tools`) with `action_policy` + `approval_callback` gating writes
- Isolated `APIRuntime.from_config(...)` state directory + durable `SessionStore` session IDs
- Built-in runtime building-block diagnostics (`probe` subcommand)
- Local-first, zero-cost execution via OpenMinion's native `ollama` provider (`requires_credential: false`), or drop-in `cortensor` / `openai` / `openrouter` / `groq` providers

## Quick Start

### 1. Environment Setup (Python 3.11+)

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install "openminion>=0.1.27,<0.2.0" pytest
```

### 2. Offline Deterministic Audit (No Model Required)

```bash
PYTHONPATH=src python -m proof_auditor.cli scan .
PYTHONPATH=src python -m proof_auditor.cli scan . --json
```

### 3. OpenMinion 0.1.27 Runtime Building-Block Probe

```bash
PYTHONPATH=src python -m proof_auditor.cli probe --provider ollama --model qwen2.5:1.5b
```

### 4. Live Model-Backed Agent Run (Local Ollama, 0 USD Cost)

```bash
ollama pull qwen2.5:1.5b
PYTHONPATH=src python -m proof_auditor.cli run . \
  --provider ollama \
  --model qwen2.5:1.5b \
  --session-id hackathon5-demo-01 \
  --output audit-report.md
```

To use a Cortensor Router endpoint instead:

```bash
PYTHONPATH=src python -m proof_auditor.cli run . \
  --provider cortensor \
  --model gpt-oss-20b \
  --base-url http://127.0.0.1:8080/api/v2/completions
```

## Running Tests

```bash
pytest -v
```

## Project Structure

```text
apps/cortensor-proof-auditor/
├── LICENSE.md
├── PROJECTS.yml
├── README.md
├── RELEASE.md
├── STATUS.md
├── pyproject.toml
├── docs/
│   ├── BUILDING_BLOCKS_TESTED.md
│   └── WHAT_WE_LEARNED.md
├── src/proof_auditor/
│   ├── __init__.py
│   ├── schemas.py      # Pydantic AuditScorecard, Finding, Severity
│   ├── rules.py        # Deterministic scanner + automatic secret redaction
│   ├── tools.py        # OpenMinion 0.1.27 @tool definitions (read-only + dangerous=True)
│   ├── agent.py        # APIRuntime.from_config, Agent, approval_callback, diagnostics
│   └── cli.py          # `scan`, `probe`, and `run` subcommands
└── tests/
    ├── test_rules.py
    └── test_agent_and_cli.py
```

## Demo Video (85 s)

- Included directly in this repository: [`demo/proof-auditor-demo.mp4`](demo/proof-auditor-demo.mp4) (1280×720 HD, 85 s)
- Public GitHub link: https://github.com/OnTechnologyCo/community-projects/blob/dev-OnTechnologyCo/apps/cortensor-proof-auditor/demo/proof-auditor-demo.mp4

## Documentation & Building-Block Feedback

- [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md) — Exact OpenMinion `0.1.27` building blocks exercised, pass/friction table, and measured live-run output.
- [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md) — Concrete DX findings, edge cases observed on Windows/Python 3.12, and actionable improvement suggestions for OpenMinion 0.1.x.
- Upstream SDK bug report filed during this hackathon: [`openminion/openminion#1193`](https://github.com/openminion/openminion/issues/1193) (`llm(ollama): provider-prefixed model 'ollama/<tag>' is sent verbatim and retried 8x on deterministic HTTP 404`).

## License

MIT License — see [LICENSE.md](LICENSE.md).
