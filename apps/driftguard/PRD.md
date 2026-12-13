# Product Requirements Document (PRD): DriftGuard

**Version:** 1.1.0  
**Status:** Audited & Approved (In Implementation)  
**Project Directory:** `D:\driftguard`  
**Target Event:** Cortensor Hackathon #5 (`https://dorahacks.io/hackathon/2418/detail`)  
**Target SDK:** OpenMinion Python SDK `0.1.26` (`openminion>=0.1.26`)  
**Runtime Target:** Python 3.11+ (verified local environment: Python `3.12.10`)  
**License:** Apache-2.0  

---

## 1. Document Control & Executive Summary

### 1.1 Document Control

| Field | Specification |
| :--- | :--- |
| **Product Name** | **DriftGuard** |
| **Category** | Documentation-to-Code Drift Auditing & Safe Fix-Proposal Agent |
| **Authoring Method** | Deep Reasoning + Software Architecture + Brainstorming + Writing Plans |
| **Submission Deadline** | December 19, 2026 at 14:59 UTC+7 (December 18, 2026 PT) |
| **Prize Pool & Structure** | `$1,150 USD` total in `$COR` (`50%` liquid upfront + `50%` 1-month lock): 1st `$500`, 2nd `$300`, 3rd `$200`, 4th `$100`, 5th `$50`, plus Bug Report & Fix PR Bonus |
| **Decision Records** | [`adr-001`](docs/architecture/adr-001-openminion-sdk-runtime.md), [`adr-002`](docs/architecture/adr-002-hybrid-deterministic-claim-verification.md), [`adr-003`](docs/architecture/adr-003-policy-gated-artifacts-and-sandbox.md) |

### 1.2 Executive Summary

**DriftGuard** is a local-first Python AI agent built on the **OpenMinion 0.1 (`0.1.26`) Python SDK** that detects **Documentation-to-Code Drift** across fast-moving developer repositories — verifying whether CLI commands, flags, Python public imports, and example scripts documented in Markdown files still match the live executable codebase.

Instead of letting an LLM guess from raw prose, DriftGuard pairs **deterministic claim extraction and ground-truth verification tools** (live `--help` introspection, Python AST symbol inspection, and filesystem path resolution) with **OpenMinion's multi-role agent runtime** (`Agent`, `subagent`, `Handoff`, `tool`, `output_type`, `MemoryBundle` portability helpers, durable sessions via `session_id` / `resume=True` + interactive `thread_id` confirmation, `approval_callback` gates, and `run_stream(..., on_delta=...)` / `AgentRunResult.stats`).

When **DriftGuard** audits `openminion/openminion` itself as its live dogfooding benchmark, it:
1. Solves a real, high-priority maintainer pain point directly visible in OpenMinion's live issue tracker (`#1109`, `#1111`, `#1113`).
2. Exercises 10 core OpenMinion `0.1.26` building blocks in one cohesive, reproducible workflow.
3. Automatically produces verified `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, and inspectable JSON trace artifacts — while surfacing real SDK bugs (such as `#1116`) for potential upstream Fix PR bonus credit.

---

## 2. Problem Statement & First-Principles Analysis

### 2.1 Verified Facts vs. Root Causes

Using first-principles decomposition, developer tooling fails most quietly at the boundary between **human-facing Markdown documentation** and **evolving source code**:

| Classification | Evidence / Observation |
| :--- | :--- |
| **Verified Market Fact** | Public alpha repositories evolve faster than their documentation. In `openminion/openminion` (`0.1.26`), recent open issues directly stem from docs-to-code drift: `#1109` (`openminion debug module <name>` vs. required `--name`), `#1111` (`opsctl` flag placement `-a`), and `#1113` (`openminion artifactctl view` vs. standalone `artifactctl`). |
| **Verified Hackathon Constraint** | Cortensor Hackathon #5 weights **Working functionality & useful outcome (25%)**, **Building-block findings & feedback (25%)**, **Meaningful OpenMinion SDK usage (20%)**, **Reproducibility & demo quality (20%)**, and **Relevance to Cortensor builder workflows (10%)**. A polished frontend is explicitly not required; a reliable CLI + verifiable real-model demo is optimal. |
| **Core Root Cause** | Pure LLM doc-reviewers hallucinate flag validity because they lack ground-truth execution against the live AST and CLI parser. Meanwhile, pure regex linters fail to distinguish real commands from illustrative prose or draft contextual diff fixes. |

