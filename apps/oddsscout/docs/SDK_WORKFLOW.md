# SDK Workflow — OddsScout

OddsScout uses the OpenMinion 0.1 Python SDK (0.1.26) for the parts a
model is good at, and deterministic code for everything that must be
exact. Three `Agent` turns per full run:

1. **Extract** — `Agent` turn 1 reads an unstructured contest
   announcement and extracts structured fields (name, prize pool, paid
   places, participants, entry fee, deadline). Output is validated
   against a pydantic schema on our side, with tolerant JSON parsing
   and one retry.
2. **Compute (no model)** — `oddsscout/core.py` calculates win odds
   (paid places / participants) and expected value, filters out paid /
   closed / already-entered contests, ranks the rest, and dedups
   against a persistent `entered.json` ledger. The model never does
   arithmetic: in our Day-1 spike the local 1.5b model hallucinated a
   win rate and attributed it to a tool (see `../SPIKE.md`).
3. **Explain** — `Agent` turn 2 writes the ranking brief from the
   pre-computed numbers only.
4. **Approval-gated write** — marking a contest as entered is a
   `@tool(dangerous=True)` call routed through OpenMinion's
   `approval_callback`; the ledger write happens only after a human
   approves. A re-scan then proves the dedup works.

Provider: local Ollama `qwen2.5:1.5b` via the SDK's ollama provider —
zero credentials, fully reproducible. Any hosted provider configured
through `openminion setup` also works.
