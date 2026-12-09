# Cortensor Hackathon #5 — DoraHacks Submission & Demo Guide (`v0.3.1`)

## 1. DoraHacks Submission Copy (Ready to Paste)

### Project Name
`MinionForge`

### One-Line Tagline
Report-only probes show what broke. MinionForge also authors, self-heals, gates before disk write, exports, and live-loads verified OpenMinion `0.1` plugins — backed by deterministic test harness isolation, best-effort AST static pre-checks, real `subagent()` verifier execution, host-layer read-only Cortensor telemetry evaluation, 10-block Windows 11 audit, upstream `#940` PR mitigation, and CSRF-hardened Web Studio.

### Summary & OpenMinion `0.1.25` SDK Integration
**MinionForge (`v0.3.1`)** turns a natural-language Cortensor builder goal into a verified, live-tested OpenMinion local manifest plugin (`<slug>.manifest.json`, `<slug>.py` with `REGISTRAR = build_registrar(...)`, `SKILL.md`, deterministic `test_<slug>.py`, and non-executable `llm_suggested_tests.py.txt`) through a **5-stage self-healing OpenMinion `0.1.25` workflow**:

1. **Stage 0 — Streamed Runtime Intake (`APIRuntime.submit_turn` + `RuntimeTurnHandle.stream`)**: Streams `openminion.turn-stream.v1` `TurnChunk` events and extracts a concise plugin intent summary.
2. **Stage 1A / 1B — Dynamic LLM Authoring, Best-Effort AST Pre-Check, Pre-Write Approval Gate & Deterministic Test Harness**:
   - In `live` mode, OpenMinion's `Author Agent` drafts original `<slug>.py` and suggested test code in memory.
   - `safety.py` performs a best-effort static AST pre-check across **both** files **before** touching disk *(explicitly scoped as a bypassable static pre-check in CPython, not an OS security boundary)*.
   - Stage 1B requires `approval_callback` `ALLOW` (`--interactive-approve` prompts on `stdin` for human sign-off; default `policy_auto` runs non-interactive policy confirmation; `DENY` or `stdin` `EOF` halts before disk write or `pytest`).
   - LLM-authored `test_code` is **never auto-executed** — it is written only as non-executable review text (`llm_suggested_tests.py.txt`), while `pytest` runs MinionForge's deterministic `# MINIONFORGE_TRUSTED_TEST_HARNESS` contract harness in an API-key-stripped subprocess with timeout protection across latency (`runs/sample_trace.json`: `forge-0e09bf989e`, `4 passed in 2.08s`), Proof-of-Inference (`runs/sample_trace_poi.json`: `forge-3e51980d11`, `4 passed in 2.22s`), and Router SLA/budget (verified offline in unit tests) contracts.
3. **Stage 2 — Real `subagent()` Verifier + Permission Boundary Probe**: Invokes `subagent()` + `Handoff` with allowlisted tools (`check_plugin_safety`, `validate_plugin_manifest`, `run_plugin_tests`, `probe_permission_boundary`), records real verifier tool execution in `tool_audit_sink` (`4 passed in 1.99s`, no Stage 1 copying), and confirms dangerous tool calls are blocked (`DENY` -> `"default: Confirmation denied. The action was not run."`).
4. **Stage 3 — Live `APIRuntime` Plugin Activation & Manifest Verification Stamp**: Loads the checksum-stamped bundle into a fresh `APIRuntime(enabled_plugins=[slug])`, performs a `ToolRegistry lookup + direct handler smoke call` (`plugin.cortensor_node_health.check_health` with `{"latencies": [120.0, 260.0, 410.0, 520.0]}` -> `{"status": "healthy", "p95_ms": 520.0, "sample_count": 4}`, plus structured `activation_failed` async timeout handling), and stamps `provenance.verified = true` (`"by": "minion-forge-v0.3.1"`).
5. **Stage 4 — Memory Portability, Redaction, Export Closure & Web Studio (`MemoryBundle` + `runtime_posture` + `exporter.py`)**: Roundtrips run state via `MemoryBundle` (`memory_bundle.v1`), snapshots posture (`106` built-in tools), scrubs secrets and local paths (`redact_secrets` + `redact_paths`), supports AST-checked, checksum-consistent directory and `.zip` plugin bundle export (`minion-forge export --run-id ... --out ...` and `GET /api/runs/<run_id>/export.zip`, refusing symlinks and non-empty target directories), and renders everything in a CSRF-hardened 4-tab Web Studio.

