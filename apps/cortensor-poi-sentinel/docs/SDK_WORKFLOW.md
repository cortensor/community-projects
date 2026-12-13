# OpenMinion 0.1.26 SDK Workflow

`cortensor-poi-sentinel` exercises OpenMinion's unified local runtime across `Agent`, `APIRuntime`, `@tool`, `subagent`, `Handoff`, `MemoryBundle`, and `CortensorProvider`:

```text
CLI / Application Caller
        |
        +--> (optional) probe_endpoint() -> Cortensor /api/v2/completions & /v1/chat/completions
        |                                       |
        |                                       v
        |                                 EvidenceLedger
        v
APIRuntime.from_config(...)  [isolated home_root & data_root]
        |
        +--> Primary Agent ("poi-sentinel", output_type=PoIAuditVerdict)
        |       |-- forced_tools=["inspect_workspace_config"] (READ_ONLY, idempotent=True)
        |       '-- emits validated PoIAuditVerdict
        |
        +--> Bounded subagent ("poi-critic", output_type=CriticReview)
        |       |-- isolated context, explicit timeout_seconds
        |       '-- calls verify_evidence_claims against EvidenceLedger
        |
        +--> Policy-Gated Agent ("poi-reporter")
        |       |-- calls write_audit_report (WRITE_SAFE, idempotent=False)
        |       '-- approval_callback: ALLOW -> writes redacted Markdown; DENY -> blocked
        |
        +--> APIRuntime.submit_turn(idempotency_key=...)
        |       '-- streams openminion.turn-stream.v1 (status, approval, final_text)
        |
        '-- MemoryBundle.to_json() / from_json() portable audit record export
```

## Key Design Boundaries

1. **Deterministic Evidence Before Model Synthesis**: `scan_workspace_hygiene` and `probe_endpoint` run pure Python + `httpx` checks and record raw facts in `EvidenceLedger` before the model formats `PoIAuditVerdict`.
2. **Independent Grounding Critic**: `subagent(...)` spawns a child agent with only `verify_evidence_claims` (`READ_ONLY`) so the primary agent's claimed `hygiene_issue_count` and `agreement_ratio` are verified against `EvidenceLedger`.
3. **Least-Privilege Action Policy**: Mutating disk writes (`write_audit_report`) declare `min_scope="WRITE_SAFE", idempotent=False`, ensuring OpenMinion's `action_policy` pauses execution until an operator grants `allow_once` or `approval_callback` returns `True`.
4. **Offline Reproducibility**: `MockCortensorRouter` implements both `/api/v2/completions` (including URN-pending retry simulation) and `/v1/chat/completions` (including OpenMinion's `submit_output` internal phase schemas), enabling full end-to-end `CortensorProvider` execution with zero external API keys.
