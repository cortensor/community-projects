# Purpose
Audit a Cortensor Router or Cortensor Portal OpenMinion deployment before production cutover, detect OpenMinion 0.1.25 SDK compatibility pitfalls, and safely remediate `agents.json` behind an explicit operator approval gate.

# Metadata
- name: cortensor-readiness-triage
- version: 0.1.0
- domain: cortensor-infrastructure
- risk_level: write_safe_gated

# Inputs
- `target_config_path`: Path to the builder's `agents.json`
- `router_endpoint_url`: Cortensor Router (`/api/v2/completions`) or Portal (`/v1`) URL
- `router_log_path`: Recent Cortensor router or OpenMinion runtime log file
- `incident_bundle_path`: Portable incident memory bundle JSON

# Recipe
1. Call `inspect_cortensor_config` (READ_ONLY) to detect URL/mode traps, Portal timeout clamping, missing session IDs, invalid retry bounds, and plaintext keys.
2. Call `probe_cortensor_endpoint` (READ_ONLY) to check live HTTP reachability, latency, and auth posture.
3. Call `analyze_router_logs` (READ_ONLY) to correlate live config findings with observed 404s, 45s turn timeouts, and URN empty payloads.
4. Call `query_incident_memory` (READ_ONLY) to pull known mitigations from prior runs.
5. Output a validated `ReadinessAuditReport`, synthesize a prioritized `RemediationPlan` via `subagent`, and request explicit operator approval before invoking `apply_config_remediation` (WRITE_SAFE) via `Handoff`.

# Expected Output
Structured JSON `ReadinessAuditReport`, prioritized `RemediationPlan`, recorded approval decisions, and zero remaining critical config findings after approved remediation.

# Security Notes
- Never write non-empty `api_key` values into `agents.json`; always preserve `api_key_env`.
- Always create a `.bak` backup before mutating any config file.
- Never auto-approve `WRITE_SAFE` mutations without explicit operator confirmation.

# Test Cases
- Broken fixture (`fixtures/sample-broken-cortensor.json`) -> detects 3 critical/high findings -> denied handoff leaves file untouched -> approved handoff patches file and reduces findings to 0.
