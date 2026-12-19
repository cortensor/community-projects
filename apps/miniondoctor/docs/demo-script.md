# MinionDoctor · 90-second demo

| Time | Screen and captions | Narration |
| --- | --- | --- |
| 0–8s | Highlight `temperature: 0.2`. Run `python doctor.py agent --agent-config ~/.openminion/agents.json --config examples/llmctl.savant.yaml --json report.json`. | “OpenMinion derives 0.2 from the default OpenAI provider. Let’s ask an SDK agent to test that setting.” |
| 8–22s | Show `miniondoctor_probe` (`READ_ONLY`) and `BASELINE FAIL`. Highlight HTTP 400, `unsupported_value`, `param=temperature` and “must be 1”. | “The agent calls one diagnostic tool. Savant rejects the temperature and tells us exactly which value it accepts.” |
| 22–35s | Zoom in on `parameter_constraint`. Show 0.2 and 1. | “We match the number to the named parameter. Only temperature and top_p qualify for automatic changes. An ambiguous answer stops the retry.” |
| 35–50s | Show the temporary change from 0.2 to 1.0 and `retry PASS` with `"PONG"`. | “The tool puts that one change in a temporary copy. A fresh client sends the same prompt and gets PONG.” |
| 50–65s | Show both unchanged hashes, the `AGENT` reply and `report.json` at `verified` and `agent_turn`. | “The agent summarizes the result. The report records what the tool verified, and both original files still match their hashes.” |
| 65–77s | Open [the trace](evidence/agent-trace-summary.json). Override 0.2, seven requests, no temperature. | “Structured errors made the diagnosis possible. In a separate agent trace, all seven requests omitted the configured temperature.” |
| 77–90s | [Measured call](evidence/provider-check-call.json) · HTTP 400 `unsupported_value`, param temperature. Source review · `openminion setup --check-provider` reaches it. No `openminion doctor --provider-check` flag in 0.1.27. Repo · https://github.com/mg-mg-mg/miniondoctor | “Source review led us to setup’s provider check. We tested its hard-coded zero directly and got HTTP 400 on a working configuration.” |
