# Spam Sentry

**Cortensor Hackathon #5 · OpenMinion 0.1 Python SDK**

Spam Sentry is a read-only bot-spam triage agent for GitHub issues and pull requests.

- **What it checks.** Plain code scores each new item with signals a maintainer can check:
  - airdrop and wallet bait
  - link shorteners and walls of links
  - account age
  - text copied across different authors
  - bursts of items from one author
  - generic one-file PRs
- **What the agent does.** An OpenMinion `Agent` calls the `READ_ONLY` tool and writes a short note on what to look at first.
- **Why it is safe.** The report table comes from the tool, never from the model, so a model mistake cannot change a label. It never labels, closes or comments on anything.

It runs on a **real local model**: qwen2.5:3b through Ollama on a laptop CPU. No API key.

- **Website:** https://sentry.zerobots.network
- **Source (MIT):** https://github.com/zero-bots/spam-sentry
- **Demo video (1:43):** https://github.com/zero-bots/spam-sentry/blob/main/demo/spam-sentry-demo.mp4
- **Real-model runs and raw logs:** https://github.com/zero-bots/spam-sentry/tree/main/runs
- **Building Blocks Tested:** https://github.com/zero-bots/spam-sentry/blob/main/BUILDING_BLOCKS_TESTED.md
- **What We Learned:** https://github.com/zero-bots/spam-sentry/blob/main/WHAT_WE_LEARNED.md

## OpenMinion SDK workflow

1. `@tool(min_scope="READ_ONLY", idempotent=True) triage_repo(repo, limit)`
   - fetches the newest issues and PRs through the GitHub REST API, read-only
   - scores them in plain Python
   - returns the totals plus the flagged items only
2. `Agent(instructions=…, tools=[triage_repo], forced_tools=["triage_repo"], config_path=…, session_id=<fresh per run>)`
3. `agent.run(...)` is checked with `metadata["brain_status"]` and a guard that the tool really ran.
   - If a turn fails, it is retried, up to 4 turns.
   - If every turn fails, the report is still written from the tool's own table.
4. Output is `report.md`:
   - the agent's summary
   - one row per item with score, label and reasons
   - the OpenMinion session id, run id, model-call count and attempt number

## Run it

```bash
pip install -r requirements.txt        # openminion==0.1.26
ollama pull qwen2.5:3b
openminion config init --provider ollama   # then set model=qwen2.5:3b (see README)
python -m spam_sentry example/repo --fixture examples/synthetic.json --limit 8   # made-up demo data
python -m spam_sentry openminion/openminion --limit 15                            # a real repo
pytest -q                                                                          # 10 tests, incl. the real Agent on the echo provider
```

## Results

- On `openminion/openminion`: 15 recent items checked, 0 flagged.
- 20 single agent turns on qwen2.5:3b (`tools/reliability.py`):

  | Outcome | Turns |
  |---|---|
  | Usable reply | 9 |
  | Closure-judge error returned as text | 9 |
  | No tool call | 2 |

  The median time per turn was 26–34 s on CPU.

## Building blocks tested and findings

Used: `Agent` facade, `@tool` scopes, `forced_tools`, `AgentRunResult` (`text`, `run_id`, `session_id`, `stats`, `metadata`), the `echo` and `ollama` providers, `openminion config init`, sessions and memory.

Several findings match open issues, so we added our 0.1.26 / Ollama data there instead of filing duplicates:

1. **Closure-judge failure comes back as reply text.** 9 of 20 turns on qwen2.5:3b returned it with `run_state="completed"`. See openminion#1021.
2. **A forced tool can be skipped.** The freshness check refused before the forced tool ran: 2 of 20 turns, plus 1 earlier when the prompt contained "newest". See openminion#909.
3. **The `echo` provider never calls tools, even with `forced_tools`.** See openminion#934.
4. **The reply text is prefixed with the agent name** (`openminion: …`). See openminion#1022.
5. **A dangling memory record.** Every run logs `context selection credit failed id=mem_… record not found`, also with a fresh `session_id`. It never failed a run.
6. **Small-model tip.** Giving the model the totals plus only the flagged items, not the full list, stopped it from miscounting and from making up title text.

## Contact

The ZeroBots developer · contact@zerobots.network · https://zerobots.network
