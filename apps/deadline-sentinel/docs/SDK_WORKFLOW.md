# SDK workflow

1. `Agent(instructions=..., tools=[urgency_report, mark_done],
   forced_tools=["urgency_report"], session_id="deadline-sentinel")`
2. The instructions embed the current timestamp; the forced first tool call
   computes bands (OVERDUE / CRITICAL <24h / SOON <72h / OK) and exact
   hours-left from `data/deadlines.json`.
3. The model writes the brief from the tool output only.
4. `mark_done` is a non-idempotent write tool: the action policy routes it
   through `approval_callback`; denied by default in this app, allowed with
   `--approve`.
5. Provider is config, not code: `openminion setup --provider ...` writes
   `.openminion/agents.json`; the app never sees credentials.
