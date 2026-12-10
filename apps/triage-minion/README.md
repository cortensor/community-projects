# TriageMinion

A repeatable **GitHub issue-triage agent** on the **OpenMinion 0.1 Python SDK**
(`openminion==0.1.25`) — Cortensor Hackathon #5 submission.

- Source (MIT): https://github.com/simsue-labs/triage-minion
- DoraHacks: https://dorahacks.io/build/53288
- Demo (2:30): https://github.com/simsue-labs/triage-minion/raw/main/demo/video/triage-minion-demo.mp4

## What it does

One run reads a repository's newest open issues over the GitHub REST API and asks the SDK for one
**schema-validated verdict per issue**: category, severity, subsystem, a one-line summary, labels
from the repo's own vocabulary, suspected duplicates, and the question to ask the reporter. It
writes `report.md`, `verdicts.jsonl` and a cost manifest. `runs/state.json` keys on each issue's
`updated_at`, so a second run only triages what changed.

```bash
pip install -e .
openminion setup --provider groq --model openai/gpt-oss-20b --no-chat
python -m triage_minion.cli --repo openminion/openminion --limit 3
```
## SDK surfaces

| Surface | Where |
| --- | --- |
| `Agent(instructions, tools, session_id)` + `run()` | `src/triage_minion/agent.py` |
| `output_type=` pydantic verdict | `models.py` |
| `@tool(min_scope="READ_ONLY")` | `tools.py` |
| `subagent(...)` duplicate detective | `agent.py` |
| `@tool(dangerous=True)` + `approval_callback` | `cli.py` |
| `AgentRunResult.stats` token cost | `cli.py` |

Real runs (issues #990, #979, #976, #973 of `openminion/openminion`, 2026-12-05) are committed
under `runs/`. Upstream: openminion#999 + fix PR #1000.

See [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) and
[WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

