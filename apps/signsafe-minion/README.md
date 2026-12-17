# SignSafe Minion

Pre-sign wallet request risk brief agent, built for Cortensor Hackathon #5
with the OpenMinion 0.1 Python SDK. It explains what a wallet popup really
asks before you sign. It never signs, sends, or asks for a seed phrase.

## Workflow
1. Describe the wallet request as JSON (domain, chain, action, amount, spender).
2. A deterministic READ_ONLY tool scores the risk (unlimited approval, hidden
   permit in a message, expected-login-but-asked-approve, lure domain, unknown
   spender, mainnet value).
3. The OpenMinion agent explains the verdict in plain words.
4. Saving the report is a dangerous tool behind a human approval callback.

## Run
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
openminion setup   # choose a provider/model, e.g. Cortensor Portal if you have access
.venv/bin/python signsafe.py examples/risky-approve.json --save brief.md --approve

Offline deterministic brief (no model, for tests only):
python3 signsafe.py examples/risky-approve.json --offline

## Tests
python3 -m pytest tests/ -q   # or run the test functions directly

MIT license. AI-assisted development disclosed; author can explain and demo it.
