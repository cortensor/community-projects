---
id: sentinelgate-release-audit
name: SentinelGate Release Audit
version: 1.0.0
description: Run a governed multi-agent security, IaC, and migration release gate audit with scoped READ_ONLY scanners and human-approved WRITE_SAFE remediation handoffs.
tags: [security, release-gate, devsecops, approval, multi-agent]
tools:
  - scan_release_secrets
  - scan_code_and_infra
  - scan_db_migrations
  - compute_policy_score
  - stage_remediation_patch
risk: medium
verification:
  - Every CRITICAL or HIGH finding is grounded by deterministic scanner evidence (file path, line number, rule ID).
  - No WRITE_SAFE patch artifact is written without explicit operator `allow_once` approval.
  - Final output conforms strictly to the Pydantic `ReleaseVerdict` schema.
rollback:
  - Delete any staged artifact in `.sentinelgate_data/artifacts/<run_id>_remediation.md` and deny pending handoffs.
---

# Purpose

Evaluate staged release payloads (PR diffs, Python/SQL code, Dockerfiles, Kubernetes manifests) through bounded OpenMinion 0.1 agents before production deployment. Enforce strict separation between `READ_ONLY` deterministic evidence gathering and `WRITE_SAFE` remediation staging.

# Procedure

1. Execute all `READ_ONLY` deterministic scanners (`scan_release_secrets`, `scan_code_and_infra`, `scan_db_migrations`) and compute the composite baseline score (`compute_policy_score`).
2. Delegate threat-model synthesis to the bounded `security_researcher` subagent using `subagent()` with a strict timeout.
3. Produce a typed `ReleaseVerdict` JSON artifact (`APPROVE`, `REQUIRE_HUMAN_APPROVAL`, or `BLOCK`) validated by Pydantic (`output_type=ReleaseVerdict`). Never allow an LLM verdict to downgrade a deterministic `BLOCK` finding to `APPROVE`.
4. If findings exist and remediation staging is requested, initiate a governed `Handoff` to `remediation_engineer` protected by `approval_callback`. Only invoke `stage_remediation_patch` (`WRITE_SAFE`) when the human operator explicitly grants `allow_once`.
5. Persist the durable `session_id` so operators can ask follow-up questions without re-running scanners.

# Checks

1. `deny` decisions must guarantee zero writes to `.sentinelgate_data/artifacts/`.
2. `allow_once` grants are single-use and consumed immediately on the first approved handoff.
3. All secrets and API keys remain strictly outside source control and rendered audit summaries.

# Failure & Recovery

1. On `ProviderError`, `TurnTimeoutError`, or `AgentOutputValidationError`, log the structured error event in the trace stream and fall back to the deterministic policy baseline rather than returning an ungrounded `APPROVE`.
2. If an interactive operator approval times out, default fail-closed to `deny`.
