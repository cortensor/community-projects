# Upstream PR Guide — `OpenMinion/openminion#940` (PR `#984`)

## Recommended PR Title
`fix(cli): bound non-UTF-8 TTY errors and ASCII JSON fallback`

*(Submitted as [OpenMinion/openminion#984](https://github.com/OpenMinion/openminion/pull/984) targeting `dev`, Refs #940. Follows `@wireindevice`'s triage and review feedback: strict preflight JSON representability with a single write, centralized `EnvironmentConfig` env checks, and strict preservation for redirected pipes, embedded calls, and explicit operator encoding settings.)*

## Summary of Changes (`patches/openminion_pr_940.patch`)

1. **Process-owned interactive TTY boundary (`src/openminion/cli/main.py`)**:
   - Reads `PYTHONIOENCODING` and `PYTHONUTF8` through the existing `EnvironmentConfig.from_sources()` boundary (zero direct `os.environ.get()` calls; passes `env_config_centralization` and `direct_env_calls`).
   - Pre-scans argv before `"--"` via `_argv_requests_machine_output()` and wraps `parser.parse_args(argv)`, `--add-dir` validation, bare `_run_no_handler`, handler dispatch, and CLI error exits inside `_process_terminal_output_boundary(owns_process=..., machine_output=..., env_config=...)`.
   - Temporarily sets `errors="replace"` on `stdout`/`stderr` only when `owns_process=True`, `machine_output=False`, no explicit operator encoding is configured (`PYTHONUTF8=0` still keeps the TTY boundary active), `stream.isatty()` is `True`, `encoding` is non-UTF-8 (excluding `utf-*` and `utf8` aliases), and `errors == "strict"`. Restores `"strict"` in `finally`.
   - Updates `_unexpected_error_exit` so `--jsonl` failures emit valid single-line JSON.
2. **Strict preflight single-write ASCII JSON fallback (`src/openminion/cli/presentation/json_output.py`)**:
   - In `print_json_payload`, tests `line.encode(target_encoding, errors="strict")` strictly in memory before the single `target.write(line)` call, independent of any lossy stream policy (`replace`/`ignore`).
   - On `(UnicodeEncodeError, LookupError)`, re-renders with `ensure_ascii=True` before writing; removes any catch-and-write-again retry branch so a partial prefix write never appends a second JSON document.
3. **Changelog & Focused Tests (`CHANGELOG.md`, `tests/cli/test_terminal_output_encoding.py`)**:
   - Adds an `Unreleased` changelog bullet (`Refs #940`) while preserving all existing notes.
   - Adds **7 unit + subprocess tests** (+1 existing CLI contract test = **`8 passed`**) covering: `cp936`/`cp1252` TTY replacement & restoration, strict non-TTY pipes and `owns_process=False` embedded calls, mixed TTY/pipe streams, `PYTHONIOENCODING` / `PYTHONUTF8=1` / `PYTHONUTF8=0`, `parse_args`/bare-interactive/error-exit/`--jsonl` paths, missing/`AttributeError` `.reconfigure`, lossless `cp936` JSON equality across `strict`/`replace`/`ignore` plus UTF-8 neighbors, single-write non-concatenation on partial-prefix failure streams, and a real `subprocess` `python -m openminion --no-interactive version --json` check.

## Scope & Non-Goals Matrix

| Scenario | Behavior | Reason |
| --- | --- | --- |
| Process-owned interactive `cp936` / `cp1252` TTY (`main(..., owns_process=True)`) | Protected (`errors="replace"` during CLI turn, restored to `"strict"`) | Prevents crashes on console symbols/emoji without mutating persisted data |
| `--json` / `--jsonl` output (including `--jsonl` internal error) | Lossless `ensure_ascii=True` JSON fallback | Preserves valid machine-readable RFC 8259 output without partial writes |
| Non-TTY redirected/piped stream (`isatty() == False`) | **Stays strict** (raises `UnicodeEncodeError` if unencodable) | Intentional non-goal per maintainer triage; set `PYTHONUTF8=1` for UTF-8 pipes |
| Embedded caller (`main(..., owns_process=False)`) | **Stays strict** | Avoids mutating host process stdio |
| Explicit `PYTHONIOENCODING` or `PYTHONUTF8=1` | **Stays strict** | Respects operator configuration (`PYTHONUTF8=0` still enables TTY boundary) |

## How to Submit the PR
1. Fork `https://github.com/OpenMinion/openminion` on GitHub (uncheck *"Copy the `main` branch only"* so `dev` is also copied to your fork; target base branch is **`dev`**, verified across active upstream PRs).
2. Push local branch `fix/windows-console-encoding-940` (rebased onto `origin/dev` `d7e39f1` at `8109305`, preserving all existing changelog notes with zero code diff vs `@wireindevice`-reviewed `34f848c`) from `../openminion-upstream` to your fork:
   ```powershell
   cd C:\Users\<USER>\.gemini\antigravity\scratch\cortensor-hackathon-5\openminion-upstream
   git remote add fork https://github.com/chenhan007212/openminion.git
   git push -u fork fix/windows-console-encoding-940
   ```
3. Submitted as [`OpenMinion/openminion#984`](https://github.com/OpenMinion/openminion/pull/984) targeting **`base: dev`** <- **`compare: chenhan007212:fix/windows-console-encoding-940`** (**Status: Open · Awaiting CI & Merge**). Include the **Scope & Non-Goals** table above alongside local verification (`8 passed` on `8109305` and full `make lint`/18-check hosted CI pass on pre-rebase `34f848c`).
