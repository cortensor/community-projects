# DriftGuard

> **Documentation-to-Code Drift Auditing & Policy-Gated Fix-Proposal Agent built on OpenMinion `0.1.26` for Cortensor Hackathon #5.**

![DriftGuard Interactive CLI](docs/assets/tui-preview.svg)

> **Demo Video:** https://youtu.be/OhJgzpYVHCA · **DoraHacks Build:** https://dorahacks.io/build/54312

**DriftGuard** verifies whether CLI commands, flags, Python public imports, and repository file paths documented in Markdown still match the live executable codebase — without letting an LLM guess from raw prose.

---

## Why DriftGuard?

Developer SDKs change faster than their Markdown guides (for example missing flags, renamed subcommands, removed exports, or dead file paths).
- **Pure LLM reviewers hallucinate** CLI flags because they never execute `--help` or inspect AST exports.
- **Pure regex link checkers** only check URLs and cannot triage context or draft safe `.diff` fixes.

**DriftGuard combines deterministic ground-truth `@tool` verifiers with OpenMinion `0.1.26`'s multi-role runtime** (`Agent`, `subagent`, `Handoff`, `approval_callback`, `session_id` / `resume=True`, `MemoryBundle`, and `run_stream` telemetry), enforcing strict read-only verification and gating patch proposals behind explicit human approval.

---

## OpenMinion `0.1.26` SDK Architecture & Workflow

```mermaid
flowchart TD
    Op["Operator CLI (driftguard)"] --> Coord["DriftCoordinator (Agent + forced_tools)"]
    Coord --> Scan["scan_markdown_claims (@tool READ_ONLY)"]
    Coord --> Ver["EvidenceVerifier (subagent)"]
    Ver --> CLI["verify_cli_command (subcommand --help)"]
    Ver --> AST["verify_python_symbol (Python AST)"]
    Ver --> Path["verify_repo_path (Root Sandbox)"]
    Coord --> Gate["approval_callback (pause / allow_once / deny)"]
    Gate --> Draft["PatchDrafter (Handoff -> write_patch_bundle)"]
    Coord --> Mem["BaselineMemoryStore (MemoryBundle)"]
    Coord --> Diag["TraceRecorder (run_stream + stats) & Redactor"]
```

### How It Works
1. **Deterministic Claim Extraction (`domain/markdown_claim_parser.py`):** Scans fenced shell/Python blocks and inline paths into structured `Claim` records with exact `(source_file, line_number)` provenance while filtering structural placeholders (`<arg>`, `[OPTIONS]`, `{id}`).
2. **Read-Only Ground Truth (`tools/`):** Runs allowlisted `python -m <module> ... --help` (`shell=False`, `3 -> 2 -> 1` subcommand resolution, `15s` timeout), AST symbol inspection (`__all__`, `_LAZY_EXPORTS`, definitions), and sandboxed path resolution.
3. **OpenMinion Multi-Role Runtime (`agents/`):**
   - `DriftCoordinator` (`Agent`, `forced_tools=["scan_markdown_claims"]`) orchestrates inspection and live triage.
   - `EvidenceVerifier` (`subagent(..., timeout_seconds=120)`) isolates verification tools.
   - `PatchDrafter` (`Handoff(target=...)`) exports git-ready `.diff` files strictly under `.driftguard/patches/` behind `approval_callback` — **target repository source files are never mutated**.
4. **Portable Memory & Redacted Diagnostics (`memory/`, `diagnostics/`):** Persists baseline verdicts and waivers via `openminion.modules.memory.portability` (`MemoryBundle`) and scrubs credentials (`sk-*`, `AIza*`, `ghp_*`, `Bearer ...`) from all JSON/Markdown exports.

---

## Verified Live Run & Dogfooding Results

| Run | Mode / Model | Claims Scanned | Drifts Flagged | Telemetry & Outcome |
| :--- | :--- | :---: | :---: | :--- |
| **`driftguard demo` (`live-demo-final`)** | Live (`free/claude-sonnet-4.6`) | `7` | `3` | Exit `0`, `25` stream events, `llm_calls=5`, `tool_calls=1`, `34.7s` agent / `42.8s` total |
| **`driftguard demo --resume`** | Live (`free/claude-sonnet-4.6`) | `7` | `3` | Exit `0`, `27` stream events, `llm_calls=7`, `tool_calls=1`, `43.7s` agent |
| **`driftguard audit openminion` (`openminion-dogfood-v4`)** | Live (`free/claude-sonnet-4.6`) | `138` | `2` | Exit `0`, `28` stream events, `llm_calls=6`, `tool_calls=1`, `136` claims clean + real stale tracker path detected (`docs/guides/commerce-order-care.md:95`) |
| **`pytest tests -v`** | Deterministic Offline | — | — | **23/23 tests PASS** covering domain, tools, `#1116` repro, memory, policy, CLI & Textual TUI |

---

## Quickstart

### 1. Setup (Python 3.11+)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 2. Configure Provider (Optional for Offline Mode)
Copy `.env.example` to `.env` and fill any supported provider key (`OPENAI_API_KEY` + optional `OPENAI_BASE_URL`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, or `CORTENSOR_PORTAL_URL` / `CORTENSOR_API_KEY`):
```powershell
Copy-Item .env.example .env
```

### 3. Run Deterministic Offline Demo & Tests
```powershell
# Run full unit & SDK integration suite
.\.venv\Scripts\pytest.exe tests -v

# List all 10 OpenMinion 0.1.26 building blocks exercised
.\.venv\Scripts\driftguard.exe blocks

# Launch interactive Antigravity-style TUI dashboard (arrow keys, Enter popups, /quick, /live, /blocks)
.\.venv\Scripts\driftguard.exe

# Run reproducible drifted fixture audit without external LLM calls
.\.venv\Scripts\driftguard.exe demo --offline --approval allow_once --output-dir .driftguard\demo_out
```

### 4. Run With a Live Model (and Resume / Audit Any Local Repo)
```powershell
# Live model-backed demo (reads .env provider/model or --provider/--model flags)
.\.venv\Scripts\driftguard.exe demo --provider openai --model free/claude-sonnet-4.6 --session-id live-demo --approval deny --output-dir .driftguard\live_demo

# Audit any local Python repository safely (read-only)
.\.venv\Scripts\driftguard.exe audit C:\path\to\openminion --docs docs --cli-binaries openminion --module openminion --approval deny
```

---

## Hackathon #5 Deliverables & Architecture Docs

- **Building Blocks Tested:** [`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md)
- **What We Learned (SDK Feedback):** [`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md)
- **Product Requirements Document:** [`PRD.md`](PRD.md)
- **Architecture Decision Records:** [`adr-001`](docs/architecture/adr-001-openminion-sdk-runtime.md) · [`adr-002`](docs/architecture/adr-002-hybrid-deterministic-claim-verification.md) · [`adr-003`](docs/architecture/adr-003-policy-gated-artifacts-and-sandbox.md)
- **OpenMinion Skill Pack:** [`skills/drift-auditor/SKILL.md`](skills/drift-auditor/SKILL.md)

## License
Apache-2.0
