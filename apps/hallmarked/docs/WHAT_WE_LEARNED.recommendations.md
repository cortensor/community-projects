# Recommendations

This file is written by a person. `hallmarked notes` copies it unchanged to the end of
WHAT_WE_LEARNED.md after checking it against the generated tables.

Write each recommendation as a list item and cite the table row it rests on with a row id in
square brackets, in the form `[row:` followed by the id from the "Row" column and a closing
bracket. `hallmarked notes` exits 1 and writes nothing when a cited row does not exist or a list
item cites no row.

## Read this first

- The live run used free tiers only (OpenRouter `:free` models with no credits, Gemini free tier). 12 of
  its 24 results failed on provider quotas (OpenRouter `free-models-per-day`, Gemini HTTP 429), not on
  the building block under test, so treat those cells as "not yet measured" and rerun them on a paid
  tier before drawing conclusions [row:failure.openrouter.delegation.subagent_.run.ProviderError]
  [row:failure.gemini.delegation.subagent_.run.ProviderError].

## For OpenMinion

- Reject or warn on `output_type=list[...]` instead of coercing with `list(text)`: the run returns a
  list of characters with no error, which a caller only notices downstream (reported as #1004). Until
  then, use a pydantic model and parse `result.text` yourself
  [row:probe.structured_output.output_type.gemini] [row:probe.structured_output.output_type.openrouter].
- Have `openminion doctor --check-turn` say when the smoke turn failed on a quota or rate limit, as a
  separate status from a broken configuration. Today both read as `agent.turn_smoke is fail`, and our
  smoke run of the same check passed minutes earlier on the same keys
  [row:probe.diagnostics.doctor.gemini] [row:probe.diagnostics.doctor.openrouter].
- Surface the provider's retry hint on `RATE_LIMITED` errors (or retry with backoff inside the turn) so
  SDK callers do not each write their own retry loop. The error is already typed and clear, which made
  these failures easy to tell apart from real ones [row:failure.gemini.skills.Agent.run_unnamed.ProviderError].
- Make `openminion cron run` say plainly when no daemon is running for the home: the run is accepted
  and sits in state `queued` with nothing to pick it up [row:probe.tasks.cron_create_run.gemini]
  [row:probe.tasks.cron_create_run.openrouter].
- Document that MCP publishing needs an explicit `include_tools` list, and that third-party tools are
  published through the entry-point registrar under `plugin.<name>.*` and listed with the
  `openminion.tool.` prefix; we found both by reading the source [row:probe.mcp.publish_and_call.gemini]
  [row:probe.mcp.publish_and_call.openrouter].
- Check whether a failed second turn should leave its user message in the session store: after the run
  the store held 2 user messages and 1 assistant message, so a retry of that turn would duplicate the
  user message. Not confirmed as an SDK bug: the second turn may have hit the same quota
  [row:probe.sessions.two_turns.openrouter].

## For Hallmarked (our own next steps)

- Rerun the permissions probe on a paid model before reading it as an SDK problem: on a free model the
  read-only tool's answer did not reach the reply, which a weaker model can cause on its own
  [row:probe.permissions.approval_callback.openrouter].
- Keep the basic path as the first smoke check of any new key: a single turn and a tool call worked on
  both providers on the first try [row:probe.execution.run_turn.openrouter]
  [row:probe.tools.tool_call.gemini].
