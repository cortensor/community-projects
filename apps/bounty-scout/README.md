# BountyScout — OpenMinion bounty triage agent

Built for **Cortensor Hackathon #5** with the OpenMinion 0.1 Python SDK.

A solo builder drowns in hackathon listings. BountyScout reads a markdown
scan of open bounties, extracts deadlines/prizes/eligibility through
deterministic tools, and ranks the top 3 for a builder in China who only
enters free contests (no card/KYC at signup, no social-media posting).

## Run
```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # openminion==0.1.25
openminion setup --no-chat               # pick a real provider (Groq/OpenRouter/Portal)
openminion doctor --check-turn
python agent.py
```
Credential-free wiring check: `openminion config init --provider echo --force`
then `python agent.py` (echo only proves config/storage, not tool use).

## How it uses OpenMinion
- `@tool(min_scope="READ_ONLY", idempotent=True)` decorated Python tools:
  `list_bounties` (reads the scan) and `days_left` (deadline math).
- `Agent(instructions=..., tools=[...], forced_tools=["list_bounties"],
  session_id="bounty-scout-demo")` isolated session, context-manager cleanup.
- `ProviderError` / `TurnTimeoutError` handled visibly; per-run timeout 120s.

Known rough edge: if your shell exports IPv6 entries in `no_proxy`, unset `no_proxy`/`NO_PROXY` before running (provider client fails with `Invalid port: ':1]'`).
