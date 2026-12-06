---
id: cortensor-cutover-runbook
name: cortensor-cutover-runbook
version: 0.1.0
status: active
risk: medium
description: Verify a Cortensor Portal or Router endpoint, audit OpenMinion posture, and write a backup-safe cutover profile behind explicit approval.
tools:
  - plugin.cortensor_bridge.probe_endpoint
  - plugin.cortensor_bridge.check_tool_fidelity
  - plugin.cortensor_bridge.audit_posture
  - plugin.cortensor_bridge.write_cutover_profile
tags:
  - cortensor
  - cutover
  - portal
  - router
recipe:
  objective: Safely cut over an OpenMinion agent configuration to Cortensor Portal or Router.
  preflight:
    - Confirm the target credential environment variable name is provided without raw secret values.
    - Confirm output directory is writable and isolated from production secrets.
  steps:
    - step_id: probe_target
      instruction: Probe the target Portal or Router URL to inspect HTTP reachability and response envelope quirks.
      tool_id: plugin.cortensor_bridge.probe_endpoint
    - step_id: check_fidelity
      instruction: Run a bounded structured-JSON consistency check against the target model.
      tool_id: plugin.cortensor_bridge.check_tool_fidelity
    - step_id: audit_existing
      instruction: Audit the current OpenMinion agents.json configuration for secret hygiene and timeout posture.
      tool_id: plugin.cortensor_bridge.audit_posture
    - step_id: write_profile
      instruction: Generate the backup-safe agents.cortensor.json, env template, and SHA-256 cutover receipt after explicit operator approval.
      tool_id: plugin.cortensor_bridge.write_cutover_profile
  verification:
    - Verify the generated cutover_receipt.json matches the SHA-256 of agents.cortensor.json.
    - Run cortensor-bridge audit on the generated config to confirm zero secret or session issues.
  rollback:
    - Restore the timestamped agents.cortensor.bak.<ts>.json backup if an existing config was replaced.
  stop_conditions:
    - Stop immediately if any argument contains a raw API key literal.
    - Stop without writing files if the operator denies the confirmation prompt.
---

# Summary

Always run read-only endpoint checks and posture audits before requesting operator approval to write the new profile. Never embed raw API keys in configs or tool arguments.

# Procedure

1. Run `plugin.cortensor_bridge.probe_endpoint` against the target Cortensor Portal or Router URL.
2. Run `plugin.cortensor_bridge.check_tool_fidelity` to verify structured JSON consistency.
3. Run `plugin.cortensor_bridge.audit_posture` on the existing OpenMinion `agents.json`.
4. Run `plugin.cortensor_bridge.write_cutover_profile` only after explicit operator confirmation.
