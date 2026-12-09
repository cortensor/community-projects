# OpenMinion `0.1.25` Building Blocks Tested (Windows 11 Audit)

All results below were recorded directly by [`scripts/audit_building_blocks.py`](./scripts/audit_building_blocks.py) into [`runs/audit_report.json`](./runs/audit_report.json):

- **OpenMinion Version**: `0.1.25`
- **Python Version**: `3.13.12`
- **Platform**: `win32` (Windows 11, non-ASCII home directory `C:\Users\<USER>\`, path-redacted in report JSON)
- **Timestamp (UTC)**: `2026-12-03T14:18:41Z`
- **Audit Summary**: `10/10` blocks `PASS` (`blocks_executed=10`, `blocks_passed=10`, `blocks_clean=7`, `blocks_with_findings=3`, `findings_count=5`)

## 10-Block Verification Matrix

| # | Building Block | Status | Findings | What Was Tested & Observed |
| --- | --- | --- | --- | --- |
| 1 | **Execution** | `PASS` | Clean | Verified `Agent.run()` (`"default: ping execution"`), `Agent.run_stream()` (`9` stream events, `"default: ping stream"`), and `APIRuntime.submit_turn()` -> `RuntimeTurnHandle.stream()` (`12` `TurnChunk`s ending with `final_text`) + `TurnResponse` (`telemetry_duration_ms=1513`). |
| 2 | **Models & Providers** | `PASS` | `2` findings | Verified `ProviderError` on missing API key, offline `echo`, and live `glm-4-flash`. Both `hybrid` (`27,323ms` wall / `26,507ms` runtime, `llm_calls=8`, `tool_calls=1`, `input_tokens=15,676`) and `native` (`29,026ms` wall / `28,398ms` runtime, `llm_calls=8`, `tool_calls=2`, `tool_errors=1`, `input_tokens=18,056`) returned `"default: 42"`. Reproduced `BUG-INDENT-STRIP-0125` (`indentation_preserved=false`) and `OBS-LLM-CALL-AMPLIFICATION` (`27.3s hybrid / 29.0s native in this run`). |
| 3 | **Tools** | `PASS` | Clean | Verified `@tool(min_scope="READ_ONLY", idempotent=True)` and `@tool(min_scope="WRITE_SAFE", idempotent=False)` metadata (`read_schema_props=["target"]`). |
| 4 | **Permissions** | `PASS` | Clean | Verified live `approval_callback` gate on `record_audit_marker` (`WRITE_SAFE`): `False` logged `DENY` with `writes_after_deny=[]` and reply `"default: Confirmation denied. The action was not run."`; `True` logged `ALLOW` and wrote `["allowed-run"]` (also observed intermittent `[act] closure judgment unavailable` on final `allow_reply` prose). |
| 5 | **Sessions & Threads** | `PASS` | Clean | Verified two-turn continuity on `session_id="audit-sess-1"` with explicit `thread_id` (`same_thread=True`), plus `openminion sessions list` (`rc=0`, `TURNS=4`). |
| 6 | **Memory** | `PASS` | Clean | Verified `MemoryBundle` (`memory_bundle.v1`) roundtrip via `export_bundle` -> `save_bundle` -> `load_bundle` -> `import_bundle` (`direct` and `candidate` trust modes, `2` items), plus `InvalidArgumentError` on invalid `trust_mode`. |
| 7 | **Skills & Local Manifest Plugins** | `PASS` | Clean | Built `<alias>.manifest.json` (`contract_version="1"`, `trust_tier="local-dev"`, `provenance.source="local-path"`, `sha256` checksum) + `<alias>.py`; verified `discover_plugin_manifests(..., verify_checksums=True)` and `load_plugin_instance()` plus `openminion plugins list` (`rc=0`, `validate`). |
| 8 | **Tasks** | `PASS` | Clean | Executed `openminion tasks list` against a persisted workspace config (`rc=0`, `duration_ms=7,000`, reporting `scheduler: unreachable` and `No tasks found.`). |
| 9 | **Delegation** | `PASS` | `1` finding | Verified `subagent()` + `Handoff(delegate_to_verifier)` creation (`SubagentRunContext` `subagent-0d9263959c38`) and child execution; reproduced `BUG-949-SUBAGENT-AGENT-ID` where `parent.agent_id="builder"` drops to `child.agent_id=None`. |
| 10 | **Diagnostics** | `PASS` | `2` findings | Verified `APIRuntime.runtime_posture()` (`9` keys), `tool_inventory_report(readiness=True)` (`106` tools), `openminion doctor --check-turn` (`rc=0`, `ok=23 warn=3 fail=0`), reproduced `BUG-940-WINDOWS-CP936` via piped subprocess (`rc=1`, `UnicodeEncodeError: 'gbk'`), and documented `FINDING-WIN32-ONESHOT-DAEMON` (`openminiond` lock on `artifact/index.db`). |

## Reproduce Locally

```powershell
.\.venv\Scripts\python.exe scripts\audit_building_blocks.py
.\.venv\Scripts\python.exe -m minion_forge audit
```