### 2.2 Why Existing Solutions Fall Short

1. **Generic Link Checkers (`markdown-link-check`)**: Verify URLs only; cannot tell if `openminion debug module foo` fails with missing `--name`.
2. **Ad-hoc Chat Prompts**: Copy-pasting docs into an LLM cannot invoke `--help`, inspect installed Python modules, persist run history across releases, or enforce a human approval boundary before touching files.

**Synthesis:** The highest-leverage architecture combines **deterministic truth-checking tools** with an **OpenMinion-orchestrated agent workflow** that triages genuine drift vs. doc placeholders and drafts minimal patch diffs behind a strict policy confirmation gate.

---

## 3. Goals, Non-Goals & Anti-Goals

### 3.1 Goals
- **G-01:** Deterministically extract testable claims (CLI invocations & flags, Python import symbols, repository file/script paths) from Markdown documentation directories.
- **G-02:** Verify every claim against ground truth using `@tool(min_scope="READ_ONLY", idempotent=True)` tools (live CLI `--help`, Python AST inspection, safe path resolution).
- **G-03:** Exercise OpenMinion `0.1.26` core SDK surfaces naturally: `Agent`, `subagent`, `Handoff`, `tool`, `forced_tools`, `output_type`, `session_id`/`resume=True`, interactive `thread_id` confirmation, `MemoryBundle` portability (`export_bundle`/`import_bundle`), `agents.json` (`config_path`/`agent_id`/`model`), and `run_stream`/`stats`.
- **G-04:** Gate all write/export side effects (patch proposal drafts and GitHub issue reports) behind OpenMinion's `approval_callback` / `policy_confirmation_prompt` mechanism (`pause`, `allow_once`, `deny`).
- **G-05:** Auto-export judge-ready Markdown & JSON evidence (`BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, run trace) from real model-backed execution telemetry.
- **G-06:** Maintain clean modular boundaries (`<200 LOC` per file, `<80 LOC` per function, zero generic `utils`/`helpers` modules).

### 3.2 Non-Goals
- **NG-01:** Building a web dashboard, browser extension, or hosted SaaS backend.
- **NG-02:** Executing arbitrary user-supplied shell scripts or mutating target repositories in-place without human review.
- **NG-03:** Supporting non-Python/non-Markdown ecosystems (e.g., Rust Cargo docs, Go docstrings) in v1.0.

### 3.3 Anti-Goals (Unacceptable Failure Modes)
- **AG-01 (Ungrounded Hallucinations):** Never mark a claim as `DRIFT` unless a deterministic verification tool observed a concrete mismatch (`actual` vs. `expected`).
- **AG-02 (Silent Side Effects):** Never write patch files or mutate memory stores when `approval_callback` returns `False` or pauses in `pause` mode.
- **AG-03 (Secret Leakage):** Never write API keys, tokens, or local environment credentials into diagnostic JSON traces, `MemoryBundle` exports, or Markdown reports.

---

## 4. Approaches Evaluated & Architectural Decision Summary

| Dimension | Option A: Monolithic LLM Prompt Scanner | Option B: Hybrid Deterministic Parser + Multi-Role OpenMinion Pipeline **(Selected)** | Option C: Full Web UI + Daemon Server |
| :--- | :--- | :--- | :--- |
| **Accuracy & Hallucination Risk** | High hallucination rate on CLI flags and module paths | **Very high accuracy** — tools establish ground truth; LLM triages context and writes diffs | High accuracy if using same backend, but adds unnecessary UI complexity |
| **OpenMinion SDK Coverage** | Shallow (single `Agent.run` call) | **Comprehensive** (`Agent`, `subagent`, `Handoff`, `@tool`, `output_type`, `MemoryBundle`, approvals, telemetry) | Uses `APIRuntime` / `daemon`, heavy setup for reviewers |
| **Reproducibility** | Non-deterministic findings across runs | **Deterministic tool layer** + bounded typed Pydantic output | Harder to reproduce locally across OS environments |
| **Time-to-Ship (Pre-Dec 18)** | Fast, but weak rubric score | **Optimal** — clean CLI + rich SDK depth within 7 days | High risk of unfinished UI bugs hurting demo quality |

**Selected Decision:** **Option B** — documented in detail in [`docs/architecture/adr-001-openminion-sdk-runtime.md`](docs/architecture/adr-001-openminion-sdk-runtime.md) and [`docs/architecture/adr-002-hybrid-deterministic-claim-verification.md`](docs/architecture/adr-002-hybrid-deterministic-claim-verification.md).

---

## 5. Cortensor Hackathon #5 Rubric Alignment Matrix

| Judging Criterion | Weight | How DriftGuard Maximizes Score |
| :--- | :---: | :--- |
| **Working functionality & useful outcome** | **25%** | Produces verified, line-numbered drift reports and unified `.diff` patch proposals on real OSS repos (`openminion/openminion` + minimal reproducible fixture). |
| **Building-block findings & improvement feedback** | **25%** | Telemetry observer + structured test suite stress-tests 10 OpenMinion `0.1.26` building blocks and exports concrete `BUILDING_BLOCKS_TESTED.md` & `WHAT_WE_LEARNED.md` artifacts. |
| **Meaningful OpenMinion SDK usage** | **20%** | Uses native `Agent`, `subagent`, `Handoff`, `@tool`, `forced_tools`, `output_type`, `MemoryBundle`, `config_path`/`agent_id` switching, `ProviderError`/`TurnTimeoutError`/`AgentOutputValidationError`, and `approval_callback` — zero custom prompt loops. |
| **Reproducibility & demo quality** | **20%** | One-command setup, offline deterministic unit tests (`pytest`) + single-command live model audit, recorded in a tight 2–4 minute walkthrough video. |
| **Relevance to Cortensor builder workflows** | **10%** | Helps Cortensor & OpenMinion ecosystem builders keep docs, starter kits, CLI examples, and Portal guides synchronized across alpha releases; architecture maps cleanly to router/Portal QA agents. |
| **Bonus: Bug Reports & Fix PRs** | **Bonus** | Automated test harness reproduces edge cases like OpenMinion `#1116` (Pydantic v2 Optional/Union `@tool` coercion) plus newly surfaced doc/CLI findings, ready for maintainer-acknowledged Fix PRs and optional Portal / Gemma4 provider runs. |

---

## 6. OpenMinion 0.1.26 Building-Blocks Coverage Matrix

| # | Building Block | OpenMinion `0.1.26` API Surface | Exercising DriftGuard Module | Active Friction / Edge Cases Targeted |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **Agent Execution & Forced Tools** | `Agent(..., instructions=..., tools=[...], forced_tools=[...])` | `driftguard/agents/coordinator.py` | Verify deterministic first tool invocation with `forced_tools` vs. autonomous model routing. |
| 2 | **Models & Provider Switching** | `Agent(config_path=..., agent_id=..., model=...)` + `agents.json` / `OpenMinionConfig`, `ProviderError` | `driftguard/agents/provider_factory.py` | Measure provider-switch behavior across `agents.json` profiles (incl. optional Cortensor Portal), error codes on invalid keys/rate limits, and timeout behavior. |
| 3 | **Structured Tools** | `@tool(min_scope="READ_ONLY", idempotent=True)` | `driftguard/tools/*.py` | Stress-test schema coercion edge cases (specifically reproducing `#1116` Optional/Union JSON-container behavior in isolation). |
| 4 | **Permissions & Human Approval** | `approval_callback`, `metadata["respond_kind"] == "policy_confirmation_prompt"` | `driftguard/agents/approval_policy.py` | Verify tool scope denial, `allow_once` one-shot consumption, interactive `[y/N]` thread continuation, and clean deny recovery without side effects. |
| 5 | **Durable Sessions & Resume** | `Agent(..., session_id=...)`, interactive `agent.run("yes", thread_id=result.thread_id)`, & cross-run `agent.run(..., resume=True)` | `driftguard/agents/session_runner.py` | Verify in-process policy pause resumes cleanly on `thread_id`, and cross-run `--resume` continues the prior session (`two.thread_id == one.thread_id`). |
| 6 | **Portable Memory** | `openminion.modules.memory.portability` (`MemoryBundle`, `export_bundle`, `import_bundle`, `load_bundle`, `save_bundle`) | `driftguard/memory/baseline_store.py` | Export/import portable `MemoryBundle` snapshots alongside JSON baseline cache to preserve verified waivers across runs and machines. |
| 7 | **Skills / Prompt Pack** | Structured OpenMinion skill instructions (`SKILL.md` / operator playbooks) | `skills/drift-auditor/SKILL.md` | Package DriftGuard's audit methodology as a reusable OpenMinion skill alongside the SDK CLI. |
| 8 | **Bounded Delegation** | `subagent(parent, name=..., timeout_seconds=...)` & `Handoff(target=...)` | `driftguard/agents/verifier_subagent.py`, `patch_handoff.py` | Compare `subagent` timeout/budget isolation vs. gated peer `Handoff` execution. |
| 9 | **Typed Structured Output** | `output_type=DriftAuditReport`, `AgentOutputValidationError` | `driftguard/domain/models.py` | Validate strict Pydantic v2 nesting under small vs. frontier models; verify retry/error diagnostics. |
| 10 | **Diagnostics & Telemetry** | `AgentRunResult` (`stats`, `metadata`, `raw`, `run_state`) & `agent.run_stream(..., on_delta=...)` | `driftguard/diagnostics/trace_recorder.py` | Audit latency, streaming delta events, token/tool call stats, and secret safety in telemetry payloads. |

---

## 7. System Architecture & Data Flow

### 7.1 Clean Architecture & Dependency Direction

`DriftGuard` follows Clean Architecture and Domain-Driven Design (DDD). Outer layers depend strictly inward; `domain/` has **zero dependencies** on `openminion`, subprocesses, or filesystem mutation.

```mermaid
flowchart TD
    CLI["cli/app.py (CLI Entrypoint)"] --> Agents["agents/ (OpenMinion Orchestration)"]
    CLI --> Diag["diagnostics/ (Telemetry & Report Exporter)"]
    Agents --> Tools["tools/ (READ_ONLY Ground-Truth @tool Adapters)"]
    Agents --> Memory["memory/ (MemoryBundle Baseline Adapter)"]
    Agents --> Diag
    Tools --> Domain["domain/ (Pydantic Models, Claim Parser, Verdict Rules)"]
    Memory --> Domain
    Diag --> Domain
    SDK["openminion 0.1.26 SDK"] -.-> Agents
    SDK -.-> Tools
    SDK -.-> Memory
```

### 7.2 Multi-Role Execution Sequence (Pause / Resume & Approval Flow)

```mermaid
sequenceDiagram
    participant Op as "Operator (CLI / Human)"
    participant Coord as "DriftCoordinator (Agent)"
    participant Ext as "ClaimExtractor (@tool READ_ONLY)"
    participant Ver as "EvidenceVerifier (subagent)"
    participant Gate as "Policy Gate (approval_callback)"
    participant Draft as "PatchDrafter (Handoff)"
    participant Out as "ArtifactWriter & Telemetry"

    Op->>Coord: "driftguard audit <repo> --docs docs/"
    Coord->>Ext: "scan_markdown_claims(repo_path, docs_rel_path)"
    Ext-->>Coord: "List of structured Claims (CLI, Import, Path)"
    Coord->>Ver: "subagent.run(batch of extracted claims)"
    Ver->>Ver: "Run verify_cli_command / verify_python_symbol / verify_repo_path"
    Ver-->>Coord: "Structured EvidenceRecord[] with PASS / DRIFT status"
    Coord->>Draft: "Handoff transfer_to_patch_drafter (confirmed DRIFT items)"
    alt "approval_mode == pause"
        Gate-->>Op: "Return policy_confirmation_prompt + thread_id (Agent open)"
        Op->>Coord: "Interactive [y/N]: resume with yes + thread_id"
    else "approval_mode == deny"
        Gate-->>Draft: "Denied — skip file writes, export report only"
    else "approval_mode == allow_once"
        Gate-->>Draft: "Approved once"
        Draft-->>Out: "Draft unified patch proposals in .driftguard/patches/"
    end
    Coord-->>Op: "Validated DriftAuditReport (output_type) + BUILDING_BLOCKS_TESTED.md"
```

### 7.3 Modular Project Layout (`D:\driftguard\`)

Every source file is domain-named, single-purpose, `<200 LOC`, with zero `utils.py` or `helpers.py`:

```text
D:\driftguard\
├── PRD.md
├── README.md
├── pyproject.toml
├── .env.example
├── docs\
│   ├── architecture\
│   │   ├── adr-001-openminion-sdk-runtime.md
│   │   ├── adr-002-hybrid-deterministic-claim-verification.md
│   │   └── adr-003-policy-gated-artifacts-and-sandbox.md
│   ├── BUILDING_BLOCKS_TESTED.md          # Generated + curated evaluation report
│   └── WHAT_WE_LEARNED.md                 # Actionable OpenMinion 0.1.26 feedback
├── skills\
│   └── drift-auditor\
│       └── SKILL.md                       # Reusable OpenMinion skill definition
├── src\
│   └── driftguard\
│       ├── __init__.py
│       ├── domain\                        # Pure logic, zero SDK/IO coupling
│       │   ├── models.py                  # Pydantic v2 Claim, EvidenceRecord, DriftAuditReport
│       │   ├── markdown_claim_parser.py   # Extracts CLI, import, & path claims from Markdown
│       │   ├── cli_help_parser.py         # Parses Click/Typer/argparse --help options
│       │   ├── python_symbol_inspector.py # AST inspection of module exports & signatures
│       │   └── patch_formatter.py         # Generates clean unified diff strings
│       ├── tools\                         # Safe OpenMinion @tool wrappers (READ_ONLY vs gated)
│       │   ├── path_sandbox.py            # Enforces canonical repo root boundary
│       │   ├── claim_scan_tool.py         # @tool scan_markdown_claims
│       │   ├── cli_verify_tool.py         # @tool verify_cli_command
│       │   ├── import_verify_tool.py      # @tool verify_python_symbol
│       │   ├── path_verify_tool.py        # @tool verify_repo_path
│       │   └── patch_export_tool.py       # Gated @tool write_patch_bundle
│       ├── memory\
│       │   └── baseline_store.py          # OpenMinion MemoryBundle portability + JSON cache
│       ├── agents\
│       │   ├── provider_factory.py        # agents.json builder + Portal/OpenAI/Gemini switcher
│       │   ├── approval_policy.py         # pause / allow_once / deny callback factory
│       │   ├── session_runner.py          # Session resume=True & in-process thread continuation
│       │   ├── verifier_subagent.py       # Bounded subagent() verification worker
│       │   ├── patch_handoff.py           # Peer Handoff() target for minimal patch drafting
│       │   └── coordinator.py             # Top-level Agent + forced_tools + structured output
│       ├── diagnostics\
│       │   ├── secret_redactor.py         # Strips bearer tokens/API keys before export
│       │   ├── trace_recorder.py          # Captures AgentRunResult.stats & run_stream deltas
│       │   └── hackathon_report_writer.py # Emits report.json, BUILDING_BLOCKS_TESTED.md
│       └── cli\
│           └── app.py                     # Typer/argparse CLI (audit, resume, demo, blocks)
├── fixtures\
│   └── sample_drifted_repo\               # Minimal deterministic OSS fixture with intentional drift
└── tests\
    ├── domain\                            # Pure unit tests (claim parser, AST, help parser)
    ├── tools\                             # Sandbox, path verification, #1116 coercion repro
    ├── agents\                            # Approval policy, session resume, mock/SDK integration
    └── diagnostics\                       # Secret redaction & report generation tests
```

---

## 8. Functional Requirements

- **FR-01 — Deterministic Markdown Claim Extraction:**
  - Parse fenced code blocks (`bash`, `sh`, `shell`, `console`, `python`, `py`) and inline backtick spans from target `.md` files.
  - Classify claims into three types: `CLI_COMMAND`, `PYTHON_IMPORT`, and `REPO_PATH`.
  - Strip prompt prefixes (`$ `, `> `) and skip clearly synthetic placeholder-only templates while recording exact `(file_path, line_number, raw_text)` provenance.
- **FR-02 — Ground-Truth Verification Tools (`READ_ONLY`):**
  - `verify_cli_command`: Executes allowlisted subcommand `--help` with strict timeout (`<= 5s`) and verifies command + required/optional flags against `cli_help_parser`.
  - `verify_python_symbol`: Parses target Python source AST (no arbitrary code import execution unless explicitly targeting installed venv entrypoint) to verify `__all__`, functions, classes, and keyword parameter names.
  - `verify_repo_path`: Confirms referenced relative file/directory paths exist inside the canonicalized repository root (`path_sandbox`).
- **FR-03 — Multi-Role OpenMinion Orchestration:**
  - `DriftCoordinator` (`Agent`) scans docs using `forced_tools=["scan_markdown_claims"]`, delegates claim verification batches to a bounded `subagent("evidence-verifier", timeout_seconds=120)`, and transfers confirmed `DRIFT` items to `PatchDrafter` via `Handoff(target=patch_drafter)`.
- **FR-04 — Permission Scoping & Human Approval Gate:**
  - All scanner and verifier tools declare `@tool(min_scope="READ_ONLY", idempotent=True)`.
  - Exporting patch diffs or issue payloads requires passing `approval_callback` (`--approval pause | allow_once | deny`), supporting exact single-use consumption (`allow_once`) and clean cancellation without disk mutation on `deny`.
- **FR-05 — Durable Sessions & Portable Memory:**
  - Every audit accepts `--session-id <id>` and `--resume`. Cross-process incremental runs reuse `--session-id` with `agent.run(..., resume=True)`.
  - When policy confirmation pauses in `--approval pause` mode (`metadata["respond_kind"] == "policy_confirmation_prompt"`), the CLI keeps the `Agent` context open and prompts `[y/N]`, resuming the waiting `thread_id` via `agent.run("yes", thread_id=result.thread_id)` (or `"no"` on decline).
  - `baseline_store.py` uses `openminion.modules.memory.portability` (`MemoryBundle`, `export_bundle`, `import_bundle`, `load_bundle`, `save_bundle`) for portable audit memory snapshots alongside a local JSON baseline cache.
- **FR-06 — Typed Structured Output:**
  - Final output conforms strictly to `DriftAuditReport` passed via `Agent(..., output_type=DriftAuditReport)`. Catching `AgentOutputValidationError` logs `raw_text` safely and triggers a clean diagnostic failure code (`exit 2`).
- **FR-07 — Provider Portability & Optional Cortensor Portal Mode:**
  - Configure providers cleanly via generated/user `agents.json` passed to `Agent(config_path=..., agent_id=..., model=...)` paired with `.env` / environment variables (`openai`, `gemini`, `anthropic`, `openrouter`, `ollama`, or `cortensor-portal` base URL when available).
  - Gracefully surface `ProviderError` (`exc.code`, `exc.message`) and `TurnTimeoutError` without losing partial collected evidence.
- **FR-08 — Inspectable Diagnostics & Hackathon Report Auto-Export:**
  - Every completed run records `AgentRunResult.stats`, `run_state`, `metadata`, and live `agent.run_stream(..., on_delta=...)` events, writes redacted `audit-report.json` and `audit-report.md`, and updates `trace-metrics.json` summarizing tool call counts, latencies, failures, and SDK friction observed.
- **FR-09 — Dual Audit Targets (Fixture + Live Dogfooding):**
  - `driftguard demo` audits `fixtures/sample_drifted_repo` for 1-minute reproducibility.
  - `driftguard audit <path_to_openminion_clone>` runs against real OpenMinion documentation and verifies known vs. newly discovered drift.

---

## 9. Domain Data Models & Tool Contracts

### 9.1 Core Pydantic v2 Schemas (`src/driftguard/domain/models.py`)

```python
from enum import Enum
from pydantic import BaseModel, Field

class ClaimKind(str, Enum):
    CLI_COMMAND = "cli_command"
    PYTHON_IMPORT = "python_import"
    REPO_PATH = "repo_path"

class VerdictStatus(str, Enum):
    VERIFIED = "verified"
    DRIFT = "drift"
    INCONCLUSIVE = "inconclusive"
    WAIVED = "waived"

class Claim(BaseModel):
    claim_id: str
    kind: ClaimKind
    source_file: str
    line_number: int = Field(ge=1)
    raw_text: str
    tokens: list[str] = Field(default_factory=list)

class EvidenceRecord(BaseModel):
    claim_id: str
    status: VerdictStatus
    expected: str
    actual: str
    verifier_tool: str

class DriftFinding(BaseModel):
    claim: Claim
    evidence: EvidenceRecord
    severity: str  # "high" | "medium" | "low"
    explanation: str
    suggested_fix: str = ""

class PatchProposal(BaseModel):
    target_file: str
    unified_diff: str
    rationale: str

class DriftAuditReport(BaseModel):
    repo_name: str
    session_id: str
    provider_used: str
    total_claims_scanned: int = Field(ge=0)
    findings: list[DriftFinding] = Field(default_factory=list)
    patches: list[PatchProposal] = Field(default_factory=list)
    blocks_exercised: list[str] = Field(default_factory=list)
    sdk_observations: list[str] = Field(default_factory=list)
```

### 9.2 Tool Contract Discipline (Working Around & Documenting Issue `#1116`)

Open issue `#1116` in `openminion/openminion` documents that `@tool` arguments typed as `Optional[list[...]]` or `dict[...] | None` can fail stringified-JSON coercion under Pydantic v2. Therefore:
1. **Production Tools Guarantee:** All DriftGuard `@tool` functions (`scan_markdown_claims`, `verify_cli_command`, `verify_python_symbol`, `verify_repo_path`, `write_patch_bundle`) strictly use **non-optional primitive types or explicit required lists** (`str`, `int`, `bool`, or comma-separated/plain `str` inputs) so production runs never trigger `#1116`.
2. **Dedicated Diagnostic Repro Test:** `tests/tools/test_openminion_1116_repro.py` explicitly exercises the `Optional[list[str]]` coercion path against OpenMinion `0.1.26` to capture verifiable bug-report & Fix PR evidence.

---

## 10. Non-Functional Requirements & Security Guardrails

- **No Arbitrary Shell Execution:** Never pass `shell=True` to `subprocess.run`. Execute only explicit argv arrays (`[sys.executable, "-m", binary, ...]` or resolved allowlisted executable) invoking read-only inspection flags (`--help`, `-h`, `--version`).
- **Path Traversal Prevention:** `path_sandbox.py` resolves `Path.resolve()` and enforces `.is_relative_to(repo_root)` on every file read and `.driftguard/patches/` write.
- **Secret Redaction:** `secret_redactor.py` scrubs environment-variable values, `sk-*` / `AIza*` / `ghp_*` patterns, and bearer headers from all persisted `trace-metrics.json`, `MemoryBundle` exports, and Markdown artifacts.
- **Cross-Platform Determinism:** Full UTF-8 encoding enforcement (`encoding="utf-8"`) for Windows PowerShell 5.1 / `cp1252` environments and POSIX shells alike.
- **Performance Targets:** Deterministic scan + verification of `50` Markdown claims completes in `<= 10s` locally (excluding external LLM round-trips); full live model audit completes in `<= 90s`.

---

## 11. Adversarial Self-Critique & Risk Matrix (Review Focus)

| # | High-Risk Failure Mode | Failure Impact | Mitigation Strategy | Pinned Verification Test |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Markdown placeholders (`<name>`, `[ARGS]`, `...`) flagged as missing flags/paths** | High false-positive rate destroys tool credibility | Token normalizer detects `<...>`, `[...]`, `{...}`, and wildcard placeholders prior to `--help` / path checks and classifies structural placeholders cleanly. | `tests/domain/test_markdown_claim_parser.py::test_ignores_placeholder_syntax` |
| **2** | **Windows vs. POSIX CLI resolution & `cp1252` Unicode crashes** | `verify_cli_command` fails locally on Windows when docs contain smart quotes or UTF-8 symbols | Enforce `encoding="utf-8", errors="replace"`, `[sys.executable, "-m", ...]` module dispatch, and platform-neutral argv tokenization (`shlex.split` with Windows safe path handling). | `tests/tools/test_cli_verify_tool.py::test_windows_utf8_help_parsing` |
| **3** | **OpenMinion `0.1.26` `@tool` coercion bug (`#1116`) crashes tool execution** | Model returns stringified JSON array or null to a tool parameter and runtime raises validation error | Production `@tool` signatures avoid `Optional`/`Union` containers entirely; isolate `#1116` inside a dedicated diagnostic test for upstream reporting. | `tests/tools/test_openminion_1116_repro.py::test_optional_list_coercion_behavior` |
| **4** | **LLM timeout, rate limit, or schema failure (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`)** | Entire audit aborts mid-run with lost verification work | Persist verified `EvidenceRecord[]` before `Handoff`/final formatting; wrap `agent.run` in explicit exception handlers returning clean error diagnostics + partial JSON evidence. | `tests/agents/test_coordinator.py::test_handles_provider_and_validation_errors` |
| **5** | **Approval denial or pause mutates disk or loses session thread context** | Silent unauthorized writes violate safety contract (`AG-02`) | Gate `write_patch_bundle` inside `Handoff` checked by `approval_callback`; assert zero files created under `.driftguard/patches/` on `pause` or `deny`, and verify `thread_id` resume writes exactly once. | `tests/agents/test_approval_policy.py::test_pause_deny_and_resume_thread` |

---

## 12. Testing & Verification Strategy

1. **Tier 1 — Deterministic Domain Unit Tests (`pytest tests/domain`):** Zero network or LLM dependency. Covers Markdown claim parsing, placeholder filtering, Click/Typer/argparse `--help` extraction, AST symbol matching, and unified diff formatting.
2. **Tier 2 — Tool & Sandbox Integration Tests (`pytest tests/tools`):** Verifies path traversal rejection, allowlisted subprocess execution on `fixtures/sample_drifted_repo`, secret redaction, and `#1116` diagnostic repro.
3. **Tier 3 — OpenMinion Agent Runtime Tests (`pytest tests/agents tests/diagnostics`):** Exercises `Agent`, `subagent`, `Handoff`, `approval_callback` (`pause` / `allow_once` / `deny`), `thread_id` & `resume=True`, `MemoryBundle` export/import portability, and `AgentRunResult.stats` + `run_stream` capture.
4. **Tier 4 — Live Real-Model Verification & Dogfooding Run:**
   - Run `driftguard demo` against `fixtures/sample_drifted_repo` with a live model provider (and Cortensor Portal if access is granted) to confirm end-to-end typed report + approval pause/resume + patch export.
   - Run `driftguard audit` against a local clone of `openminion/openminion` to confirm detection of real CLI/doc drift issues and gather empirical findings for `BUILDING_BLOCKS_TESTED.md`.

---

## 13. Phased Delivery Roadmap (Pre-Dec 18, 2026)

| Phase | Target Scope | Primary Deliverables | Exit Gate |
| :--- | :--- | :--- | :--- |
| **Phase 1: Core Domain & Tools** | `pyproject.toml`, `domain/`, `tools/`, `fixtures/sample_drifted_repo/` | Deterministic parser, AST/CLI/path verifiers, sandbox guardrails | All Tier 1 & Tier 2 `pytest` checks pass locally (`100%`) |
| **Phase 2: OpenMinion SDK Pipeline** | `agents/`, `memory/`, `diagnostics/`, `cli/`, `skills/` | Multi-role orchestration (`subagent` + `Handoff`), `approval_callback` + resume, `MemoryBundle`, `TurnTelemetry` exporter | Tier 3 tests pass + live `driftguard demo` completes with real LLM |
| **Phase 3: Live Dogfooding & Upstream Findings** | Audit `openminion/openminion` live + optional Portal/Gemma4 run | Real drift report, populated `BUILDING_BLOCKS_TESTED.md` & `WHAT_WE_LEARNED.md`, vetted GitHub Issue / Fix PR attempt | Original findings verified; secret scan clean; zero PII/keys in logs |
| **Phase 4: Demo Video & Submission** | `README.md`, 1–5 min screen-recorded demo, Hackathon #5 repo PR, DoraHacks Build | Public repo pushed, Hackathon #5 submission PR opened, DoraHacks form submitted | Clean fresh-clone setup verified prior to December 18, 2026 PT |

---

## 14. Cortensor Hackathon #5 Submission Checklist Mapping

- [ ] Official OpenMinion & Cortensor repositories starred/followed (`github.com/openminion/openminion`, `github.com/openminion`, `github.com/cortensor`, X `@OpenMinion` & `@cortensor`).
- [ ] Public repository (`github.com/.../driftguard`) with crisp `README.md` containing setup, environment template (`.env.example`), and one-command run instructions.
- [ ] Explicit explanation of the OpenMinion `0.1.26` SDK workflow (`Agent`, `subagent`, `Handoff`, `tool`, `approval_callback`, `MemoryBundle`, `output_type`, `TurnTelemetry`).
- [ ] Working reproducible example (`driftguard demo`) plus real-repo audit proof (`driftguard audit`).
- [ ] **1–5 minute demo video** showing real model execution, pause/resume approval flow, drift findings, and generated report/patch output.
- [ ] **Building Blocks Tested** note (`docs/BUILDING_BLOCKS_TESTED.md`) detailing every SDK surface tested, what worked, and exact friction points.
- [ ] **What We Learned** note (`docs/WHAT_WE_LEARNED.md`) with concrete, actionable product feedback for OpenMinion & Cortensor.
- [ ] Optional Bonus: Original issue report + substantive Fix PR on `openminion/openminion` (following maintainer acknowledgment) & Portal/Gemma4 telemetry if access is available.
- [ ] Pull Request opened to the official Cortensor Hackathon #5 submission repository (verify exact repo URL from Cortensor Discord / Hackathon #5 docs before Phase 4) + Build submitted on DoraHacks (`https://dorahacks.io/hackathon/2418/detail`) before deadline.
