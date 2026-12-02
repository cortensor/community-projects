# OpenMinion 0.1.24 Building-Block Findings & Improvement Feedback

> Environment: **Windows 11 (`win32`)**, **Python 3.14.4**, **`openminion==0.1.24`**, `pytest==9.2.0`
> Tested on: **2026-12-02** while building and running `cortensor-evidence-brief`

## Summary of What Worked Well

1. **Zero-friction Python 3.14.4 wheel install on Windows**: `pip install openminion` resolved cleanly with prebuilt wheels for `pydantic-core`, `cryptography`, `SQLAlchemy`, `Pillow`, and `psutil` — no C compiler required.
2. **Clean public root API (`openminion`)**: Root exports (`APIRuntime`, `Agent`, `tool`, `subagent`, `Handoff`, `ProviderError`, `AgentOutputValidationError`, `TurnTimeoutError`) match `API_COMPATIBILITY.md` accurately.
3. **First-class Cortensor & Echo providers out of the box**: `openminion config init` ships with both an offline `echo` provider (great for deterministic CI/smoke tests) and a complete `cortensor` provider block (including `precommit_timeout_seconds`, `session_pool`, `privacy_level`, and `tool_call_strategy: "hybrid"`).
4. **Inspectable `@tool` decoration**: Decorated functions retain `callable(fn) == True` while attaching `tool_args_model`, `tool_decl`, and `tool_family_spec`, making dual-mode testing (direct deterministic execution + agent tool-calling) clean and ergonomic.

---

## Actionable Findings & Edge Cases

### Finding 1 — False-positive `world-writable` security warnings on Windows NTFS in `openminion doctor`
* **Observed**: Running `openminion doctor` immediately after `openminion config init` reports 3 `WARN` checks:
  * `security.filesystem.config_permissions`: `Path is world-writable: ...\.openminion\agents.json`
  * `security.filesystem.storage_permissions`: `Path is world-writable: ...\.openminion\state`
  * `security.filesystem.memory_permissions`: `Path is world-writable: ...\.openminion\memory`
  * Remediation text suggests Unix `chmod 750 on dirs, 640 on files`.
* **Root cause**: On Windows, `os.stat(path).st_mode` synthesizes `0o666`/`0o777` mode bits regardless of NTFS ACLs.
* **Suggested fix**: On `sys.platform == "win32"`, either inspect NTFS ACLs (`icacls` / Win32 security descriptors) or downgrade/annotate the check as `INFO (POSIX mode bits unavailable on Windows)` with an `icacls` remediation example instead of Unix `chmod`.

### Finding 2 — Missing bootstrap hint when `.openminion/agents.json` does not exist yet
* **Observed**: Running `openminion doctor` or `APIRuntime.from_config_path(None)` in a fresh repository exits with:
  `ConfigManagerError: config file not found: <cwd>\.openminion\agents.json`
* **Impact**: New SDK users copying `examples/sdk/application_runtime.py` hit a bare path error without knowing the one-line fix.
* **Suggested fix**: Include `Hint: run 'openminion config init --provider echo' (or '--provider cortensor') to create a starter config.` directly in the error message.

### Finding 3 — `openminion doctor` interleaves raw Alembic/SQLite migration INFO logs with structured diagnostic output
* **Observed**: On first run, `openminion doctor` emits ~30 lines of SQLite/Alembic migration and `openminion.lifecycle` JSON INFO logs before the human-readable `[OK]`/`[WARN]` checklist. Under PowerShell, stderr log output can also trigger `NativeCommandError` even when `doctor` succeeds (`fail=0`).
* **Suggested fix**: Route bootstrap migration logs to a file or suppress them behind `--verbose`, and consider adding a `--json` flag to `openminion doctor` for clean CI/automation consumption.

### Finding 4 — Non-ASCII tool outputs on Windows legacy codepages (GBK/cp936)
* **Observed**: When a `@tool` returns UTF-8 JSON containing accented Latin characters (e.g., Brazilian Portuguese `"Variação mensal"` from IBGE SIDRA API), printing tool output on Windows consoles defaulting to `cp936`/`cp1252` raises `UnicodeEncodeError`.
* **Suggested fix**: OpenMinion's CLI console bootstrap should ensure UTF-8 safe output (e.g., `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` or `rich.Console` fallback) when displaying tool results and structured outputs on Windows.

### Finding 5 — `identity.bundle` warning after fresh `openminion config init`
* **Observed**: A clean `openminion config init` immediately triggers `[WARN] identity.bundle: Identity profile is missing in IdentityCtl for agent 'openminion'.`
* **Suggested fix**: Either create a minimal default identity profile during `config init` or treat an unconfigured identity profile as `INFO` rather than `WARN` for local/echo developer setups.
