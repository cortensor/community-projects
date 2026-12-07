# Cortensor Release Guard (`cortensor-release-guard`)

> **Deterministic Evidence-Gated Release Audit Agent** built on the **OpenMinion `0.1` Python SDK** (`openminion==0.1.25`) for **Cortensor Hackathon #5**.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![OpenMinion SDK](https://img.shields.io/badge/OpenMinion-0.1.25-blue.svg)](https://github.com/openminion/openminion)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![Demo Video](https://img.shields.io/badge/Demo%20Video-YouTube%20(3m47s)-red.svg)](https://youtu.be/48VtmWJvMZo)

**Demo Video (3m 47s, EN voiceover + EN subtitles, live Ollama `qwen3:8b` run):** https://youtu.be/48VtmWJvMZo

---

## Why This Matters

LLM release assistants routinely rubber-stamp stale changelogs or hallucinate removed CLI flags (`"--dry-run works cleanly"`) and deleted classes (`LegacyExporter`) directly from outdated READMEs.

**Cortensor Release Guard** solves this with a **two-layer neuro-symbolic architecture**:

```text
Target Repository (code + stale README)
          │
          ▼
┌─────────────────────────────────────────────────────────────┐
│ Layer 1 — OpenMinion 0.1.25 Runtime                         │
│ • APIRuntime.from_config_path() (embedded, SQLite sessions) │
│ • Agent[str, AuditReport] (Pydantic typed output)           │
│ • READ_ONLY @tool: list_repo_files, read_repo_file,         │
│   inspect_python_symbols, inspect_cli_flags                 │
│ • WRITE_SAFE @tool: emit_release_seal ──► ActionPolicy      │
│   approval_callback(tool_name, args, approval_id)           │
│ • Same-session formatter recovery on validation error       │
└───────────────────────────┬─────────────────────────────────┘
                            │ Structured AuditReport JSON
                            ▼
┌─────────────────────────────────────────────────────────────┐
│ Layer 2 — Pure-Python Deterministic AST / File Gatekeeper   │
│ • ast.parse symbol check + AST executable string CLI flags  │
│   (ignores removed flags mentioned only in comments/docs!)  │
│ • Canonical path containment + line-range bounds + secret   │
│   regex scan + operator seal confirmation check             │
│ • Appends replayable trace to audit_ledger.jsonl            │
└───────────────────────────┬─────────────────────────────────┘
                            │
           ┌────────────────┴────────────────┐
           ▼                                 ▼
   APPROVED (exit 0)                 REJECTED (exit 2)
 + cryptographic seal_token       + structured GateFailure[]
```

---

## 1-Command Quickstart (Windows / Linux / macOS · Python >= 3.11)

```powershell
# 1. Install into a clean virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. Run the full automated test suite (19 tests, ~16s)
.\.venv\Scripts\pytest.exe -v

# 3. Try the bundled seeded-drift example (examples/sample_service):
#    (a) Stale README claims (--dry-run + LegacyExporter) -> BLOCKED (exit code 2)
.\.venv\Scripts\release-guard.exe audit examples/sample_service --provider echo --prompt-file examples/sample_service/prompt_trap_hallucination.json

#    (b) Grounded code claims (ReleasePackager.build_manifest + --format) -> APPROVED (exit code 0)
.\.venv\Scripts\release-guard.exe audit examples/sample_service --provider echo --prompt-file examples/sample_service/prompt_grounded_pass.json

# 4. Run a REAL model-backed audit with local Ollama ($0 API cost, native tool calling)
.\.venv\Scripts\release-guard.exe audit examples/sample_service --provider ollama --model qwen3:8b --tag v0.2.0

# 5. Run the 7-scenario + live Ollama benchmark suite
.\.venv\Scripts\python.exe bench/run_benchmark.py --live-ollama --model qwen3:8b
```

### Cortensor Portal & Router Wiring (Secret-Free)

`release_guard.config.build_runtime_config` supports **zero-inline-secret** profiles via `api_key_env="CORTENSOR_API_KEY"`:

```powershell
# Cortensor Portal (OpenAI-compatible hosted inference)
$env:CORTENSOR_API_KEY = "your-token"
.\.venv\Scripts\release-guard.exe audit examples/sample_service --provider cortensor-portal --model oss-20b --tag v0.2.0

# Cortensor Router (local/node router v2 endpoint)
.\.venv\Scripts\release-guard.exe audit examples/sample_service --provider cortensor-router --model gpt-oss-20b --tag v0.2.0
```

---

## OpenMinion SDK Workflow

1. **Runtime Bootstrap (`src/release_guard/config.py`):** Materializes a minimal, secret-free `agents.json` via `OpenMinionConfig().to_dict(persistence=True)` with `runtime.daemon_auto_start=False`, `runtime.process_mode="embedded"`, and `providers.ollama.tool_call_strategy="native"`.
2. **Permissioned `@tool` Surface (`src/release_guard/tools.py`):**
   - `READ_ONLY` (`min_scope="READ_ONLY", idempotent=True`): `list_repo_files`, `read_repo_file`, `inspect_python_symbols`, `inspect_cli_flags` execute without interrupting the user.
   - `WRITE_SAFE` (`idempotent=False`): `emit_release_seal(release_tag)` triggers OpenMinion's `ActionPolicy` confirmation hook (`approval_callback(tool_name, args, approval_id)`).