### Building Blocks Tested & Key Upstream Contributions
- **10/10 Building Blocks Audited on Windows 11** (`scripts/audit_building_blocks.py` -> `runs/audit_report.json`): `10/10 PASS` (`7` clean, `3` blocks with `5` documented findings).
- **Upstream PR Mitigation for `OpenMinion/openminion#940` (`OpenMinion/openminion#984`)**: Included in [`patches/openminion_pr_940.patch`](./patches/openminion_pr_940.patch) ([`patches/OPENMINION_PR_940_GUIDE.md`](./patches/OPENMINION_PR_940_GUIDE.md)), synced to `8109305` (**Open · Awaiting CI & Merge**), implementing `@wireindevice`'s interactive process-owned `cp936`/`cp1252` TTY boundary (covering `parse_args`, bare `_run_no_handler`, handlers, and error exits) + lossless `ensure_ascii=True` JSON fallback on standard `io.TextIOWrapper` streams while intentionally keeping piped streams strict (`8 passed`, `git apply --check` clean on `d7e39f1`).
- **Actionable Upstream Findings** (documented in `WHAT_WE_LEARNED.md`):
  1. `BUG-INDENT-STRIP-0125` ([`OpenMinion/openminion#1006`](https://github.com/OpenMinion/openminion/issues/1006), **Open · Confirmed by `@wireindevice` as content corruption; bounded one-line proposal supported, awaiting Dec 9 UTC scope-hold checkpoint**): `_sanitize_visible_assistant_text()` (`message_payloads.py:93`) strips leading indentation on primary assistant text replies across OpenAI, OpenRouter, and Ollama providers.
  2. `FINDING-WIN32-ONESHOT-DAEMON`: Proved `APIRuntime.close()` closes `artifact/index.db` cleanly; Windows `WinError 32` comes from `openminion --no-interactive run` leaving daemon `openminiond` alive unless `--runtime-source inproc` is passed.
  3. `OBS-LLM-CALL-AMPLIFICATION` (`8` completions / `27.3s hybrid`, `29.0s native`) & intermittent `[act] closure judgment unavailable` prose replies.
  4. Reproduced `#949` (`subagent()` drops `parent.agent_id`).

---

## 2. Two-Minute Storyboard Demo Script (1–5 min requirement)

Record at 1080p or 720p (`demo.mp4` or unlisted YouTube/Loom). **NEVER open `.env` on camera.** Show what you **prove**, not raw installs or scrolling walls of JSON.

### 0:00 – 0:15 | Hook & Thesis
- Frame: Terminal + Web Studio side by side.
- Talking point: *"Most agent demos stop at code generation. MinionForge closes the loop on OpenMinion 0.1.25: Author -> Static AST Pre-Check -> Pre-Write Human Approval -> Deterministic Test Harness -> Real Subagent Verifier -> Fresh Live APIRuntime Activation."*

### 0:15 – 0:35 | Pipeline & Security Separation
- Show top 5-stage SVG in Studio (`http://127.0.0.1:8765`, launched via `.\.venv\Scripts\python.exe -m minion_forge ui`).
- Point out: LLM test bodies are **never auto-executed** (`llm_suggested_tests.py.txt`), only MinionForge's deterministic harness runs after human `ALLOW`.

### 0:35 – 1:10 | Self-Healing + Computed p95 Evidence (`forge-0e09bf989e`)
- In **Tab 1 & Tab 2**, select `forge-0e09bf989e [live · llm_dynamic]` (`replay` in terminal too if helpful):
  - Show Attempt #1 failing with `NameError: name 'math' is not defined` -> Attempt #2 self-healing + `4 passed in 2.08s` (covering manifest, smoke, `[] -> no_data`, and `[120.0] -> 120.0`).
  - Show `cortensor_node_health.py` handling empty `[]` safely, sorting `latencies: list[float]`, and computing `p95_ms`, with Stage 3 live activation returning `{"status": "healthy", "p95_ms": 520.0, "sample_count": 4}` and manifest `"verified": true`.

### 1:10 – 1:25 | Interactive Approval & Zero-Residue Deny (15s)
- Run offline `echo --interactive-approve` answering `n` (`"n" | .\.venv\Scripts\python.exe -m minion_forge forge --mode echo --interactive-approve --goal "demo deny"`) and show zero plugin bundle written on disk, then point to Stage 1 `ALLOW` (attempts 1 & 2) + Stage 2 real LLM `DENY` on `probe_permission_boundary` in `forge-0e09bf989e`.

### 1:25 – 1:50 | Stage 2 Verifier, Bundle Export & Live Cortensor Telemetry (`cortensor-probe`, 25s)
- In **Tab 2 / JSON**, show `tool_audit`: `check_plugin_safety`, `validate_plugin_manifest`, and `run_plugin_tests` (`4 passed in 1.99s`) executed inside `subagent()` + `Handoff`, not copied from Stage 1, then run `minion-forge export --run-id forge-0e09bf989e --out .\exported_plugins` (or click **`Download bundle (.zip)`**) for clean `OPENMINION_PLUGIN_PATHS` portability.
- Run `.\.venv\Scripts\python.exe -m minion_forge cortensor-probe --from-snapshot runs/cortensor_live_probe.json` (~5–6s offline replay; or `--samples 4 --save` ~10–15s live): show the forged `cortensor_node_health` plugin running in a fresh `APIRuntime` on `4-sample client-side gateway HTTP RTT` (`degraded`, `p95_ms: 3649.09`) alongside separate host-layer findings from `api.cortensor.app` (`incident`, `oss-120b no_pinned_capacity`, **public read-only Cortensor production telemetry; no Portal inference key used**).

### 1:50 – 2:00 | 10/10 Audit, Automated Suite & Upstream Contributions (`#984` & `#1006`)
- Run `.\.venv\Scripts\python.exe -m pytest -v` (`20 passed`) and `.\.venv\Scripts\python.exe -m minion_forge audit` (`10/10 PASS`, `5` findings), then briefly click **Tab 4 — Upstream Contributions (#984 & #1006)** (`8 passed`, `8109305` `git apply --check` clean).

---

## 3. GitHub & Hackathon Submission Steps (Safe `git archive` Flow)

1. **Repo 1 (`chenhan007212/minion-forge`)**: Keep `https://github.com/chenhan007212/minion-forge` synced (`git status` confirms `.env`, `.venv/`, and `runs/forge-*.json` are untracked).
2. **PR 1 (`cortensor/community-projects`) — NEVER use `cp -r` (which risks copying `.env`/`.venv`!)**:
   - Fork `https://github.com/cortensor/community-projects` on GitHub.
   - Follow its branch flow: create developer branch `dev-chenhan007212` from `main`, create a feature branch, export **tracked files only** via `git archive` (run from inside your local `minion-forge` repository directory), merge back into `dev-chenhan007212`, and open the PR from `dev-chenhan007212` -> `cortensor/community-projects:main`:
     ```powershell
     $FORK_DIR = (Resolve-Path "..\community-projects").Path
     $ZIP_PATH = Join-Path $FORK_DIR "apps\minion-forge.zip"
     Remove-Item -Recurse -Force -ErrorAction SilentlyContinue "$FORK_DIR\apps\minion-forge"
     New-Item -ItemType Directory -Force -Path "$FORK_DIR\apps\minion-forge" | Out-Null
     git archive --format=zip -o $ZIP_PATH HEAD
     Expand-Archive -Path $ZIP_PATH -DestinationPath "$FORK_DIR\apps\minion-forge" -Force
     Remove-Item $ZIP_PATH
     ```
   - Keep `apps/minion-forge/PROJECTS.yml` and `apps/minion-forge/LICENSE.md` matching the `apps/hello-world-bot/` template inside `cortensor/community-projects` (`main` currently has no root `PROJECTS.yml`); verify `.env` is absent with `git status --short`, and ask maintainers in the PR description whether a root `PROJECTS.yml` entry is needed before adding one.
   - Suggested PR title: `[Hackathon #5] feat(apps): add minion-forge (v0.3.1, MIT, openminion==0.1.25)`
3. **Upstream OpenMinion Contributions (`#984` & `#1006`)**:
   - [`OpenMinion/openminion#984`](https://github.com/OpenMinion/openminion/pull/984) (`Refs #940`, branch `fix/windows-console-encoding-940` at `8109305` targeting `dev`) — **Open · Awaiting CI & Merge** ([`patches/OPENMINION_PR_940_GUIDE.md`](./patches/OPENMINION_PR_940_GUIDE.md)).
   - [`OpenMinion/openminion#1006`](https://github.com/OpenMinion/openminion/issues/1006) (`BUG-INDENT-STRIP-0125`) — **Open · Confirmed by `@wireindevice` as content corruption; bounded one-line proposal supported, awaiting Dec 9 UTC scope-hold checkpoint**.
4. **DoraHacks Form (`https://dorahacks.io/hackathon/2418/detail`)**: Submit project link, PR links, 2-minute demo video link, and your **OKX Web3 EVM `0x...` wallet address** (never a CEX deposit address).
