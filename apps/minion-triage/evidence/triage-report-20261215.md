# Issue triage — openminion/openminion

3 open issue(s) classified by MinionTriage (OpenMinion 0.1 SDK).

## Highlights

The maintainer should prioritize issue 1171, where a call to an unoffered tool name results in a canned validation error reply. Next, attention should turn to issue 1170 to fix the raw JSON closure gate failure with Agent instructions. Finally, issue 1173 regarding context selection memory record errors should be investigated.

## P2

- **#1173 `context selection credit failed … record not found` logged on every run after a few runs in one project (dangling memory id)** (other · ⚠ needs info)
  - Classification unavailable in this run.
  - Suggested labels: —
  - Why: Automated classification failed after retries (AgentOutputValidationError); a maintainer should triage this issue manually.
- **#1171 output_type agent: a call to an unoffered tool name ends in the canned task-condition reply, reported as `AgentOutputValidationError: json_invalid`** (bug)
  - An unoffered tool call results in an AgentOutputValidationError json_invalid error when using the output_type agent.
  - Suggested labels: area:sdk, area:brain
  - Why: Provides clear reproduction steps and version details for an SDK/brain validation error when invoking an unoffered tool.
- **#1170 brain(closure): Agent(instructions=...) requesting raw JSON triggers brain.closure_gate.invalid_structured_output** (other · ⚠ needs info)
  - Classification unavailable in this run.
  - Suggested labels: —
  - Why: Automated classification failed after retries (AgentOutputValidationError); a maintainer should triage this issue manually.