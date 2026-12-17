# OpenMinion 0.1.27 Upstream Fix PRs & RepoTriageSentinel v2.0.0

**3 MERGED Upstream Fix PRs on [`OpenMinion/openminion`](https://github.com/OpenMinion/openminion) (`#862`, `#863`, `#864`, shipped to PyPI in official `v0.1.25` through `v0.1.27`) + a Multi-Agent Git Release-Readiness, Secret-Leak & Cross-Run Regression Triage Agent verified on `openminion==0.1.27`** for **Cortensor Hackathon #5**.

> **Execution Transparency**: Verified end-to-end on unmodified **`openminion==0.1.27`** in both **live LLM mode** (`--provider gemini --model gemini-2.5-flash`, `20` live HTTP 200 calls, `56` `run_stream()` events, `27s`, sanitized evidence in [`examples/live_run_0_1_27/`](./examples/live_run_0_1_27/README.md)) and **offline deterministic mode** (`--demo-local`, `12/12` automated unit and E2E tests requiring zero API keys). Live Cortensor Portal (`https://api.cortensor.app/v1`, `oss-20b`), direct Cortensor Router, OpenAI, OpenRouter, Gemini, Ollama, and Anthropic presets are built in via environment variables.

- **Standalone Source Repository**: [https://github.com/LHorTL/openminion-repo-sentinel](https://github.com/LHorTL/openminion-repo-sentinel)
- **Technical Showcase (GitHub Pages)**: [https://lhortl.github.io/openminion-repo-sentinel/](https://lhortl.github.io/openminion-repo-sentinel/)
- **Live `openminion==0.1.27` Model Run Evidence**: [examples/live_run_0_1_27/README.md](./examples/live_run_0_1_27/README.md) ([`triage_output.json`](./examples/live_run_0_1_27/triage_output.json) · [`triage_report.md`](./examples/live_run_0_1_27/triage_report.md) · [`triage_memory_bundle.json`](./examples/live_run_0_1_27/triage_memory_bundle.json) · [`stream_trace.txt`](./examples/live_run_0_1_27/stream_trace.txt))
- **HD Walkthrough Demo Video (`v2.0.0`, 1280x720 H.264, Offline Deterministic Harness)**: [Download / Watch `repotriagesentinel-v2-demo.mp4`](https://github.com/LHorTL/openminion-repo-sentinel/releases/download/v2.0.0/repotriagesentinel-v2-demo.mp4) ([GitHub Release `v2.0.0`](https://github.com/LHorTL/openminion-repo-sentinel/releases/tag/v2.0.0))
- **OpenMinion Building Blocks & Field Report**: [BUILDING_BLOCKS_TESTED.md](./BUILDING_BLOCKS_TESTED.md) · [SDK_FEEDBACK_REPORT.md](./SDK_FEEDBACK_REPORT.md) · [patches/README.md](./patches/README.md) · [STATUS.md](./STATUS.md) · [RELEASE.md](./RELEASE.md)

---

## 1. Upstream Fix PRs on `OpenMinion/openminion` (3/3 MERGED & Shipped in PyPI `v0.1.25–0.1.27`)

While building and stress-testing against unmodified `openminion==0.1.24`, we isolated source-verified SDK bugs, authored 5 `git apply`-verified patches, and submitted 3 upstream Fix PRs to [`OpenMinion/openminion`](https://github.com/OpenMinion/openminion). **All 3 PRs were merged into upstream `dev`/`main` and shipped to PyPI in [`v0.1.25`](https://github.com/OpenMinion/openminion/releases/tag/v0.1.25) (carried forward in `v0.1.26` and [`v0.1.27`](https://github.com/OpenMinion/openminion/releases/tag/v0.1.27))**, and PR `#862` is called out in the official `v0.1.25` release notes.

| Upstream PR / Patch | Severity | Upstream Status & PyPI Release | Merge Commit / Tests | Target Module & Root-Cause Fix |
| :--- | :--- | :--- | :--- | :--- |
| [**PR #862**](https://github.com/openminion/openminion/pull/862) · [`Patch 0001`](./patches/0001-cortensor-enable-fallback-tool-calls-and-http-reuse.patch) | **S-Tier / Cortensor** | **MERGED** (`2026-11-30`) · **PyPI `v0.1.25–0.1.27`** | `836ecccb` · `169 passed` | `cortensor/adapter.py`: replaced hardcoded `fallback_enabled=False` with `supports_fallback_tool_calling()` so `/api/v2/completions` tool calls parse instead of silently dropping; restored `http_client` connection reuse. |
| [**PR #863**](https://github.com/openminion/openminion/pull/863) · [`Patch 0003`](./patches/0003-policy-windows-skip-posix-world-writable-check.patch) | **A-Tier / Windows** | **MERGED** (`2026-11-29`) · **PyPI `v0.1.25–0.1.27`** | `4b701c32` · `48 passed` | `policy/diagnostics/security.py`: skips POSIX `stat.S_IWOTH` checks on Windows (`os.name == "nt"`), removing 3 false-positive world-writable warnings in `openminion doctor`. |
| [**PR #864**](https://github.com/openminion/openminion/pull/864) · [`Patch 0004`](./patches/0004-config-default-channel-and-wheel-doc-url.patch) | **A-Tier / Config DX** | **MERGED** (`2026-11-28`) · **PyPI `v0.1.25–0.1.27`** | `13ba201c` · `85 passed` | `base/config/core.py`: defaults `AgentProfileConfig.default_channel` to `"console"`, fixing turn-1 `RuntimeError: inbound authenticity denied (reason=invalid_channel)` under programmatic `APIRuntime.from_config()`. |
| [`Patch 0002`](./patches/0002-handoff-shared-tool-reuse-and-callback-forwarding.patch) | **S-Tier / SDK Core** | Same-thread dedup fixed in `0.1.27`; callback forwarding archived | Verified in suite | `api/agent.py`, `api/handoff.py`: prevents cross-thread shared-runtime `Handoff` deadlocks and forwards parent `approval_callback`/`timeout_seconds`/`cancel_event`/`on_delta`. |
| [`Patch 0005`](./patches/0005-agent-typed-approval-error-before-output-coercion.patch) | **A-Tier / Typed API** | Patch archive (`0.1.27` repro still active) | Repro in suite | `api/agent.py`: raises typed `AgentApprovalRequiredError` before `_coerce_output()` when a structured-output turn stops on policy denial or confirmation. |

Upgrading to `openminion==0.1.27` also surfaced 3 fresh live-model runtime notes (documented in Section 3 of **[SDK_FEEDBACK_REPORT.md](./SDK_FEEDBACK_REPORT.md)**): `ClosureJudgment.final_answer` JSON double-decoding on raw JSON replies, session-event `depth >= 6` truncation (`event_writes.py:29`) inside nested Handoff outputs, and missing automatic `output_type` schema injection in `Agent._build_payload()`.

---

## 2. RepoTriageSentinel v2.0.0 Architecture (`openminion==0.1.27`)

`RepoTriageSentinel` runs a repeatable pre-release security and hygiene audit over any local repository, exercising OpenMinion `0.1.27`'s native runtime primitives end-to-end:

```text
CLI / run_repo_triage()
  ├── Programmatic OpenMinionConfig.from_dict() + APIRuntime.from_config()  (no CLI shell-out)
  ├── MemoryBundle load_bundle() + import_bundle()  (loads prior baseline from --state-dir)
  ├── Agent[str, ReleaseTriageReport].run_stream(on_delta=...)
  │     ├── @tool(min_scope="READ_ONLY", idempotent=True): inspect_git_repo          [0 prompts]
  │     ├── @tool(min_scope="READ_ONLY", idempotent=True): scan_secret_leaks         [0 prompts]
  │     ├── @tool(min_scope="READ_ONLY", idempotent=True): check_release_readiness   [0 prompts]
  │     ├── Handoff -> transfer_to_security_specialist (isolated peer APIRuntime)
  │     │     └── Agent[str, SecurityAuditVerdict] + @tool(min_scope="READ_ONLY"):
  │     │           audit_dependency_and_secret_context (.env, keys, unpinned deps, Dockerfile :latest)
  │     └── @tool(dangerous=True, idempotent=False): write_triage_report
  │           └── Policy-gated by approval_callback + scoped_write_root() path containment
  ├── subagent(sentinel_agent, name="release_brief_writer", output_type=ReleaseBrief)
  │     └── Isolated SubagentRunContext + @tool(min_scope="READ_ONLY"): summarize_recent_changes
  └── MemoryBundle export_bundle() + save_bundle()  (persists snapshot & computes cross-run diff)
```

### Verified Live Model Run (`openminion==0.1.27` + `gemini-2.5-flash`)

On `2026-12-17T14:17:20Z` (`27s` total), `repo-sentinel` ran live against a clean clone of this repository using `--provider gemini --model gemini-2.5-flash`:
- Completed `20` live `HTTP 200 OK` LLM calls across the main orchestrator, `security_specialist` Handoff peer, and `release_brief_writer` subagent (`subagent-26b7186817d9`).
- Streamed `56` live `run_stream()` events (`PhaseStatus`, `budget_event`, `tool_started`, `tool_completed`) across all 5 tools (`inspect_git_repo`, `scan_secret_leaks`, `check_release_readiness`, `transfer_to_security_specialist`, `write_triage_report`).
- Triggered `0` approval prompts for all 3 `READ_ONLY` tools while enforcing explicit `approval_callback` gates for `transfer_to_security_specialist` and `write_triage_report`.
- Persisted `triage_report.md` (`758` bytes) and `triage_memory_bundle.json` (`memory_bundle.v1`), returning `release_ready=true`, `risk_level="LOW"`, and `security_specialist_verdict="CLEAR"`.
- Full sanitized inputs, outputs, and traces live in [`examples/live_run_0_1_27/`](./examples/live_run_0_1_27/README.md).

### Key Capabilities
1. **Least-Privilege `@tool` Suite (`src/sentinel/tools.py`)**: Five `min_scope="READ_ONLY", idempotent=True` tools run with zero confirmation prompts under `action_policy.mode="ask"`. One `dangerous=True, idempotent=False` writer (`write_triage_report`) requires `approval_callback` approval and enforces `scoped_write_root()` path containment (blocking `..` traversal and `.git/` writes).
2. **Peer `Handoff` Specialist (`src/sentinel/agent.py`)**: Delegates `.env`, private key, unpinned dependency, and Dockerfile `:latest` inspection to `security_specialist` (`Agent[str, SecurityAuditVerdict]`) on a dedicated `APIRuntime`.
3. **Bounded `subagent()` Brief Synthesis (`src/sentinel/agent.py`)**: Spawns `release_brief_writer` via `openminion.subagent(...)` with an isolated `SubagentRunContext` to produce a typed `ReleaseBrief`.
4. **Live Streaming (`run_stream`)**: Streams `PhaseStatus`, `budget_event`, and tool lifecycle events to `stderr` when `--stream` is passed.
5. **Cross-Run `MemoryBundle` Regression Diffing (`src/sentinel/memory_store.py`)**: Saves `triage_memory_bundle.json` via `export_bundle` / `save_bundle` and reloads prior runs via `load_bundle` / `import_bundle` to compute `new_secrets`, `resolved_secrets`, `new_gaps`, `resolved_gaps`, and `trend` (`baseline` / `improved` / `regressed` / `unchanged`).
6. **Multi-Provider BYOK + Offline Deterministic Harness**: Supports `--provider cortensor-portal`, `cortensor`, `gemini`, `openai`, `openrouter`, `ollama`, `anthropic`, plus `--demo-local` for zero-key offline reproduction.

---

## 3. Quick Start & Verification

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -e .
```

### 1. Run Full `openminion==0.1.27` Verification Suite (`12/12` Tests)

Covers full multi-agent E2E runs, cross-run `MemoryBundle` diffing, path-containment guards, Gemini preset wiring, and regression checks confirming our merged PRs `#862`, `#863`, and `#864` are live in `0.1.27`:

```bash
# macOS / Linux
PYTHONPATH=src python -m unittest discover -s tests -v
```

```powershell
# Windows PowerShell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 2. Run Offline Deterministic Demo (Zero API Keys)

```bash
# Run 1: creates baseline MemoryBundle in ./.sentinel-state/triage_memory_bundle.json
repo-sentinel . --demo-local --state-dir ./.sentinel-state --report-out ./triage-demo.md --auto-approve --stream

# Run 2: imports prior MemoryBundle & reports cross-run diff_from_previous
repo-sentinel . --demo-local --state-dir ./.sentinel-state --stream
```

### 3. Run With a Live LLM (`Cortensor Portal`, `Gemini`, `OpenAI`, or `Ollama`)

Always provide keys through environment variables; never commit secrets into files:

```bash
# Cortensor Portal (OpenAI-compatible endpoint, oss-20b)
export CORTENSOR_API_KEY="<your-cortensor-portal-api-key>"
repo-sentinel . --provider cortensor-portal --model oss-20b \
  --state-dir ./.sentinel-state --report-out ./triage-report.md --auto-approve --stream

# Google Gemini (OpenAI-compatible endpoint, verified on openminion==0.1.27)
export GEMINI_API_KEY="<your-gemini-api-key>"
repo-sentinel . --provider gemini --model gemini-2.5-flash \
  --state-dir ./.sentinel-state --report-out ./triage-report.md --auto-approve --stream

# Local Ollama (no external API key required)
repo-sentinel . --provider ollama --model llama3.1 --state-dir ./.sentinel-state --stream
```

## License

MIT — see [LICENSE.md](./LICENSE.md).
