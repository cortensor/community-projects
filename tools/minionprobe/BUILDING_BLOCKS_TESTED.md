# Building blocks tested

**Environment** · macOS arm64, CPython 3.13.5, PyPI `openminion==0.1.27`. Reproduce with the [quickstart](README.md). Only the offline suite replaces inference with a local HTTP server. The SDK runtime, tool registration, policy callbacks, SQLite state and file operations run locally.

| Component | What we verified | Boundary or failure |
|---|---|---|
| `APIRuntime.from_config_path` | Embedded runtime in a private temporary home, closed after each command | Startup registers built-ins even for short tool lists |
| `Agent` + `@tool` | Bound read tools inspected the fixture without prompting | Four expected codes must match the static report |
| `output_type` | Pydantic validation succeeded on mock and DeepSeek | A verdict must match the local status and finding codes. Static fallback is labeled |
| `ActionPolicy` | A denied write left the target unchanged. An approved write produced a matching backup and a healthy static re-check | Unknown config modes can silently select auto ([#1189](https://github.com/openminion/openminion/issues/1189)) |
| SQLite + `resume=True` | A second turn recalled the token with matching session and thread IDs | Same runtime only. State is removed on exit |
| `run_stream` | JSONL records selected phase fields and approval outcomes | An invalid internal closure judgment can stop a turn after tool execution |
| OpenAI adapter | Local HTTP tool calls, Unicode input and `ProviderError` containing HTTP 500 | The mock accepts JSON and SSE. It cannot establish live model reliability |
| Python 3.14.3 | Isolated decorator repro raised the expected `NameError` ([#1188](https://github.com/openminion/openminion/issues/1188)) | Only this repro was verified on 3.14 |

## DeepSeek verification

A fresh copy of the synthetic project ran against `deepseek-flash` via `https://api.deepseek.com/v1` on 2026-12-15 UTC. We used the OpenAI adapter and a 150-second turn budget. The patch commands ran through a real PTY with scripted keystrokes. These are command wall times including startup, shutdown and machine load, not API benchmarks. The recording condenses waits.

| Command | Seconds | Exit | Evidence |
|---|---:|---:|---|
| `version` | 4.819 | 0 | Python 3.13.5, OpenMinion 0.1.27 |
| `diagnose` | 72.573 | 0 | Agent verdict BROKEN, all four expected codes, one SQLite snapshot passed, no retry or fallback |
| `patch` → n | 142.220 | 5 | SHA-256 prefix stayed `62c37121ff9b` |
| `patch` → y | 64.386 | 0 | Backup matched the original. New prefix `4b37f622db41`. Static re-check HEALTHY |
| `regress suites/live_model_regression.yaml` | 98.460 | 0 | **4/4** live cases passed in 41.984 s of suite time |
| `demo --live` | 189.453 | 0 | Separate fresh fixture, verified denial and repair, no static fallback, **4/4** in 32.645 s of suite time |

The read-only case took 15.013 s. Session resume took 8.731 s across two turns with the same session and thread. Denial took 5.315 s and approval took 12.885 s. The regression runner checked absence and exact file contents respectively. The patch refusal and the separate demo overlapped with local rendering.

### What changed under live inference

- We observed closure failures even after both read tools succeeded. The pinned adapter recursively decodes JSON-looking strings inside `submit_output`, while the SDK's closure schema expects `final_answer` as text. Our DeepSeek adapter serializes that field back to text without changing the judgment. It uses [non-thinking mode](https://api-docs.deepseek.com/guides/thinking_mode) because the SDK does not replay DeepSeek reasoning history across tool turns. The integration relies on 0.1.27 internals.
- If both read tools ran but the verdict does not validate, a separate model turn can retry synthesis once with checked evidence and no tools. A failed retry is labeled Static Fallback. Neither recorded diagnosis required a retry. Writes never retry.
- An early run scored 3/4 when the denial case missed the approval callback. Both gates now request the same neutral filename in separate temporary directories. Assertions still require a decision, no file after denial, and exact bytes after approval.

## Offline and compatibility evidence

- `pytest -v` on 3.13.5 yielded 31 passed, 1 skipped. `minionprobe demo --mock` passed seven scenarios. The fixture contains a fake inline key and one synthetic database.
- `tests/test_safety.py` covers path drift, replay, closed WAL snapshots, fallback labeling, unknown YAML fields, environment precedence and non-interactive refusal.
- Ollama and Cortensor are configuration paths only. The inspector compares Cortensor's resolved precommit budget with the SDK's completion headroom.
- **Upstream** · [Reproduction commands and fix validation](BUG_REPORTS_AND_FIXES.md). [Product feedback](WHAT_WE_LEARNED.md).

<details>
<summary>Earlier embedded SDK observations</summary>

A separate echo smoke run on a fresh home produced 17 SQLite files after the first turn, including both `memory/memory.db` and `state/brain/memory.db`. Logs showed both sets of migrations. During a multi-tool experiment the SDK emitted `brain.closure_gate.started` and then reported `closure judgment unavailable`. We check filesystem postconditions independently because a failed turn can already have written data.

</details>
