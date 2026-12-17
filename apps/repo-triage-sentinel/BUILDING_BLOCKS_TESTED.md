# OpenMinion 0.1.27 Building Blocks Tested

Every OpenMinion SDK primitive listed below is exercised by `RepoTriageSentinel v2.0.0` on unmodified PyPI **`openminion==0.1.27`**, verified both in our `12/12` automated suite (`tests/test_sentinel.py`) and in our live `gemini-2.5-flash` run (`examples/live_run_0_1_27/`).

| OpenMinion Building Block | How RepoTriageSentinel Uses It | Verified on `0.1.27` | Related Upstream PR / Finding |
| :--- | :--- | :--- | :--- |
| `OpenMinionConfig.from_dict()` + `APIRuntime.from_config()` | Boots isolated SQLite state & 106 built-in tools programmatically without CLI shell-out | Pass (live + offline) | [**PR #864 MERGED**](https://github.com/openminion/openminion/pull/864) (PyPI `v0.1.25–0.1.27`) |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | 5 read-only repository/security tools run with `0` approval prompts under `action_policy.mode="ask"` | Pass (live + offline) | Finding #2 dedup fixed in `0.1.27` |
| `@tool(dangerous=True, idempotent=False)` + `approval_callback` | Gates `write_triage_report` behind explicit operator approval + `scoped_write_root()` traversal guard | Pass (live + offline) | Finding #3 & Patch `0005` |
| `Agent(..., output_type=BaseModel)` | Enforces typed Pydantic schemas (`ReleaseTriageReport`, `SecurityAuditVerdict`, `ReleaseBrief`) | Pass (with `TRIAGE_JSON:` prefix) | Findings #8 & #10 (`0.1.27` notes) |
| `Agent.run_stream(on_delta=...)` | Emits `PhaseStatus`, `budget_event`, `tool_started`, `tool_completed` (`56` events in live run) | Pass (live + offline) | Clean |
| `Handoff(target=security_peer)` | Delegates `.env`, private key, unpinned dep, and Dockerfile `:latest` checks to isolated peer `APIRuntime` | Pass (live + offline) | Finding #2 & Finding #9 (`event_writes.py:29`) |
| `subagent(sentinel_agent, ...)` | Runs bounded `release_brief_writer` (`SubagentRunContext`) with isolated tool allowlist | Pass (live + offline) | Clean |
| `MemoryBundle` (`export_bundle`, `save_bundle`, `load_bundle`, `import_bundle`) | Persists `triage_memory_bundle.json` (`memory_bundle.v1`) and computes cross-run security regression diffs | Pass (live + offline) | Clean |
| `CortensorProvider` (`/api/v2/completions`) | Direct Cortensor Router fallback tool-call parsing & `http_client` reuse | Pass (regression test) | [**PR #862 MERGED**](https://github.com/openminion/openminion/pull/862) (PyPI `v0.1.25–0.1.27`) |
| `openminion doctor --json` & `runtime_posture()` | CLI + runtime posture & Windows POSIX permission check verification | Pass (regression test) | [**PR #863 MERGED**](https://github.com/openminion/openminion/pull/863) (PyPI `v0.1.25–0.1.27`) |
