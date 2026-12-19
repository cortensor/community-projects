# BriefRadar

A small, working research-brief agent built with the **OpenMinion 0.1 Python
SDK** for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail).

BriefRadar watches a short list of GitHub repositories, pulls their live
public stats plus the current Hacker News top stories, and saves a one-page
markdown brief to disk through an approval-gated write tool. The brief is
rendered by the tool from the collected data — deliberately, so no number
in it is model-generated (the measured reason is in
`docs/WHAT_WE_LEARNED.md` §5). A second turn in the same session verifies
one number from the brief against fresh data.

Everything runs **locally with zero API keys**: inference is an Ollama model
on your own machine and every data source is a keyless public API.

## Quick start

Requirements: Python 3.11+, [Ollama](https://ollama.com) installed.

```bash
# from a checkout of cortensor/community-projects:
cd apps/brief-radar

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # openminion==0.1.20

# local model (one time)
ollama serve &                 # if not already running
ollama pull qwen2.5:1.5b

# configure OpenMinion for this project (writes ./.openminion/agents.json)
export OPENMINION_HOME="$PWD"
.venv/bin/openminion setup --provider ollama --model qwen2.5:1.5b --no-chat

# run the agent
.venv/bin/python brief_radar.py
```

The run prints both turns, the approval-gate decisions, run statistics, and
writes the brief to `briefs/latest.md`. A captured real run is kept in
[`examples/sample-run.txt`](examples/sample-run.txt) and the brief it produced
in [`examples/sample-brief.md`](examples/sample-brief.md).

## What it does, step by step

1. `collect_research` (read-only tool) gathers everything in one call:
   live GitHub stats for every repo in `watchlist.txt` (stars, forks, open
   issues, primary language, license, last push) plus the current Hacker
   News top stories. Batching matters: every extra LLM round trip re-sends
   a multi-thousand-token prompt, which is the dominant cost on CPU-only
   inference (measured — see `docs/WHAT_WE_LEARNED.md`).
2. The model calls `save_brief` — a `dangerous` tool. The run's
   `approval_callback` logs the request and approves only `save_brief`;
   anything else dangerous is denied. The tool renders the brief from the
   collected data and returns its full text.
3. Turn 2 reuses the same `session_id` and verifies one number from the
   brief with a fresh `fetch_github_repo` call — forced through a second
   `Agent` handle on the same session (`forced_tools=["fetch_github_repo"]`),
   because unforced the model narrates the fetch instead of executing it.
   The granular tools (`read_watchlist`, `fetch_github_repo`,
   `fetch_hackernews_top`) stay available throughout.

Edit `watchlist.txt` to watch your own repos; the workflow is unchanged.

## Tests

```bash
.venv/bin/python -m unittest test_brief_radar -v
```

Nine offline unit tests cover watchlist parsing, the brief writer's path
safety (directory traversal is stripped, non-markdown filenames rejected),
the batched collector's error isolation, the deterministic brief renderer,
the approval policy, and a regression test for the SDK's `extra="forbid"`
args models (small models leak envelope fields into tool calls — see
`docs/WHAT_WE_LEARNED.md` §4). They need no network and no model.

## OpenMinion building blocks used

| Building block | How BriefRadar uses it |
| --- | --- |
| Agent execution | `Agent(...)` context manager + two `agent.run(...)` turns |
| Tools | One batched `@tool` collector + three granular `@tool(min_scope="READ_ONLY", idempotent=True)` tools + one `@tool(dangerous=True)` write tool |
| `forced_tools` | Turn 1 forces `collect_research` so the run has a verifiable first tool call; the turn-2 verifier handle forces `fetch_github_repo` |
| Permissions | `approval_callback` on `run()` gates the dangerous write; policy = approve `save_brief` only |
| Sessions | Both turns share one `session_id`; the id can be pinned (`--session`) so a restarted process resumes the same conversation |
| Models / providers | Ollama provider preset (`openminion setup --provider ollama`), local `qwen2.5:1.5b` |
| Diagnostics | `AgentRunResult.run_state` / `.stats` / `.session_id` printed after each turn; `openminion doctor` for setup health |
| Errors | `ProviderError` caught and reported with its code/message |

Full notes: [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md) ·
[docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md) ·
[docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md)

## Demo video

`docs/demo/brief-radar-demo.mp4` in this repo (also linked from the hackathon submission) —
a terminal recording of the full two-turn run, ~2 minutes.

## Environment notes (honest constraints)

- Developed and recorded on a small cloud VM (1.5 vCPU, 6 GB RAM, no GPU).
  On this hardware the recorded run (session `...0330`, the transcript
  in `examples/`) took ~68 minutes for turn 1 (20 LLM calls — a turn
  is much more than one call) under heavy multi-tenant contention,
  and ~3.5 minutes for turn 2; a quieter earlier run did turn 1 in
  ~27 minutes (10 calls). On a normal dev machine with a warm model
  it is far quicker. A 1.5B model is the smallest we found that drives
  the multi-step workflow at all (0.5B loops — measured), and even it
  is bimodal: some turns complete with zero tool calls, pure
  narration. The sample transcript's turn 2 shows exactly that; the
  code carries the forced-tool verifier pattern as the mitigation,
  and `docs/WHAT_WE_LEARNED.md` §5 documents all three failure modes
  honestly.
- In this sandbox, `ollama pull` could not traverse the egress proxy
  (TLS handshake error), so the model was imported from the official
  Qwen GGUF on Hugging Face with `ollama create`. On a normal machine
  `ollama pull qwen2.5:1.5b` is all you need. Details in
  [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md).

## License

MIT — see [LICENSE](LICENSE).

## Author

bejo (solo) — Cortensor Hackathon #5 entry.
