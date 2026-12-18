# SDK workflow

BukuWarung uses the OpenMinion 0.1 Python SDK as its parsing runtime — the
one part of the workflow that genuinely needs a model.

```python
from openminion.api.agent import Agent

agent = Agent(
    instructions=AGENT_INSTRUCTIONS,   # "reply with ONLY a JSON object ..."
    config_path=".openminion/agents.json",
    tools=[],
    name="bukuwarung",
)
run = agent.run(note)                  # one real model-backed turn
payload = extract_json(run.text)       # tolerant JSON extraction
result = entries_from_model_json(payload)  # validate + price locally
```

Flow:

1. `openminion config init --provider groq` creates `.openminion/agents.json`;
   the provider reads its key from `GROQ_API_KEY`. No key is stored in the repo.
2. One `Agent.run()` turn per note. The agent is instructed to emit only
   structured entries — never prices, never totals.
3. The reply text is scanned for a JSON object (replies may arrive wrapped,
   e.g. `respond(answer="...")`, or with prose around the JSON).
4. Entries are validated in Python: sales are priced from the local price
   book, unknown items are rejected and reported, debt/payment amounts must
   be positive integers.
5. Run stats (`llm_calls`, token counts, duration) from `run.stats` are
   printed with every agent parse, so cost is visible to the shopkeeper.

The deterministic offline parser covers the documented note format with no
model at all, which keeps the ledger usable when the network or quota is
gone — the agent adds tolerance for messy notes, it is not a single point
of failure for the books.
