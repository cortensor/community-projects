# SentinelGate — Governed Multi-Agent Release & Security Gatekeeper

**Built for Cortensor Hackathon #5 using the OpenMinion 0.1 Python SDK (`openminion 0.1.27`).**

SentinelGate is a local-first, provider-neutral **multi-agent DevSecOps release gatekeeper** that audits PR diffs, Python/SQL code, Dockerfiles, and Kubernetes manifests before deployment. It pairs **deterministic security & migration analyzers** (`@tool(min_scope="READ_ONLY")`) with **OpenMinion 0.1 multi-agent delegation** (`subagent()`, `Handoff`), **Pydantic structured verdicts** (`output_type=ReleaseVerdict`), **live human-in-the-loop approval gates** (`approval_callback` for `WRITE_SAFE` remediation staging), **durable SQLite sessions**, and a **real-time SSE Trace & Diagnostics Dashboard**.

---

## Demo Video & Gallery

- **Narrated 720p Demo Video (1m 29s):** [`media/sentinelgate_demo.mp4`](media/sentinelgate_demo.mp4)

| Multi-Agent Supply-Chain Block (Risk 100/100) | Live `WRITE_SAFE` Human Approval Modal |
| --- | --- |
| ![Supply-Chain Block](media/screenshots/01_supply_chain_block.png) | ![Human Approval Modal](media/screenshots/02_human_approval_modal.png) |

| Approved `WRITE_SAFE` Remediation Patch | Under-the-Hood Diagnostics & Benchmark |
| --- | --- |
| ![Approved Patch](media/screenshots/03_approved_remediation_patch.png) | ![Under the Hood](media/screenshots/05_under_the_hood_diagnostics.png) |

---

## Architecture

```mermaid
flowchart LR
    U["Release Payload / 1-Click Scenario"] --> C["Coordinator Agent\n(@tool READ_ONLY Scanners)"]
    C --> S["subagent(security_researcher)\nBounded Threat-Model Brief"]
    S --> V["Verdict Agent\n(output_type=ReleaseVerdict)"]
    V -->|"APPROVE"| OK["Release Cleared"]
    V -->|"BLOCK / REQUIRE_HUMAN_APPROVAL"| H["Handoff(remediation_engineer)\nWRITE_SAFE Patch Staging"]
    H --> G{"Live Operator Gate\n(approval_callback)"}
    G -->|"allow_once"| P["Stage Remediation Patch Artifact"]
    G -->|"deny"| D["Block Write & Persist Audit"]
```

---

## OpenMinion 0.1 Building Blocks Exercised

| Building Block | Implementation in SentinelGate |
| --- | --- |
| **Shared `APIRuntime`** | Application-owned warm `APIRuntime` shared across turns in `sentinelgate/engine.py` |
| **Provider-Neutral Models** | Works unchanged across `cortensor-portal`, `cortensor-router`, `openrouter` (`google/gemma-3-27b-it:free`), `ollama`, and offline `echo` |
| **Scoped `@tool` Functions** | 4 `READ_ONLY` deterministic scanners + 1 `WRITE_SAFE` remediation patch stager (`sentinelgate/tools.py`) |
| **Permissions & Approval Gate** | Live `approval_callback` enforcing single-use `allow_once` vs fail-closed `deny` in both CLI and interactive Web Modal |
| **Bounded `subagent()`** | `security_researcher` subagent synthesizes blast-radius threat briefs with explicit timeout |
| **Peer `Handoff`** | `release_commander` hands off to `remediation_engineer` for `WRITE_SAFE` artifact generation |
| **Structured Pydantic Output** | `output_type=ReleaseVerdict` with `AgentOutputValidationError` guard (`sentinelgate/models.py`) |
| **Durable Sessions & Memory** | Persisted SQLite `session_id` with live follow-up Q&A (`POST /api/sessions/{session_id}/followup`) |
| **OpenMinion Skill** | Spec-compliant skill definition in `skills/sentinelgate-release-audit/SKILL.md` |
| **Diagnostics & Benchmarks** | `eval_benchmark.py` + `openminion doctor --json` + `OPENMINION_FEEDBACK.md` |

---

## Quickstart (Windows PowerShell / Linux / macOS)

### 1. Install Dependencies
```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Any Real Model Provider (Optional `.env`)
Copy `.env.example` to `.env` and add **any one** provider key (never committed to git):
```env
# Option A: Cortensor Portal (recommended hosted path)
# CORTENSOR_API_KEY=your_key

# Option B: OpenRouter Free Tier (no credit card required)
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free

# Option C: Local Ollama (auto-detected if running on 127.0.0.1:11434)
```

### 3. One-Command Automated Setup, Test, Benchmark & Launch
On Windows PowerShell:
```powershell
.\start_sentinelgate.ps1
```
Or run steps individually on any OS:
```bash
# Auto-configure best available OpenMinion provider & run openminion doctor
python auto_setup.py

# Run CLI audit on a built-in scenario
python cli.py audit --scenario prod_migration_gate --approval allow_once

# Run reproducible evaluation benchmark
python eval_benchmark.py

# Launch Live Web Dashboard & SSE Trace Inspector on http://127.0.0.1:8080
python cli.py serve --port 8080
```

---

## Verification & Benchmark Proof

Run the automated test suite and diagnostics benchmark:
```bash
pytest tests -v
python eval_benchmark.py
```

Latest verified run artifacts (`openminion 0.1.27` on live OpenRouter `nvidia/nemotron-3.5-lightning:free` + offline `echo` smoke):

| Metric | Verified Result (`benchmark_results.json`) |
| --- | --- |
| **Gate Decision Accuracy** | **100.0%** (3/3 scenarios: `BLOCK`, `REQUIRE_HUMAN_APPROVAL`, `APPROVE`) |
| **Finding Recall (Supply-Chain Leak)** | **6/6 findings** (Stripe live key, SQLi, `shell=True`, privileged K8s pod, `:latest` image) |
| **`WRITE_SAFE` Approval Deny Enforced** | **PASS (`true`)** — zero disk writes when operator returns `deny` |
| **Durable SQLite Session Continuity** | **PASS (`true`)** — persisted `session_id` verified across turns |
| **Strict Pydantic First-Pass Rate** | **33.3%** live (`supply_chain_leak` passed strict Pydantic; deterministic schema guard protected remaining turns) |
| **Pytest Suite (`tests/test_sentinelgate.py`)** | **4/4 PASSED** |

- `benchmark_results.json` — Full machine-readable diagnostics report.
- `OPENMINION_FEEDBACK.md` — Real engineering observations & DX recommendations from testing `openminion 0.1.27` on Windows + Python 3.15.

---

## License

Apache-2.0 (matching OpenMinion). No credentials or `.env` files are included in this repository.
