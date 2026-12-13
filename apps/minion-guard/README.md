# minion-guard

**OpenMinion `0.1.26` Builder Diagnostics & Approval-Gated Cortensor Workspace Auditor** (`MIT`, `v0.1.0`)

`minion-guard` is a CLI + OpenMinion SDK toolkit that inspects OpenMinion runtime posture (`APIRuntime`), detects secret hygiene and Cortensor config hazards (`api_key` inline exposure, default `session_id: 1`, disabled security policies, missing release docs), enforces explicit `ActionPolicy` write approval gating before persisting reports (`WRITE_SAFE` vs `READ_ONLY`), verifies multi-turn session continuity (`Agent.run(..., resume=True)` + `MemoryBundle`), and ships deterministic SDK bug probes.

## Demo Video

- **Live YouTube Walkthrough (`2:06`, 1080p):** [`https://youtu.be/K56pNIi2Vn8`](https://youtu.be/K56pNIi2Vn8)

## 3-Command Quickstart

```bash
# 1. Inspect OpenMinion 0.1.26 runtime posture & built-in tool readiness
minion-guard doctor --provider anthropic --json

# 2. Run fast offline secret & config hygiene checks (zero LLM calls)
minion-guard scan-local fixtures/sample_cortensor_app

# 3. Run paired --deny-writes vs --approve-writes live ActionPolicy verification
minion-guard verify-approval fixtures/sample_cortensor_app --out demo_output --provider anthropic --model claude-opus-4-6
```

## Architecture & OpenMinion `0.1.26` Integration

- [`src/minion_guard/agent.py`](src/minion_guard/agent.py): Bootstraps `APIRuntime.from_config(...)`, registers 5 custom `@tool` handlers (`scan_workspace_layout`, `audit_secret_hygiene`, `inspect_openminion_config`, `probe_router_health`, `write_audit_report`), runs Turn 1 + `resume=True` Turn 2, exports/reloads `MemoryBundle`, and records sanitized `trace.json`.
- [`src/minion_guard/policy.py`](src/minion_guard/policy.py): Implements `ApprovalGate` (`approve_writes`, `deny_writes`, `interactive`) passed to `Agent.run(..., approval_callback=...)`, storing redacted `args_preview` logs.
- [`src/minion_guard/tools.py`](src/minion_guard/tools.py): Enforces strict workspace confinement against path traversal (`_resolve_inside`), masks detected credentials (`<REDACTED:Nchars>`), checks `openminion.yaml` (`INLINE_PROVIDER_API_KEY`, `DEFAULT_CORTENSOR_SESSION_ID`), and probes HTTP router endpoints.
- [`src/minion_guard/config.py`](src/minion_guard/config.py): Resolves `AnthropicProviderConfig`, `OpenAIConfig`, and `CortensorProviderConfig` cleanly from environment variables without storing raw keys on disk.
- [`skills/minion-guard-audit/SKILL.md`](skills/minion-guard-audit/SKILL.md): Domain audit playbook packaged for OpenMinion agents.

## Real Recorded Verification Results (`openminion==0.1.26`)

| Check | Artifact | Observed Result |
|---|---|---|
| Runtime Diagnostics (`doctor --json`) | [`demo_output/doctor.json`](demo_output/doctor.json) | `106/106` built-in tools ready on `openminion==0.1.26` |
| Denied Write Gate (`--deny-writes`) | [`demo_output/denied_run/trace.json`](demo_output/denied_run/trace.json) | `denied_count: 1` on `write_audit_report`, `report_written: false` |
| Approved Write + `resume=True` Turn 2 | [`demo_output/approved_run/trace.json`](demo_output/approved_run/trace.json) | `turn1_tool_calls: 4`, `tool_verified: "true"`, `approved_count: 1`, `report_written: true`, `turn2_resume_completed: true` |
| Generated Workspace Audit Report | [`demo_output/approved_run/audit_report.md`](demo_output/approved_run/audit_report.md) | Identified 4 HIGH security findings + 2 `openminion.yaml` warnings + 4 missing Cortensor docs |
| SDK Portability (`MemoryBundle`) | [`demo_output/approved_run/audit_memory_bundle.json`](demo_output/approved_run/audit_memory_bundle.json) | `memory_bundle.v1`, `item_count: 2` (`audit_summary` + `followup_checklist`) |
| Offline SDK Bug Probes | [`probes/probe_results.json`](probes/probe_results.json) | Reproduced native `ToolCall(name="finalization_status")` -> `disallowed_tool` (`bug_reproduced: true`) + `#1019` 404 retry |

## Upstream Contribution & Builder Docs

- **Upstream Issue Filed:** [`openminion/openminion#1147`](https://github.com/openminion/openminion/issues/1147) — `_normalize_finalization_status_response()` ignores native `finalization_status` `ToolCall`, triggering `ADAPTIVE_TERM_DISALLOWED_TOOL` (`probes/proposed-fix.patch` ready once maintainers confirm scope)
- [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
- [`STATUS.md`](STATUS.md) / [`RELEASE.md`](RELEASE.md)
