# OpenMinion 0.1.25 SDK Field Report (Bugs & Rough Edges)

All findings below were directly observed while building and running **EnvLock Minion** against `openminion==0.1.25` (Python 3.12.16, Linux x86_64, Ollama `0.40.21`).

---

## Finding 1 — `@tool(min_scope=...)` Does Not Validate Invalid Scope Strings Until Deep Runtime Execution (Bug)

- **Observed:** Decorating a tool with `@tool(min_scope="WORKSPACE_WRITE", dangerous=True)` succeeds silently at import time, succeeds during `Agent(...)` initialization, triggers `approval_callback(...)`, and only fails **after** the user approves the tool call with:
  ```text
  openminion: State machine error: RUNTIME_ERROR: 'WORKSPACE_WRITE'
  ```
- **Root cause:** `openminion.modules.tool.registry.Scope` only permits `Literal["READ_ONLY", "WRITE_SAFE", "POWER_USER", "UI_AUTOMATION"]`, but `@tool(...)` does not validate `min_scope` against the allowed set when decorating.
- **Suggested fix:** Raise `ValueError(f"Invalid min_scope={min_scope!r}; expected one of ...")` inside `@tool(...)` at decoration time so developers get immediate fail-fast feedback.

---

## Finding 2 — `openminion setup --json` Fails Unless `--list-providers` Is Also Passed (CLI Rough Edge)

- **Observed:** `openminion setup --help` documents `--json` as `"Print machine-readable output"` without mentioning any dependency on `--list-providers`. Running:
  ```bash
  openminion setup --provider ollama --model qwen2.5:0.5b --no-chat --json
  ```
  exits with:
  ```text
  Setup failed: --json requires --list-providers.
  ```
- **Suggested fix:** Either support `--json` output for non-interactive `--no-chat` setup (very useful in CI/automation) or update the `--json` help string to explicitly say it applies only to `--list-providers`.

---

## Finding 3 — `openminion doctor --check-turn --json` Emits 45+ `INFO` Log Lines Before JSON (CLI Rough Edge)

- **Observed:** Running `openminion doctor --check-turn --json` emits ~45 `INFO openminion.modules.tool.bootstrap` and `alembic.runtime` lines before the JSON document, breaking `openminion doctor --check-turn --json | jq .` pipelines unless stderr/logging is suppressed.
- **Suggested fix:** Silence or route bootstrap `INFO` logs to stderr (or `WARNING` level) whenever `--json` is passed.

---

## Finding 4 — Small Local Models (`qwen2.5:0.5b`) Trigger Internal Freshness Guard on Non-Date Prompts

- **Observed:** When running `Agent(..., forced_tools=["scan_env_hygiene"])` against Ollama `qwen2.5:0.5b`, OpenMinion returned:
  ```text
  openminion: I couldn't provide a grounded current general answer because Missing exact-date evidence for an exact-date freshness answer..
  ```
  Switching to `qwen2.5:1.5b` resolved tool-calling reliability and produced clean, grounded summaries.
- **Suggested fix:** Document a minimum recommended local model tier (e.g., `>=1.5B` with native tool-calling) for `forced_tools` + `approval_callback` workflows, and avoid triggering the exact-date freshness guard on local filesystem audit prompts.

---

## Finding 5 — `approval_callback` Receives Empty `args: {}` When Model Omits Optional/Required Kwargs on Deny Turn

- **Observed:** In `docs/evidence/2026-12-10-dryrun-evidence.json`, `approval_callback` was invoked with `tool_name="apply_env_remediation"` and `args={}` before argument validation rejected the missing `repo_path`.
- **Suggested fix:** Validate required tool arguments against the JSON schema **before** invoking `approval_callback` so human/programmatic approvers always see the complete, valid arguments they are approving.
