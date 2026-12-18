# triagegate: status

- **Version:** `v0.1.0`
- **Status:** active, verified on `openminion==0.1.24`
- **License:** MIT
- **Maintainer:** `@Kairose-master`
- **Hackathon:** Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK)

## Works today

- Issue triage in two stages: stage A classifies each issue with read-only tools and typed `ModelTriage` output; stage B proposes `apply_labels` or `close_issue`.
- Every write passes an `approval_callback` that evaluates a JSON policy (label allow list, close requires an explicit flag, no writes on security issues) and appends the decision to a hash-chained `audit.jsonl`.
- Secret-shaped strings in issue text are redacted before the model or the tools see them.
- `python -m triagegate verify` checks four properties without a model (V1 report coverage, V2 audit chain and state changes, V3 denied writes left state unchanged, V4 no allow record on a security issue).
- Offline replay (`bash scripts/demo_offline.sh`) with a local mock server: V1–V4 PASS for the base run and the follow-up run.
- Real-model run with Ollama 0.40.22 `qwen2.5:7b` (Q4_K_M, CPU) on OpenMinion 0.1.24: V1–V4 PASS for both runs. Classifications matching the expected categories: 3 of 8 in the base run, 1 of 8 in the follow-up run.
- 45 tests that need no model or network.

## Known limits

- The fixtures are eight synthetic issues written for this project.
- The issue store is a local JSON file, so there is no GitHub API write path.
- The offline replay mock depends on request shapes of OpenMinion 0.1.24; `openminion==0.1.24` is pinned.
- In the real-model run, most stage A turns ended with `AgentOutputValidationError` because the model answered in prose, and those issues kept category null and the `needs-triage` label.
- Cortensor Portal, memory, delegation, handoff, tasks/cron, skills, MCP and the HTTP API were not tested.

## Next steps

- Try a provider option for structured output so stage A returns the `ModelTriage` JSON reliably.
- Evaluate the gate on real GitHub issues.
