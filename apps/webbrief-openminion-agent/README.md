# WebBrief, an OpenMinion research-briefing agent

WebBrief is a small agent built with the OpenMinion 0.1 Python SDK
(openminion 0.1.25, Python 3.12), submitted to Cortensor Hackathon #5.
Give it one web page and it completes one repeatable workflow end to end:

1. `fetch_page` (read-only) fetches the page and extracts the title and
   clean readable text, using only the Python standard library.
2. `word_stats` (read-only) computes word and sentence counts, reading
   time, and the top keywords from the fetched text.
3. `save_brief` (local write) saves a short model-written brief as a
   markdown file under `notes/`.
4. The model reports back the exact WORDS, TOP_KEYWORDS, and file path
   from the tool outputs, so the result is grounded in tool evidence,
   not in the model's memory.

## OpenMinion features demonstrated

- **Tool use**: three typed local tools chained in one model-backed turn.
- **Permissions / action policy**: read-only tools are declared
  `min_scope="READ_ONLY"`; the single write tool is allowed by an
  exact-tool `auto` rule in `.openminion/agents.json`
  (`action_policy`, `allow_read_only_without_prompt: true`). Every other
  tool still falls back to the default `require_confirm` behaviour.
  In the proof run, all three tool decisions were logged as `allow`
  with reason `CONFIG_RULE_AUTO` and zero pending confirmations.
- **Sessions**: each run executes in a named session with its policy
  decisions recorded in the local policy database.

## Model

`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter (free tier,
50 requests/day, $0). No paid model is required to run it. Set your own
`OPENROUTER_API_KEY` in the environment; never commit a key to the repo.

## Run it

```bash
pip install openminion   # 0.1.25 used for the proof run
export OPENROUTER_API_KEY=<your key>
./run.sh                 # default demo prompt
./run.sh "Process this page ... <your prompt>"
```

`run.sh` keeps all runtime state inside the project folder
(`OPENMINION_HOME`, `OPENMINION_DATA_ROOT`) and sets both `no_proxy`
and `NO_PROXY` to `localhost,127.0.0.1`, which httpx needs in
environments whose proxy variables contain bracketed IPv6 entries.

## Proof run

Clean run on 6 Dec 2026 (session `cortensor-webbrief-3`, exit 0,
about 89 seconds): fetched the Hackathon #5 docs page, reported
WORDS 293 and TOP_KEYWORDS (cortensor 8, agent 5, openminion 5),
and saved the brief to `notes/`. The agent raises the per-run timeout
to 600 seconds because the default 90 seconds is not enough for a
three-tool workflow on a free-tier model.

## Submission notes

- [SDK workflow](docs/SDK_WORKFLOW.md): how one run flows through
  the OpenMinion SDK.
- [Building Blocks Tested](docs/BUILDING_BLOCKS_TESTED.md): tool
  use, permissions, and sessions, including the rough edges found.
- [What We Learned](docs/WHAT_WE_LEARNED.md): actionable feedback
  from building WebBrief.

## Known limits

Free-tier model quality varies; briefs can occasionally include a
detail that is not exactly in the source text. The workflow therefore
anchors the final report to tool outputs (word count, keywords, file
path) rather than to model-generated claims.
