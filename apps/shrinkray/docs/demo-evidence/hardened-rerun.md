# Hardened re-run evidence

This is sanitized evidence from the real post-apply live re-run on `openminion==0.1.26`. Source artifacts: `demo/rerun-v030.log`, `demo/trace-hardened-v030.jsonl`, and `demo/data/policy/policy.db`. No API key was present in the config or evidence.

- Recorder session: `shrinkray-rec-996ab33e`
- Workflow result: `completed`
- Audit artifact: `write_audit_note(path="AUDIT.md")` produced `<workspace>/AUDIT.md`

## `policy_decisions` rows

| Tool | Decision | Reason code | Invocation |
|---|---|---|---|
| `list_repo_files` | `allow` | `CONFIG_RULE_AUTO` | `ed6b392b-5d64-4989-8f3c-9f50f2c8e970` |
| `check_docstrings` | `allow` | `CONFIG_RULE_AUTO` | `864ed413-105e-42e7-9e3d-45d736a7daae` |
| `check_docstrings` | `allow` | `CONFIG_RULE_AUTO` | `6de7aa89-b17f-4eaa-aac8-09c708a093ad` |
| `check_docstrings` | `allow` | `CONFIG_RULE_AUTO` | `6cc13dd6-4497-4ece-8bff-e0c0fcc20aee` |
| `write_audit_note` | `require_confirm` | `CONFIG_RULE_ASK` | `89ef1d8e-aa40-4505-8a84-1823458aa605` |
| `write_audit_note` | `allow` | `EXPLICIT_ALLOW` | `89ef1d8e-aa40-4505-8a84-1823458aa605` |

## Sanitized trace evidence

```json
{"tool":"write_audit_note","args":{"path":"AUDIT.md","content":"<audit report text>"},"method":"default","session_id":"shrinkray-rec-996ab33e"}
```

The two `write_audit_note` rows are one logical write: the hardened `ask` rule first logged `require_confirm`, then the explicit approval grant logged `allow` with `EXPLICIT_ALLOW`. All observed read calls ran under `CONFIG_RULE_AUTO`.
