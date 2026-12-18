# Recorded run evidence

These files are from the recorded openminion 0.1.27 run on 18 Dec 2026. The
run used local Ollama `qwen2.5:3b`; the report labels the approval mode
`allow` and records that no human was prompted.

- `run.json` — the complete typed run: proposals, validator decisions, approval
  callbacks, tool call stats, claim cap and input hashes. `agent.prompt_template`
  is the 8-row template; each `agent.run.calls[].prompt` is the exact prompt for
  that bounded batch.
- `pending_reviewed.json` — the four validated reviewed matches presented to
  the approval callback.
- `approved_matches.json` — the write tool's ledger after the callback allowed
  the exact batch once.
- `chase_list.csv` — the open rows a person can follow up.
- `cli-output.txt` — the terminal summary of the run.

The fixture is synthetic. The run's operator-supplied model label is
`Ollama qwen2.5:3b`; OpenMinion's measured provider is `ollama` and its
measured model role is `brain-orchestrator`. The report exposes both rather
than treating the label as measured data.
