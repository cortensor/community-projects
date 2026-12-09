# What We Learned — OpenMinion `0.1.25` Windows 11 Engineering Audit

All findings below were directly observed and reproduced on **Windows 11 (`win32`)**, **Python `3.13.12`**, a non-ASCII user home directory (`C:\Users\<USER>\`), and **`openminion==0.1.25`** while building **MinionForge** for **Cortensor Hackathon #5**.

---

## 1. High-Severity Bug: `_sanitize_visible_assistant_text()` Strips Leading Indentation on Primary Assistant Text

- **Components**:
  - `src/openminion/modules/llm/providers/message_payloads.py:93` (`_sanitize_visible_assistant_text`, wired at `:210` for OpenAI-compatible assistant message text normalization)
  - `src/openminion/modules/llm/providers/ollama/adapter.py:307` (Ollama assistant reply normalization)
  - *(Note: Structured function/tool-call JSON arguments are parsed separately and are unaffected.)*
- **Automated Audit Check**: `BUG-INDENT-STRIP-0125` in [`runs/audit_report.json`](./runs/audit_report.json) (`indentation_preserved: false`)
- **Reproduction**:
  ```python
  from openminion.modules.llm.providers.message_payloads import _sanitize_visible_assistant_text

  assert _sanitize_visible_assistant_text("def f():\n    return 1") == "def f():\nreturn 1"
  ```
- **Root Cause**: Line 93 of `message_payloads.py` executes:
  ```python
  sanitized = re.sub(r"\n[ \t]+", "\n", sanitized)
  ```
  Primary visible assistant replies from OpenAI-compatible and Ollama providers pass through `_sanitize_visible_assistant_text()`. Stripping leading horizontal whitespace after every `\n` destroys indentation inside Markdown fenced Python, YAML, JSON, and shell blocks, causing immediate `SyntaxError: expected an indented block` when agent-authored code is parsed or saved.
- **Proposed Upstream Fix**: Preserve leading spaces inside code blocks (or remove line 93 so only `<think>...</think>` blocks, trailing line whitespace `r"[ \t]+\n"`, and 3+ blank lines `r"\n{3,}"` are cleaned).
- **MinionForge Workaround**: [`workflow.py`](./src/minion_forge/workflow.py) wraps Stage 1A dynamic code authoring inside `_preserve_code_indentation_workaround()` (serialized with `_INDENT_PATCH_LOCK` and safely restoring the original function in `finally`).

---

## 2. Corrected Root Cause for Windows `WinError 32` on `artifact/index.db`: One-Shot CLI Spawns Lingering `openminiond`

- **Component**: CLI one-shot execution (`openminion --no-interactive run`) & runtime daemon lifecycle
- **Automated Audit Check**: `FINDING-WIN32-ONESHOT-DAEMON` in [`runs/audit_report.json`](./runs/audit_report.json)
- **What We Verified**:
  - Instrumented lifecycle testing proved `APIRuntime.close()` closes `artifact/index.db` cleanly.
  - Instead, running `openminion --home-root ... --data-root ... --no-interactive run ...` without `--runtime-source inproc` defaults to `process_mode="daemon"` (`daemon_auto_start=True`), which spawns a persistent background `openminiond` (`state/openminiond.pid`) holding locks on `data_root/artifact/index.db` after the CLI returns.
  - On Windows, removing that temporary `data_root` afterward fails with `PermissionError: [WinError 32]`.
- **Workaround & Upstream Recommendation**: Pass `--runtime-source inproc` for isolated one-shot CLI runs/tests (`audit_building_blocks.py` does this in Block 10), or auto-stop a freshly spawned `openminiond` on `--no-interactive run` exit when using ephemeral roots.

---

## 3. Upstream PR Mitigation Ready for `OpenMinion/openminion#940` (Windows `cp936` / `cp1252` Console Crash)

- **Tracked Issue**: [`OpenMinion/openminion#940`](https://github.com/OpenMinion/openminion/issues/940)
- **Stock `0.1.25` Piped Repro (`runs/audit_report.json` Block 10)**: Running `openminion --no-interactive run --runtime-source inproc "echo test 🚀"` with `PYTHONUTF8` and `PYTHONIOENCODING` unset on Windows `cp936`/`gbk` fails with `rc=1`:
  ```text
  openminion: internal error: UnicodeEncodeError: 'gbk' codec can't encode character '\U0001f680' in position 19: illegal multibyte sequence (rerun with --verbosity verbose for a traceback)
  ```
- **Targeted Mitigation Scope (`patches/openminion_pr_940.patch`)**:
  - Guide: [`patches/OPENMINION_PR_940_GUIDE.md`](./patches/OPENMINION_PR_940_GUIDE.md)
  - Following `@wireindevice`'s triage guidance, PR `#940` implements a **partial mitigation** rather than loosening non-TTY streams globally:
    - Process-owned interactive non-UTF-8 TTY (`owns_process=True`, `isatty()==True`, `machine_output=False`, no explicit `PYTHONIOENCODING`/`PYTHONUTF8=1`) uses temporary `errors="replace"` across `parser.parse_args(argv)`, `_run_no_handler`, and normal handler/error exits (`main.py`), degrades gracefully if `.reconfigure` is absent or raises `AttributeError`, and restores `"strict"` in `finally` (`PYTHONUTF8=0` keeps the boundary active).
    - `--json` / `--jsonl` outputs (including `--jsonl` error exits) check `target.encoding` in memory before writing and fall back cleanly to `ensure_ascii=True` (`json_output.py`), preventing partial-write corruption on standard `io.TextIOWrapper` streams (custom stream implementations that write mid-flush are not covered).
    - Redirected/piped non-TTY streams (`isatty()==False`), embedded `owns_process=False` calls, and explicit operator encoding settings intentionally remain **strict**.
  - Verified with **7 unit + subprocess tests** in `test_terminal_output_encoding.py` + `1` CLI signature contract test = **`8 passed`** (`git apply --check` exit `0`).

---

## 4. Latency & Token Amplification: 8 LLM Calls (~27–29s) for a Single Tool-Calling Turn

- **Component**: Adaptive brain loop / context & closure pipeline
- **Measured Observation** (`runs/audit_report.json` Block 2, `glm-4-flash`):
  - Prompt `"Compute 14 + 28 using probe_sum."` with 1 `@tool`:
    - `tool_call_strategy="hybrid"`: **`llm_calls=8`**, `tool_calls=1`, `tool_errors=0`, `input_tokens=15,676`, `output_tokens=358`, `duration_ms=26,507`, `wall_ms=27,323` (`27.3s`) -> `"default: 42"`.
    - `tool_call_strategy="native"`: **`llm_calls=8`**, `tool_calls=2`, `tool_errors=1`, `input_tokens=18,056`, `output_tokens=303`, `duration_ms=28,398`, `wall_ms=29,026` (`29.0s`) -> `"default: 42"`.
- **Why It Matters for Cortensor**: Decentralized inference routers carry higher per-call round-trip latency than centralized APIs. Expanding a single-tool turn into 8 sequential LLM completions multiplies end-to-end latency and token usage.
- **Recommendation**: Add an opt-in `fast_oneshot` / `minimal_planning` profile for single-tool builder and verification steps.

---

## 5. Intermittent `[act] closure judgment unavailable` on OpenAI-Compatible Providers

- **Component**: Tool-calling & act closure judge (`openminion/modules/llm/providers` & `brain/loop`)
- **Observed Behavior**: After executing an approved single tool (`tool_calls=1, tool_errors=0`) under `"hybrid"` or `"native"`, the closure judge intermittently terminates the final assistant prose reply with:
  `default: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.`
- **Mitigation**: MinionForge verifies `approval_events`, `tool_audit_sink`, and on-disk bundle/verification results independently rather than trusting author prose alone, and exposes `author_turn_closure` + `verification_note` explicitly at the top level of every trace JSON.

---

## 6. `task_entry.py` Sidecar (`task_update`) Friction with Fast OpenAI-Compatible Models

- **Component**: `openminion/modules/brain/loop/context/task_entry.py` & `task_context.py`
- **Observed Behavior**: Injecting `task_update` schemas causes smaller models like `glm-4-flash` to intermittently emit incomplete `task_update` arguments (`ValueError`), which binds `resolved_task_context` on that `thread_id` and disrupts retries.
- **MinionForge Solution**: Each dynamic authoring attempt runs with `tools=[]` on a fresh `session_id`, paired with focused single-tool sessions in Stage 1B and Stage 2.

---

## 7. Reproduced Upstream Issue `#949`: `subagent()` Drops `parent.agent_id`

- **Component**: `openminion/api/handoff.py` (`subagent()`)
- **Verified in `0.1.25`** (`runs/audit_report.json` Block 9): Parent `agent_id="builder"` drops to `child.agent_id=None`, routing child turns to `"default"` (`"default: verify child run"`). Documented as reproduced (issue `#949` already had an active upstream claimant).

---

## 8. Local Manifest Plugin `plugin.<id>.*` Namespace & `REGISTRAR` Contract

- Manifests require `<alias>.manifest.json` + `<alias>.py`, `contract_version: "1"`, `trust_tier: "local-dev"`, and `provenance.source: "local-path"`.
- Tools must use `@tool` at module top level named `plugin.<plugin_id>.*`, bound via `REGISTRAR = build_registrar(<fn>.tool_family_spec(module_id="<plugin_id>", ...))` (`safety.py` checks this statically; Stage 3 proves live loading inside `APIRuntime`).
