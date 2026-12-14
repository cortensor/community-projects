# Opportunity Shepherd

Opportunity Shepherd is an OpenMinion agent application for people who monitor small bounty, freelance, and microtask markets. It ingests a normalized JSON watchlist, remembers what it has already seen, detects what is genuinely new or changed, and produces a typed triage report with an operator-approved next action.

The project is intentionally not another verifier or diagnostics demo. It is a persistent workflow agent: the useful behavior appears across separate process runs, when the same OpenMinion thread recalls the prior watchlist and the deterministic snapshot diff confirms what changed.

## What it demonstrates

- OpenMinion `Agent` SDK usage over one application-owned `APIRuntime`
- durable session/thread continuity across separate CLI invocations
- function tools through `@tool`
- read-only tools marked `min_scope="READ_ONLY"` and `idempotent=True`
- forced read-only evidence tools
- a separate forced local write tool gated by `approval_callback`
- typed output validation through a Pydantic `ShepherdReport`
- deterministic evidence collection around the model so the agent does not invent feed entries

## Agent pipeline

Each scan uses four small agent turns:

1. **Evidence actor** — forced to call `load_opportunity_feed` and `diff_against_snapshot`.
2. **Continuity analyst** — a no-tool agent resumes the persistent memory thread, compares canonical scan evidence with earlier runs, and produces a concise `MEMORY / CHANGE / ACTION` analysis.
3. **Action actor** — forced to call `queue_human_action` once; the callback is the operator approval boundary.
4. **Formatter** — converts the evidence into validated `ShepherdReport` JSON.

The application independently computes the same diff and only saves the new snapshot after the report succeeds. This keeps the baseline safe if a model response is malformed. Only the continuity analyst reuses a persistent session/thread. The evidence, action, and formatter workers use fresh per-scan session ids so an earlier settled worker thread cannot contaminate a later forced-tool turn.

## Project layout

```text
src/opportunity_shepherd/
  app.py       CLI and OpenMinion agent orchestration
  models.py    Pydantic report schema
  tools.py     feed loading, snapshot diffing, approved action queue tools
demo/
  feed-run-1.json            baseline watchlist
  feed-run-2.json            second watchlist with one change and one new item
  run_demo.sh                two-process memory/diff demo
  sample-report-run-1.json   committed real model-backed run artifact
  sample-report-run-2.json   committed real model-backed memory-resume artifact
  sample-action-queue.jsonl  approved action receipts from the same two runs
  opportunity-shepherd-demo.mp4
tests/
  test_diff.py               deterministic diff and report-schema unit tests
BUILDING_BLOCKS_TESTED.md
WHAT_WE_LEARNED.md
```

## Setup

Tested with Python 3.12 on Ubuntu/WSL2 and `openminion==0.1.25`.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Install and start Ollama, then pull a model. `qwen2.5:3b` is the validated speed floor; `qwen2.5:7b` was used for the committed sample artifacts because its continuity analysis is stronger. The final committed artifacts were produced on a Colab Pro Tesla T4 runtime rather than on the maintainer's local CPU:

```bash
ollama serve
ollama pull qwen2.5:7b
```

Configure OpenMinion from the directory where you want its runtime state stored:

```bash
openminion setup --provider ollama --model qwen2.5:7b --no-chat
openminion doctor --check-turn
```

If the generated `agents.json` is not in the default discovery location, pass it explicitly with `--config` or `OPENMINION_CONFIG`.

## Run the demo

```bash
cd apps/opportunity-shepherd
OPENMINION_CONFIG=/path/to/.openminion/agents.json ./demo/run_demo.sh
```

The script runs two separate Python processes with the same session id:

1. `feed-run-1.json` creates the baseline snapshot and memory thread.
2. `feed-run-2.json` changes one competition count and adds one new Reddit microtask.
3. The second run resumes the memory thread, reports the deterministic diff, and queues an action through the approval path.

Generated files are intentionally local artifacts:

- `demo/state-*.json` — deterministic previous-feed snapshot
- `demo/state-*.json.memory-thread` — persisted OpenMinion thread id
- `demo/report-run-*.json` — typed report payload
- `demo/action-queue-*.jsonl` — operator-approved action drafts

For a manual approval prompt instead of demo auto-approval, omit `--auto-approve` and run the CLI directly:

```bash
PYTHONPATH=src python -m opportunity_shepherd scan \
  --config "$OPENMINION_CONFIG" \
  --feed demo/feed-run-2.json \
  --state demo/state.json \
  --session my-persistent-session \
  --queue demo/action-queue.jsonl
```

## Demo video and sample artifacts

`demo/opportunity-shepherd-demo.mp4` is a short narrated walkthrough of a real two-process `qwen2.5:7b` run on a Colab Tesla T4 GPU runtime. It is rendered from the committed `sample-report-run-*.json` and `sample-action-queue.jsonl` artifacts rather than from hand-written replacement output.

The sample artifacts intentionally preserve some rough upstream diagnostics (`tool_actor_output` / `action_actor_output`) so reviewers can inspect what the alpha runtime actually returned. The authoritative workflow evidence is the deterministic diff, the continued thread id, and the approved JSONL action receipts.

## Feed format

The input is a JSON array. Only `id` is strictly required by the loader, but useful triage needs the other fields:

```json
{
  "id": "unique-opportunity-id",
  "title": "short title",
  "platform": "LaborX",
  "reward_usd": 500,
  "url": "https://example.invalid/job",
  "deadline": "2026-12-30",
  "competition": 4,
  "status": "open",
  "notes": "eligibility or execution notes"
}
```

## Test

```bash
PYTHONPATH=src pytest -q
```

## Design note

The agent is not trusted to compute the diff unaided. `diff_against_snapshot` is deterministic and authoritative; the model interprets the result, recalls context, prioritizes work, and drafts the next action. The snapshot write happens in application code after the model turns so a malformed model response cannot corrupt the baseline.

Early alpha OpenMinion tool turns can hit the upstream closure-judge issue documented in `WHAT_WE_LEARNED.md`. Opportunity Shepherd therefore verifies the local queue side effect directly and does not rely on the model-written act-lane narrative as proof that a tool ran.

## Maintainer

@magnesium037-dev

## License

MIT
