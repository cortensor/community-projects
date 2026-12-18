# SDK workflow

1. `openminion setup --provider <preset> --model <model> --no-chat` writes
   `./.openminion/agents.json` in the current directory.
2. `deadline_scout.py` parses the registry deterministically, prints the
   ranked table, then constructs
   `Agent(instructions=..., tools=[list_deadlines, submit_brief])`.
3. One `agent.run(prompt)` turn: the prompt embeds the ranked table and
   asks for an ≤8-line brief delivered through the `submit_brief` tool.
4. The app prints the tool-submitted brief if present, else `result.text`,
   and maps `ProviderError` / `TurnTimeoutError` / `ConfigManagerError` to
   exit codes 1 / 3 / 5.