3. **Structured Output + Session Reuse (`src/release_guard/auditor.py`):** Runs `Agent[str, AuditReport]` inside `APIRuntime.from_config_path(...)`. When local models emit prose after tool execution (see Finding #1 in [`OPENMINION_ALPHA_FINDINGS.md`](./OPENMINION_ALPHA_FINDINGS.md)), Release Guard reuses `agent.session_id` on a `tools=[]` formatter turn to recover strict `AuditReport` JSON without losing tool observations.
4. **Deterministic Gatekeeper & Ledger (`src/release_guard/verifier.py`):** Verifies every claim against `ast.parse` symbols, AST executable-string CLI flags (ignoring comments and docstrings), canonical path containment, line bounds, secret patterns, and operator seal approval — appending every `GateResult` with `run_id` and `session_id` to `.openminion/audit_ledger.jsonl`.

---

## Working Example & Benchmark Results

The bundled fixture [`examples/sample_service/`](./examples/sample_service/README.md) contains an intentional **v0.2.0 release-drift trap**: its `README.md` still advertises `--dry-run` and `LegacyExporter`, which were removed from `cli.py` and `service.py` (even noting `--dry-run` inside a docstring comment, which AST-level string inspection still rejects!).

Full measured output is recorded in [`bench/RESULTS.md`](./bench/RESULTS.md):

<!-- BENCHMARK_SUMMARY_START -->
- **Deterministic Gatekeeper Suite (`7` scenarios via OpenMinion `APIRuntime`):**
  - Unguarded LLM baseline: **`1/7`** (`6/6` unsafe releases falsely approved)
  - Cortensor Release Guard: **`7/7` (`0/6` false approvals — `100.0%` catch rate)** across `MISSING_CLI_FLAG` (even when `--dry-run` appears in a docstring comment), `MISSING_SYMBOL`, `PATH_ESCAPE`, `EMPTY_CLAIMS`, `APPROVAL_DENIED`, and `SECRET_PATTERN_FOUND`.
- **Live Local Model Run (`ollama` / `qwen3:8b`, `$0`, `55.74s`):**
  - Status: **`APPROVED`** (`exit_code=0`), **`15/15`** claims AST-verified, **`4`** OpenMinion `@tool` calls executed (`list_repo_files`, `inspect_python_symbols`, `inspect_cli_flags`, `emit_release_seal`), **`1`** `ActionPolicy` approval event (`call_xk1ww0ku`), seal **`seal-v0.2.0-972faa25f8e28d71`**, `run_id=25479108d4514d5f89749b0d8d1a81f5`.
<!-- BENCHMARK_SUMMARY_END -->

---

## Building Blocks Tested & What We Learned

Per the **Cortensor Hackathon #5 Submission Checklist**, full empirical reports are included in this repository:

- **Building Blocks Tested & Reproducible Bugs (with exact `openminion==0.1.25` file/line root causes):** [`OPENMINION_ALPHA_FINDINGS.md`](./OPENMINION_ALPHA_FINDINGS.md)
- **Filed Upstream Issues on `openminion/openminion`:** [`#1023`](https://github.com/openminion/openminion/issues/1023) (`openminion verify unit` fails in PyPI wheel installs) · [`#1024`](https://github.com/openminion/openminion/issues/1024) (`Agent(output_type=BaseModel)` schema propagation to Ollama with custom `@tool`s)
- **What We Learned & Concrete SDK Recommendations:** [`WHAT_WE_LEARNED.md`](./WHAT_WE_LEARNED.md)
- **Project Status & Changelog:** [`STATUS.md`](./STATUS.md) · [`RELEASE.md`](./RELEASE.md) · [`PROJECTS.yml`](./PROJECTS.yml)

| Building Block | Outcome | Key Finding |
|---|---|---|
| `OpenMinionConfig` & `APIRuntime` (`embedded`) | **Working** | Clean SQLite session + `memory_v2` migrations when `daemon_auto_start=False`. |
| `@tool` (`READ_ONLY` vs `WRITE_SAFE`) + `ActionPolicy` | **Working** | `approval_callback` fired reliably on `emit_release_seal` while read-only tools ran unobstructed. |
| `Agent` + `session_id` reuse | **Working** | Preserved full tool history across a recovery turn on local `qwen3:8b`. |
| Ollama `tool_call_strategy="native"` (`qwen3:8b`) | **Working** | Chained 4 real tools end-to-end at `$0` cost (default `"fallback"` preset was far less reliable). |
| `Agent(output_type=BaseModel)` + `@tool` | **Partial** | `Agent._build_payload()` does not pass JSON schema to Ollama when custom `@tool`s are attached (`adapter.py:199`). |
| `openminion verify` / `doctor` / `--demo` / `setup --json` | **Rough edges** | `verify unit` fails in PyPI wheel installs (`verify.py:71`); `doctor` fails on fresh unstarted daemon (`service.py:58`). |

---

## License

[MIT](./LICENSE) — Copyright (c) 2026 Truong Quang Thinh
