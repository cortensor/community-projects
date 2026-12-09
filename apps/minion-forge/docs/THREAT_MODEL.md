# MinionForge Threat Model & Security Boundaries (`v0.3.1`)

MinionForge is engineered to reduce **accidental RCE during automated verification** (not an adversarial security boundary), **secret exfiltration via generated tests**, **unapproved disk writes**, and **localhost CSRF**, while staying honest about what Python AST static analysis can and cannot enforce without OS virtualization.

---

## 1. Security Controls Implemented (In-Scope)

1. **Non-Execution of LLM-Authored `test_code` (`tools.py`, `workflow.py`)**
   - In `live` mode (`trusted_blueprint_tests=False`), LLM-authored tests are **never executed** by `pytest`.
   - They are linted in memory for review hygiene, written solely as non-executable `llm_suggested_tests.py.txt`, and replaced in `test_<slug>.py` by MinionForge's deterministic `# MINIONFORGE_TRUSTED_TEST_HARNESS` contract harness (covering manifest/checksum discovery, tool invocation for positional-only/positional/keyword-only/async tools, numeric `p95`/`latency` metric keys, empty-list `[] -> no_data`, and single-element `[120.0] -> 120.0`).
   - `run_plugin_tests_impl` refuses any `test_*.py` missing `# MINIONFORGE_TRUSTED_TEST_HARNESS` unless explicitly overridden (`allow_untrusted_tests=False`, `returncode=-2`).
2. **Pre-Write Stage 1B Approval Gate (`workflow.py`, `cli.py`)**
   - Candidate code stays in memory during Stage 1A static AST pre-checks.
   - Disk writes and `pytest` execute **only after** `approval_callback` returns `ALLOW`.
   - Rejections (`DENY`) or `stdin` `EOF` (`approval_cancelled_eof`, CLI exit code `2`) halt before writing any plugin bundle, running `pytest`, invoking Stage 2, or loading Stage 3.
3. **Best-Effort Static AST Allowlist (`safety.py`)**
   - Checks both plugin and test sources against strict import allowlists (`ALLOWED_PLUGIN_IMPORT_ROOTS`, `ALLOWED_PLUGIN_EXACT_FROM` — e.g., `typing` without `get_type_hints`, no `asyncio` imports allowed in generated plugins while pure `async def` tools remain supported, and no `pytest` import in generated tests).
   - Blocks dunder identifiers/subscripts/attributes (allowing `__file__` only in `PLUGIN_ROOT` test expressions), blocks coroutine/generator/frame/code introspection attributes (`cr_frame`, `gi_frame`, `ag_frame`, `f_builtins`, `f_globals`, `tb_frame`, `co_code`, etc.), blocks re-exported stdlib module leaks (`statistics.sys`, `collections._sys`, `dataclasses.inspect`, `json.codecs`, and private `_`-prefixed `from` imports), blocks `.format` / `.format_map` format-string traversal while permitting standard f-strings, blocks filesystem read/write methods, blocks test fixtures, enforces `@tool` placement at module top level in `plugin.<slug>.*`, and rejects top-level arbitrary calls on import.
4. **Stripped-Env & Timeout-Bounded Verification (`tools.py`)**
   - `pytest` runs via `_build_sanitized_subprocess_env()` with API keys (`ZHIPU_API_KEY`, `OPENAI_API_KEY`, `CORTENSOR_API_KEY`, etc.) omitted and `TimeoutExpired` handled cleanly.
   - Stage 3 async smoke execution enforces `asyncio.wait_for(..., timeout=15.0)` and converts `TimeoutError` into a structured `activation_failed` outcome instead of an unhandled crash.
5. **Secret & Local Path Scrubbing (`config.py`, `workflow.py`)**
   - `_sanitize_preview_text` and trace serialization invoke `redact_secrets()` and longest-prefix `redact_paths()` **before** truncation, preventing partial local workspace path fragments or token leakage in saved traces.
6. **Web Studio Hardening (`ui/server.py`)**
   - Binds to `127.0.0.1` only, validates `Origin`/`Host`, requires `X-MinionForge-Token` CSRF headers, enforces `Content-Type: application/json` (`415`), `Content-Length` (`411`), JSON object bounds (`400`, `goal <= 2000`), structured `500` JSON errors on `/api/audit`, single-flight `forge_lock` (`409 Conflict`), and a confirmation modal for `live` runs.

---

## 2. Explicit Non-Goals & Residual Risks

1. **`safety.py` Is NOT an OS / Container Sandbox**
   - Static AST analysis in CPython is inherently bypassable by a sufficiently adversarial dynamic payload (e.g., crafted runtime object traversal via permitted attributes or dynamic behavior hidden behind valid syntax). MinionForge treats `safety.py` strictly as a **best-effort static pre-check** paired with pre-write human approval (`--interactive-approve`).
2. **Host-Process Import During Manifest Validation & Stage 3 Smoke Calls**
   - `validate_plugin_manifest_impl` (`load_plugin_instance` / `load_plugin_module`) and `activate_plugin_in_runtime_impl` import the approved plugin module inside the **host Python process** rather than an isolated microVM. Once approved at Stage 1B, plugin code executes with host user privileges.
3. **Cooperative Async Timeout Limits**
   - `asyncio.wait_for` cancels cooperative `await` points (such as `await asyncio.sleep(...)`), but cannot preempt a tight synchronous CPU loop (`while True: pass`) inside an `async def` coroutine without yielding control back to the event loop.
4. **Localhost Browser CSRF Scope**
   - `/api/health` intentionally issues `csrf_token` to same-origin local UI clients to defeat cross-origin browser CSRF; it does not isolate against malicious processes already running as the same local OS user.

---

## 3. Recommended Production Hardening Architecture

To run **untrusted or adversarial** third-party plugins without trusting human Stage 1B approval:
- Execute Stage 1 `pytest`, Stage 2 `validate_plugin_manifest_impl`, and Stage 3 `APIRuntime` plugin hosting inside an **ephemeral non-root container or microVM** (e.g., Firecracker/gVisor/Docker `--network=none --read-only --cap-drop=ALL --pids-limit=64` on Linux, or Windows Job Objects + AppContainer isolation).
- Run plugin tool calls out-of-process over a strict JSON-RPC boundary with wall-clock process termination (`SIGKILL` / `TerminateProcess`) rather than in-process imports.
