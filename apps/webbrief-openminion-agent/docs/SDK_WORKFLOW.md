# SDK Workflow — WebBrief

One run, end to end, on OpenMinion 0.1.25:

1. `run.sh` prepares the environment: project-local
   `OPENMINION_HOME`/`OPENMINION_DATA_ROOT`, both `no_proxy` and
   `NO_PROXY` pinned to `localhost,127.0.0.1` (see the httpx
   finding in BUILDING_BLOCKS_TESTED.md), and the caller's own
   `OPENROUTER_API_KEY` from the environment. No key is committed.
2. `agent.py` defines three typed local tools and one agent:
   `fetch_page` (read-only, standard-library fetch and text
   extraction), `word_stats` (read-only counts and top keywords),
   and `save_brief` (the single local write, into `notes/`).
3. `.openminion/agents.json` carries the model choice
   (`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter) and
   the `action_policy`: read-only tools auto-allowed, one
   exact-tool `auto` rule per tool, default `require_confirm`
   for anything else.
4. The agent runs in a named session with
   `timeout_seconds=600`. The model chains the three tools in one
   turn, writes the brief from the fetched text, and reports the
   exact WORDS, TOP_KEYWORDS, and brief path from the tool
   outputs.
5. Verification after the run: the brief file exists under
   `notes/`, and the session's three policy decisions in the
   local policy database are all `allow` / `CONFIG_RULE_AUTO`
   with zero pending confirmations.

Demo video (119 seconds, real proof-run output) and the public
repository are linked from the submission.
