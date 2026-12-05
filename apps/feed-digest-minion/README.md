# feed-digest-minion

A small OpenMinion 0.1 agent that turns a list of RSS/Atom feeds into a
daily Markdown digest — and only writes the file after a human approves it.

Built for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail).
There is no frontend and no multi-agent setup. The interesting part is the
division of labour:

* The **application** does the deterministic work: fetch the feeds, parse
  them, and drop items that were already digested on earlier runs.
* The **agent** does the judgement work: read the new items through tools,
  pick what is substantive, write the digest in its own words.
* The **operator** keeps the final say: the digest file is written through
  an approval-gated tool, so nothing lands on disk unapproved.

## The workflow

```
feeds.yml ──► fetch + parse (stdlib) ──► drop already-seen GUIDs
                                                    │
                                                    ▼
                        Agent turn (OpenMinion) ── list_items / get_item
                                                    │  model picks + writes
                                                    ▼
                        save_digest ──► approval_callback ──► digests/digest-<date>.md
                                                    │
                                                    ▼
                        mark GUIDs seen (only after a saved digest)
                        + one follow-up question in the same session
```

State lives in a small JSON file (`state.json`). Items are marked seen
**only after a digest was actually saved**: deny the approval or crash the
run and the same items come back next time. Nothing is silently dropped.

## Install

Python 3.11 or newer. Tested on Python 3.12.3 with `openminion==0.1.25`.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -c "from openminion import Agent, tool; print('SDK ready')"
```

## Configure a model

OpenMinion talks to any OpenAI-compatible provider. This project was
developed and demoed with a **local model through Ollama**, so the whole
workflow runs with no API key and no cost:

```bash
# install Ollama from https://ollama.com, then:
ollama pull qwen2.5:3b
ollama serve &                  # http://127.0.0.1:11434
openminion setup --provider ollama --model qwen2.5:3b --no-chat
```

Any other configured provider works the same way, e.g.:

```bash
export OPENROUTER_API_KEY=...
openminion setup --provider openrouter --model <model-id> --no-chat
```

`openminion setup` writes `./.openminion/agents.json`; the Python SDK picks
it up when you run from this directory.

**Slow local models need two timeout raises** in `.openminion/agents.json`,
or every turn dies before the model finishes (we learned this the hard
way — see `WHAT_WE_LEARNED.md` §2):

* `providers.ollama.timeout_seconds`: `60` → `900` (the per-request limit;
  note that the same key inside `provider_config_overrides` had no effect)
* `runtime.brain_turn_timeout_seconds`: `300` → `1800`, and
  `runtime.chat_turn_timeout_seconds`: `90` → `1800`

## Run

```bash
cp feeds.example.yml feeds.yml   # edit the feed list
python main.py --feeds feeds.yml
```

You will be asked to approve the `save_digest` call before the file is
written (the prompt shows the tool name; the digest text is in the tool
arguments). The digest lands in `digests/digest-<date>.md`.

Unattended modes, for cron/CI and for demonstrating the gate:

```bash
python main.py --feeds feeds.yml --auto-approve yes   # write without asking
python main.py --feeds feeds.yml --auto-approve no    # always deny: no file,
                                                      # items stay unseen
```

Items that were digested once are never served to the agent again: run it
twice in a row and the second run either works through the next batch of
new items or reports "No new items". That is the repeatability story —
same input state, same outcome, no model involved in the bookkeeping.

Useful operator options: `--max-items N` caps how many new items one run
hands to the agent (default 12; small local models do better with fewer),
and `--session ID` overrides the default `feed-digest-<date>` session —
a fresh session avoids the slowdown of a long accumulated context.

## Tests

Offline tests cover the feed parser (RSS 2.0 + Atom fixtures) and the
seen-state store. No network, no model:

```bash
python -m pytest -q     # 7 passed
```

## How it uses the OpenMinion SDK

* `Agent` as a context manager with a stable `session_id`
  (`feed-digest-<date>`), so the follow-up question runs in the same
  session as the digest turn.
* `@tool(min_scope="READ_ONLY", idempotent=True)` for `list_items` and
  `get_item` — the default action policy runs reads without confirmation.
* A bare `@tool()` for `save_digest` — a non-idempotent write, which the
  default policy routes through `approval_callback(tool_name, args,
  approval_id)`. The CLI implements the callback interactively or from
  `--auto-approve`.
* `forced_tools=["list_items"]` so the first action of the turn is always
  the item listing, which keeps small local models on the rails.
* `agent.run(..., timeout_seconds=...)` plus typed `ProviderError` /
  `TurnTimeoutError` handling: a failed provider never marks items seen
  and never writes a partial digest.

See `BUILDING_BLOCKS_TESTED.md` for the block-by-block results and
`WHAT_WE_LEARNED.md` for product feedback on the SDK.

## Layout

```
main.py                  entry point
digest_minion/
  feeds.py               RSS/Atom fetch + parse (stdlib only)
  state.py               seen-GUID state, atomic save, mark-on-success
  tools.py               the three agent tools + run workspace
  agent.py               the workflow: fetch -> dedupe -> turn -> write
  cli.py                 argparse CLI, feed-list loading
tests/                   offline pytest suite
examples/                a real digest produced by an actual run
                         (local qwen2.5:3b, auto-approved; unedited)
feeds.example.yml        starter feed list
```

## Notes and limits

* One run hands at most 12 new items to the agent (`MAX_ITEMS_PER_RUN`).
  Anything beyond that stays unseen and is picked up by the next run.
* Feed summaries come from the feed itself; the agent does not fetch full
  article text in v0.1.0. Judgement quality is bounded by summary quality.
* A 3B local model is slow and occasionally wanders off-format; the
  workflow is designed so a bad turn costs nothing (no file, no state
  change) and can simply be re-run.
