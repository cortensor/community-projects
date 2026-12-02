# What We Learned — Empirical OpenMinion `0.1.24` Product Feedback

> **Environment**: Windows 11 (`win32`, default console code page `cp936`/`gbk`) · Python `3.14.4` · `openminion==0.1.24`
> **Upstream Bug Report Filed**: [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940)

## What Worked Particularly Well

1. **Zero-compiler Python `3.14.4` wheel install on Windows**: `pip install openminion==0.1.24` resolved cleanly with prebuilt wheels (`pydantic-core`, `cryptography`, `SQLAlchemy`, `psutil`) without requiring Visual Studio Build Tools.
2. **Ergonomic dual-mode `@tool` decorator**: Keeping decorated functions directly callable alongside `tool_decl` / `tool_args_model` lets teams unit-test live data fetchers deterministically before involving an LLM.
3. **Clean `APIRuntime` + `subagent()` composition**: Sharing a single `APIRuntime` across a structured-output miner agent, an independent reviewer subagent, and a follow-up session-recall check worked predictably and tore down cleanly with `runtime.close()`.
4. **First-class Cortensor router config out of the box**: `openminion config init` ships complete `cortensor` provider parameters (`precommit_timeout_seconds`, `session_pool`, `privacy_level`, `tool_call_strategy: "hybrid"`), making it effortless to switch from local dev/CI to Cortensor inference via `--config`.

---

## Concrete Bugs & Actionable Product Improvements

### 1. [Filed Upstream: `openminion/openminion#940`] `openminion run` crashes with `UnicodeEncodeError` on Windows non-UTF-8 consoles (`cp936`/`cp1252`)
- **What happened**: On Windows consoles whose active code page is `cp936` (`gbk`) or `cp1252`, running `openminion run` with international primary-source text (such as Brazilian Portuguese `"Variação mensal"` from IBGE SIDRA API) aborts with exit code `1` at `openminion/cli/commands/run.py:256` (`print(text)`), even though the underlying turn succeeded and persisted cleanly to SQLite.
- **Secondary finding**: Because `openminion run` also registers `--verbosity`, passing `--verbosity verbose` *before* `run` (`openminion --verbosity verbose run ...`) silently fails to trigger the traceback advertised by `(rerun with --verbosity verbose for a traceback)`.
- **Mitigation in our app**: `evidence_brief_agent.cli.main()` defensively calls `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` and `sys.stderr.reconfigure(encoding="utf-8", errors="replace")`.
- **Recommended SDK fix**: Configure UTF-8 / `errors="replace"` on stdio when `owns_process=True` inside `openminion.cli.main.main()`, and avoid letting subparser `--verbosity` defaults overwrite a top-level `--verbosity verbose`.

### 2. `Agent(output_type=Model)` benefits from automatic JSON schema injection (relates to `#853`)
- **What happened**: Small local and open-weight models frequently wrap JSON in markdown fences or rename fields when `output_type=EvidenceBrief` is set without an explicit schema in the prompt.
- **Mitigation in our app**: `_brief_schema_instruction()` explicitly includes a minimal concrete JSON example matching `EvidenceBrief`, achieving reliable first-pass Pydantic validation even on 1.5B-parameter local models.
- **Recommended SDK fix**: Optionally auto-append `output_type.model_json_schema()` to the system prompt when `output_type` is provided (opt-out via flag for callers with custom prompt templates).

### 3. Windows NTFS synthesized POSIX mode bits in `openminion doctor` (seen in `0.1.24`, fixed upstream in `#863`)
- **What happened**: On PyPI `0.1.24`, `openminion doctor` flags `.openminion/agents.json`, `state`, and `memory` as `world-writable` (`0o666`/`0o777`) and prints Unix `chmod 750 / 640` remediation on Windows.
- **Verification**: We checked upstream before filing a duplicate and confirmed this was fixed post-`0.1.24` in `#863` — cutting a `0.1.25` PyPI release will immediately clean up first-run Windows onboarding.

### 4. Bootstrap ergonomics & noisy first-run logs in `openminion doctor`
- **Observed**: Running `APIRuntime.from_config_path(None)` before `config init` raises a bare path error without suggesting `openminion config init --provider echo|cortensor`; first-run `openminion doctor` also interleaves ~30 lines of Alembic/SQLite INFO logs on stderr (relates to `#882`), which PowerShell treats as `NativeCommandError` under strict error handling.
- **Recommended SDK fix**: Add a one-line next-step hint to missing-config errors and suppress Alembic bootstrap chatter unless `--verbosity verbose` is requested.

### 5. `identity.bundle` warning immediately after a clean `openminion config init`
- **Observed**: A fresh `openminion config init` triggers `[WARN] identity.bundle: Identity profile is missing in IdentityCtl for agent 'openminion'`.
- **Recommended SDK fix**: Treat missing `identity.bundle` as `INFO` for default local/echo configs or initialize a minimal stub profile during `config init`.

### 6. `freshness_classify.py` + Closure Judge can overwrite `Agent(output_type=Model)` JSON with a prose refusal on pre-grounded datasets
- **Observed**: In `openminion/modules/brain/bootstrap/freshness_classify.py` and `modules/brain/runtime/verification/policy.py`, OpenMinion `0.1.24` runs an internal LLM freshness classifier on every turn. When analyzing dated primary-source JSON already fetched by a `@tool` (hydrology or macro inflation series), small open-weight models classify `needs_live_data=true` (`answer_mode='browse_then_answer'`), causing the closure judge to replace the model's valid `EvidenceBrief` JSON with a canned refusal string (`"I couldn't provide a grounded current weather/finance answer because Missing live-data evidence..."`) and raising `AgentOutputValidationError`.
- **Mitigation in our app**: Explicitly framing pre-grounded synthesis turns as self-contained inline JSON transformation (`local_only`, all data inline) prevents false freshness escalations while keeping deterministic `@tool` verification auditable.
- **Recommended SDK fix**: Allow callers to pass `freshness_mode="local_only"` on `Agent(...)` / `Agent.run(...)` (or recognize custom `@tool` executions as valid domain evidence in `_has_freshness_domain_evidence()`).

### 7. Small local model (`Qwen2.5-1.5B-Instruct Q4_K_M`) vs OpenMinion's 3.9K-char system prompt budget
- **Observed**: In our real GPU-backed execution (`examples/live-run/run-trace.json`, 29.8s miner + 24.5s reviewer on GTX 1660 SUPER), `Qwen2.5-1.5B` satisfied strict Pydantic `EvidenceBrief` validation cleanly, but OpenMinion's ~3,900-character internal system prompt (`ASPM-05`) heavily outweighs short user prompts on 1.5B models: during durable session recall, the 1.5B model answered `"the runtime safety policy"` (recalling OpenMinion's system prompt rather than the prior Kaub turn), and confused `24h_delta=-9 cm` with the `115 - 112 = 3 cm` threshold margin.
- **Takeaway**: Deterministic threshold math belongs inside `@tool` functions (like `compute_yoy_threshold`), while larger Cortensor/hosted models (`gpt-oss-20b` / `llama-3.3-70b`) should be preferred for multi-turn session recall and reviewer auditing.


