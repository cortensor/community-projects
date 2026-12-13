# PreMortemMinion

**An Adversarial Chaos-Engineering Swarm on the OpenMinion 0.1 Python SDK**

Point `PreMortemMinion` at any local Python HTTP service and it launches a 3-minion OpenMinion swarm that **discovers production failure modes, crashes the live service under real chaos payloads and concurrency races, patches the source behind fail-closed approval gates, re-verifies 0 remaining vulnerabilities via a bounded OpenMinion `subagent`, and emits an OpenMinion 0.1 SDK Stress-Test Dossier.**

Built for **Cortensor Hackathon #5** (OpenMinion 0.1 Python SDK + `cortensor/community-projects`).

**Demo Video (Loom):** https://www.loom.com/share/2b6281f9f5644442a57526220c51d2a6

---

## Architecture

```mermaid
flowchart LR
    U["Operator / CLI"] -->|"premortem demo"| O["PreMortemOrchestrator (APIRuntime)"]
    O -->|"Phase 1: READ_ONLY"| S["SaboteurMinion (Agent)"]
    S -->|"ChaosAttackPlan"| B["BreakerMinion (Agent)"]
    G["ApprovalGate (Fail-Closed)"] -.->|"approval_callback"| B
    B -->|"Phase 2: HTTP + Race Attacks"| T["Isolated Target (127.0.0.1)"]
    B -->|"CrashEvidence"| M["MemoryBundle"]
    M -->|"Phase 3: Load Evidence"| P["SurgeonMinion (Agent)"]
    G -.->|"approval_callback"| P
    P -->|"ast.parse + Surgical Patch"| T
    P -->|"Phase 4: subagent(parent=surgeon)"| R["ReVerifyBreakerSubagent"]
    G -.->|"approval_callback"| R
    R -->|"Re-run Chaos Suite"| T
    R -->|"VerificationSummary (0/4)"| D["PREMORTEM_REPORT.md + SDK_STRESS_DOSSIER.json"]
```

---

## Built-In Demo Target (`PulsePay`) & What Gets Caught

Running `premortem demo` copies the built-in **PulsePay Webhook & Order Service** (`src/premortem_minion/demo_target/billing_api.py`) into an isolated temporary workspace (leaving source untouched) and proves + fixes 4 realistic production bugs:

| Scenario | Endpoint | Before Patch | After Patch |
| :--- | :--- | :--- | :--- |
| Empty Cart Division-by-Zero | `POST /orders/quote` | `500` (`ZeroDivisionError`) | `400` (`items_required` / `total_quantity_must_be_positive`) |
| Null Webhook Data Crash | `POST /webhooks/payment` | `500` (`TypeError`) | `400` (`invalid_webhook_data`) |
| Negative Refund Manipulation | `POST /refunds` | `200` (inflates balance!) | `400` (`refund_amount_must_be_positive`) |
| Concurrent Replay Double-Charge | `POST /charges` (3x barrier burst) | `200, 200, 200` (3 charges!) | `409, 409, 200` (1 charge via `threading.Lock`) |

---

## Quickstart

### 1. Setup

```bash
git clone https://github.com/ayodejierioluwa/premortem-minion.git
cd premortem-minion
python3 -m venv .venv
source .venv/bin/activate
pip install openminion pytest
pip install --no-deps --no-build-isolation -e .
```

### 2. Run the Zero-Key Deterministic Demo

```bash
python -m premortem_minion demo --auto-approve-sandbox --output-dir ./demo_output
```

Outputs generated:
- `demo_output/PREMORTEM_REPORT.md` — Before/After scorecard (`4 vulnerabilities exploited -> 0 remaining after patch`), reproducible crash proofs, and applied fixes.
- `demo_output/SDK_STRESS_DOSSIER.json` — Structured OpenMinion 0.1 telemetry (every `@tool` invocation, `ApprovalGate` decision, `MemoryBundle` op, `subagent()` handoff, and SDK friction finding).

### 3. Run Against Your Own Service or With a Live Cortensor / LLM Provider

```bash
# Cortensor / OpenRouter / OpenAI / Anthropic / Ollama
export CORTENSOR_API_KEY="your-key"
python -m premortem_minion run --target ./path/to/service --provider cortensor --interactive
```

### 4. Inspect OpenMinion 0.1 Building-Block Findings

```bash
python -m premortem_minion audit
```

See [SDK_FINDINGS.md](SDK_FINDINGS.md) for the complete technical audit of `openminion==0.1.26` with file/line references and improvement proposals.

---

## Cortensor Hackathon #5 Rubric Alignment

- **Working Functionality & Useful Outcome (25%):** 4-phase chaos -> crash -> patch -> re-verify pipeline producing verifiable HTTP proofs before and after remediation.
- **Meaningful OpenMinion 0.1 SDK Usage (20%):** Uses `APIRuntime`, `ConfigManager`, `Agent` with `output_type`, `@tool` (`READ_ONLY` vs `dangerous=True, idempotent=False`), `PolicyCtl` / `approval_callback`, `MemoryBundle`, and `subagent(parent=...)`.
- **Reproducibility & Demo Quality (20%):** Single-command offline deterministic replay (`--provider deterministic`) + Rich terminal scorecard + automated `pytest` suite.
- **Building-Block Findings & Improvement Feedback (25%):** 7 concrete, code-verified findings in [SDK_FINDINGS.md](SDK_FINDINGS.md) plus machine-readable telemetry in `SDK_STRESS_DOSSIER.json`.
- **Relevance to Cortensor Builder Workflows (10%):** Built-in `--provider cortensor` support and structured `cortensor/community-projects` layout.

---

## Security Architecture

- **Sandbox Path Guard (`security.py`):** `resolve_sandbox_path()` resolves symlinks and rejects `..`, absolute escapes, prefix bypasses, and disallowed file extensions.
- **SSRF Guard (`security.py`):** `validate_loopback_url()` permits only `http://127.0.0.1:<port>` or `http://localhost:<port>`.
- **Fail-Closed `ApprovalGate`:** Wraps OpenMinion's `approval_callback`; denies on falsy return, raised exception, or missing interactive/sandbox flag.
- **Pre-Write Syntax Guard:** `apply_target_patch` runs `ast.parse()` before writing any `.py` file.
- **Secret Redaction:** `redact_secrets()` scrubs API keys, Bearer tokens, and configured LLM env var values from reports and telemetry dossiers.

---

## Running Tests

```bash
pytest -v tests
```

## License

MIT — see [LICENSE](LICENSE).

