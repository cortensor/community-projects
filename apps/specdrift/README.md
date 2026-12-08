# SpecDrift — Autonomous API-Contract & Documentation Drift Auditor

[![OpenMinion](https://img.shields.io/badge/openminion-0.1.25-38bdf8)](https://github.com/openminion/openminion)
[![License: MIT](https://img.shields.io/badge/License-MIT-34d399.svg)](LICENSE)
[![Cortensor Hackathon #5](https://img.shields.io/badge/Cortensor-Hackathon%20%235-fbbf24)](https://dorahacks.io/hackathon/2418/detail)

> **Built for Cortensor Hackathon #5** by **AlphaRail Studio**.
> Detect silent drift between Python source contracts (`__all__`, AST definitions, `argparse`/`typer` CLI flags, `pyproject.toml`) and Markdown docs (`README.md`, `API_COMPATIBILITY.md`), verify findings via a bounded OpenMinion `subagent()`, propose approval-gated patches under `ActionPolicy`, and track regressions across runs with portable `openminion.MemoryBundle` snapshots.

- **Interactive Zero-Install Workbench:** <https://jesseforex42-a11y.github.io/specdrift/>
- **1080p Demo Video:** <https://jesseforex42-a11y.github.io/specdrift/specdrift_demo_1080p.mp4>
- **Upstream OpenMinion Bug Report:** <https://github.com/openminion/openminion/issues/1038>
- **Upstream OpenMinion Fix PR (`16/16` tests passing):** <https://github.com/openminion/openminion/pull/1039>

---

## Why SpecDrift?

Fast-moving Python SDKs and CLI agents (including OpenMinion `0.1.x` and Cortensor Router clients) frequently drift between code and docs:
1. **`PHANTOM_EXPORT` (`CRITICAL`)** — API symbol documented in `README.md` that no longer exists in Python AST.
2. **`SIGNATURE_DRIFT` (`HIGH`)** — Python call site in Markdown code blocks passes unknown keyword args, too many positional args, or omits required parameters.
3. **`CLI_FLAG_DRIFT` (`HIGH`)** — CLI flag shown in docs on the target CLI but missing from `argparse`/`click`/`typer`.
4. **`VERSION_MISMATCH` (`HIGH`)** — Package version in docs disagrees with `pyproject.toml`.
5. **`UNDOCUMENTED_EXPORT` (`MEDIUM`)** — Symbol exported in `__all__` but omitted from all Markdown docs.

Pure LLM reviewers hallucinate symbol names and silently edit code. **SpecDrift** combines deterministic Python AST inspection with **8 OpenMinion `0.1.25` SDK building blocks** (plus a standalone `compat_proxy` HTTP shim for SSE-defaulting OpenAI-compatible gateways):

| # | OpenMinion `0.1.25` Building Block | How SpecDrift Uses It |
|---|---|---|
| 1 | `Agent` & `APIRuntime` | Runs coordinator and patcher agents from isolated `agents.json` profiles |
| 2 | `@tool` (`READ_ONLY` + `WRITE_SAFE`) | Exposes `scan_repo_ast`, `scan_repo_docs`, `run_drift_crosscheck`, and `apply_doc_patch` |
| 3 | Pydantic `output_type` | Coerces coordinator output into typed `DriftAuditReport` and subagent output into `SubagentVerification` |
| 4 | `subagent()` delegation | Spawns bounded read-only `drift_verifier` (`timeout_seconds=60`) to cross-check findings |
| 5 | `ActionPolicy` + `approval_callback` | Gates `WRITE_SAFE` `apply_doc_patch` calls behind explicit operator approval + strict workspace/doc-extension confinement |
| 6 | `run_stream(on_delta=...)` | Captures live turn progress events and per-turn latency timings |
| 7 | Durable SQLite `session_id` | Resumes Turn 1's exact audit session on Turn 2 for remediation planning or approved patching |
| 8 | `openminion.MemoryBundle` | Exports/imports portable drift baselines (`export_bundle`/`save_bundle`/`load_bundle`/`import_bundle`) and computes line-accurate regression diffs (`IMPROVED` / `REGRESSED` / `STABLE`) |

---

## Public API

All 12 symbols exported in `specdrift.__all__`:

- `scan_repository` — Full deterministic Python AST vs Markdown contract drift scan (`alias` for `compute_drift`).
- `compute_drift` — Cross-checks Python AST exports, signatures, CLI flags, and `pyproject.toml` version against Markdown docs.
- `scan_python_ast` — Extracts `__all__` exports, top-level `def`/`class` signatures, and `argparse`/`click`/`typer` CLI flags.
- `scan_markdown_docs` — Extracts documented backtick symbols, target-CLI flags, Python AST call sites, and version claims.
- `apply_confined_patch` — Applies an exact, workspace-confined text replacement strictly to `.md`/`.txt`/`.rst` files.
- `DriftAuditReport` — Pydantic model for structured coordinator audit output (verdict, drift score, findings, patch proposals).
- `DriftFinding` — Pydantic model representing a single verified contract drift finding.
- `PatchProposal` — Pydantic model for an exact-match documentation patch (target file, find text, replace text, rationale).
- `SubagentVerification` — Pydantic model for bounded `subagent()` cross-check verification output.
- `export_drift_baseline` — Saves drift findings into a portable OpenMinion MemoryBundle JSON file.
- `load_drift_baseline` — Loads and validates a saved MemoryBundle baseline against malformed payloads.
- `diff_drift_baselines` — Computes IMPROVED, REGRESSED, or STABLE diffs between a prior baseline and current findings.

---

## Quick Start

```bash
git clone https://github.com/jesseforex42-a11y/specdrift.git
cd specdrift
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e . pytest

# 1. Run deterministic unit & security confinement tests (no API key needed)
.venv/bin/pytest -v tests/test_specdrift.py

# 2. Run deterministic AST-vs-Markdown contract scan on the bundled fixture
.venv/bin/specdrift scan examples/sample_cortensor_sdk

# 3. Run a full live model-backed OpenMinion 0.1.25 audit
export OPENAI_API_KEY="your-key"
export SPECDRIFT_BASE_URL="https://api.openai.com/v1" # or Cortensor Portal / local router
.venv/bin/specdrift audit examples/sample_cortensor_sdk \
  --model gemini/gemma-4-31b-it \
  --baseline /tmp/specdrift_baseline.json \
  --audit-log /tmp/specdrift_trace.jsonl

# 4. Run multi-model benchmark side-by-side
.venv/bin/specdrift bench examples/sample_cortensor_sdk \
  --models "oc/nemotron-3.5-lightning-free,oc/hy4-flash-free,gemini/gemma-4-31b-it" \
  --out bench/live_benchmark_results.json
```

---

## Project Layout

```text
specdrift/
├── src/specdrift/
│   ├── analyzer.py       # Deterministic AST + Markdown contract drift engine & confined patcher
│   ├── models.py         # Pydantic structured output schemas (DriftAuditReport, SubagentVerification)
│   ├── memory_store.py   # Portable openminion.MemoryBundle baseline export/import & regression diff
│   ├── compat_proxy.py   # Local loopback shim injecting "stream": false for SSE-defaulting gateways
│   ├── agent_runner.py   # OpenMinion 0.1.25 multi-agent coordinator, subagent & session-resuming patcher
│   └── cli.py            # CLI (`specdrift scan | audit | bench`)
├── examples/sample_cortensor_sdk/  # Drifted Cortensor Router mini-SDK fixture (all 4 drift classes)
├── tests/test_specdrift.py         # Unit, patch-to-clean, path-escape & MemoryBundle regression tests
├── bench/live_benchmark_results.json
├── docs/index.html                 # Zero-install interactive GitHub Pages workbench
├── BUILDING_BLOCKS_TESTED.md       # Detailed OpenMinion 0.1.25 building-block evaluation
├── WHAT_WE_LEARNED.md              # Actionable product & model feedback for OpenMinion & Cortensor
├── STATUS.md
├── RELEASE.md
└── PROJECTS.yml
```

## Documentation
- [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md)
- [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md)
- [STATUS.md](STATUS.md)
- [RELEASE.md](RELEASE.md)
