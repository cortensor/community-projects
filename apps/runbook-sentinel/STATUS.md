# Project Status

- **Version:** `v0.1.0`
- **Target Runtime:** `openminion==0.1.26` (Python `>=3.11`)
- **License:** MIT

## Current Scope

- Read-only deterministic `@tool` suite (`inspect_git_history`, `triage_ci_log`, `verify_runbook_commands`, `probe_openminion_config`) confined to target repository root.
- Append-only `EvidenceLedger` with SHA-256 evidence IDs, strict grounding verification, automatic single-turn correction on hallucinated SHAs/env vars/evidence refs, and deterministic ledger-backed fallback.
- Read-only `verify_ledger_claims` verifier `subagent(...)`.
- Human-gated report writer (`@tool(dangerous=True)` + `action_policy` `ask` rule) writing `remediation_report.md` and `triage_summary.json` only on operator `approval_callback` approval.
- Follow-up status check via `APIRuntime.submit_turn` event streaming and portable incident archival via `openminion.MemoryBundle` (`export_bundle`, `save_bundle`, `load_bundle`, `import_bundle`).
- Offline `pytest` test suite and 1-command `run_demo.py` backed by a local HTTP OpenAI-compatible & Cortensor-completions wire server (`LocalWireMockServer`) and `echo` provider mode.

## Roadmap

- Add SARIF and JUnit XML CI artifact parsers alongside raw pytest/HTTP logs.
- Integrate `openminion` MCP server exposure (`mcp_exposure`) for read-only CI status feeds.
- Expand live end-to-end eval traces once Cortensor Portal/Router credentials are attached.

## Known Issues & Environment Notes

- **Live provider execution not run in offline build environment:** Hosted/local live inference (`cortensor-portal`, `cortensor-router`, `gemini`, `openai`, `ollama`) requires user-supplied credentials or a local router/Ollama instance; offline verification uses `LocalWireMockServer` over real HTTP + OpenMinion `APIRuntime` and OpenMinion's built-in `echo` provider.
- OpenMinion `0.1.26` does not forward `Agent(output_type=TriageReport)` JSON schema inside `_build_payload()`, so JSON formatting relies on prompt schema instructions + defensive parsing (`extract_report_from_text`) + grounding checks.
