# Submission - Market Brief Agent

Submitted for Cortensor Hackathon #5 by Kumazani Mashayaka (@Whenruq).

- Source repository: https://github.com/Whenruq/market-brief-agent
- Demo video (104 seconds, a fresh live run plus saved test transcripts
  with their real timestamps): https://youtu.be/FjoxWIGlq9Y
- SDK workflow: `docs/SDK_WORKFLOW.md`
- Building blocks tested: `docs/BUILDING_BLOCKS_TESTED.md`
- What we learned: `docs/WHAT_WE_LEARNED.md`

## Working example

Real runs, 7 December 2026: BTC $46,464, +7.41% in 24h; SOL $61.02,
+6.59%; ETH $1,431.25, +6.95%; total market cap $1.728 trillion, +2.84%,
BTC dominance 53.82%. Full transcripts are in
`tests/transcript-2026-12-07.md`.

```bash
cd apps/market-brief-agent
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export OPENROUTER_API_KEY=<your key>
.venv/bin/python -m market_brief.agent "How is BTC doing today?"
```

AI-assisted development was used, as explicitly allowed by the hackathon
rules.
