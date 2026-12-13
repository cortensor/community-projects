---
name: minion-guard-audit
description: Evidence-first workspace security, OpenMinion config posture, and Cortensor readiness audit workflow.
---

# Minion Guard Audit Skill

Use this workflow when auditing a Cortensor or OpenMinion project directory before release:

1. **Inventory first (`scan_workspace_layout`):** Inspect repository structure, language manifests, `README.md`, `LICENSE`, `STATUS.md`, and `PROJECTS.yml`.
2. **Hygiene audit (`audit_secret_hygiene`):** Check all source and config files for plaintext secrets, risky flags (`OPENMINION_DISABLE_SECURITY_POLICY=1`), or insecure defaults while redacting matched strings.
3. **Config inspection (`inspect_openminion_config`):** Validate provider settings (`api_key_env` instead of inline keys, explicit timeouts, non-default `session_id` for Cortensor router configs).
4. **Endpoint probe (`probe_router_health`):** Probe configured router health URLs safely without exposing credentials.
5. **Approval-gated write (`write_audit_report`):** Present prioritized remediation findings to the user and invoke `write_audit_report` (`min_scope="WRITE_SAFE"`) ONLY to write a redacted Markdown + JSON report. Never fabricate test outputs or leak raw secret tokens.
