# TypeRating

A check-ride for OpenMinion: before you build on a model, fly eight manoeuvres (six building blocks, two session controls) three ways and get a card that says which building blocks the model can drive, which ones fail only on the SDK path, and what each user turn costs on the wire.

```
stock   OpenMinion 0.1.25 as shipped            ─┐
shim    OpenMinion behind a one-field schema shim ├─► wiretap proxy ─► any OpenAI-compatible endpoint
raw     60-line tool loop, no SDK (control arm) ─┘        │
                                                          └─► wire_<arm>.jsonl (every request, tagged per trial)
```

Same task, same tools, same checker on every arm (the raw M3 prompt adds "Return only the JSON object."; its five replies also pass strict `Review.model_validate_json`). If the raw loop passes a variant and the stock SDK fails it, the model can do the task and the failure sits on the SDK path. If both fail, it is the model. That split is the point: `openminion doctor --check-turn` tells you the endpoint answers; TypeRating tells you whether this model can run your agent through OpenMinion, and where it breaks.

## The card for Qwen3-14B (4-bit, MLX) on OpenMinion 0.1.25

| Manoeuvre | Building block | stock SDK | SDK + shim | raw loop | When stock fails | Requests / trial (stock · raw) | Prompt tokens / trial (stock · raw) |
|---|---|---|---|---|---|---|---|
| M1 single tool call | tools | 5/5 (94.0 s) | 5/5 | 5/5 (5.3 s) | — | 7 · 2 | 17,105 · 426 |
| M2 two-step tool chain | multi-step loop | 5/5 | 5/5 | 5/5 | — | 7.8 · 3 | 20,506 · 871 |
| M3 structured output | `output_type` | 2/5 | 2/5 | 5/5 | sdk-path 3 | 2.4 · 1 | 13,283 · 59 |
| M4 session, two `Agent`s | sessions | 0/5 | 0/5 | 5/5 | sdk-path 5 | 4.8 · 2 | 36,739 · 121 |
| M4s session, one `Agent` | sessions (control) | 0/5 | 0/5 | 5/5 | sdk-path 5 | 4.8 · 2 | 34,862 · 121 |
| M4t session with `thread_id` | sessions (workaround) | 2/5 | 4/5 | 5/5 | sdk-path 3, shim recovers 2 | 5 · 2 | 34,788 · 121 |
| M5 bounded subagent | delegation | 5/5 | 5/5 | 5/5 | — | 3 · 1 | 4,620 · 50 |
| M6 denied write tool | permissions | 5/5 | 5/5 | n/a | — | 3 · — | 5,279 · — |

Full card: `runs/qwen3-14b/card.md`. Examiner verdict: `runs/qwen3-14b/VERDICT.md`. Findings with wire evidence: [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md). The card rebuilds offline from the recorded files, no model needed: `python -m typerating.card runs/qwen3-14b`.

Every SDK trial also replays with no model: `python -m typerating.replay runs/qwen3-14b "qwen3-14b|stock|M4s_same_agent|1"` serves the recorded model replies back to OpenMinion in order and checks that the trial ends the same way. All 80 stock and shim trials did (`runs/qwen3-14b/replay.jsonl`), so a maintainer can step through any failure on the card without a GPU. Drafts for upstream (a fix to `examples/sdk/sessions.py`, one new issue) are in [`upstream/`](upstream/).

A second, partial ride on Qwen2.5-1.5B (`runs/qwen2.5-1.5b/card.md`) shows the other direction: on the two-step tool chain the raw loop failed 5 of 5 and the stock SDK passed 3 of 5.

Five variants per manoeuvre, greedy decoding, one model: a rerun of a variant gives the same output, so each cell counts variants, not samples. The raw arm's three session rows run the same code (one message list), so its 35 of 35 are 25 independent trials. Read the rates as "roughly how often", not as a benchmark.


## Quick start (about 10 minutes plus the ride)

```sh
# 1. a model endpoint (Apple silicon example; any OpenAI-compatible URL works)
uv venv -p 3.12 .venv && . .venv/bin/activate
uv pip install -e '.[mlx]'
sh scripts/serve_local.sh mlx-community/Qwen3-14B-4bit      # port 8765

# 2. offline tests and one replayed failure (no model, no network)
python -m unittest discover -s tests
python -m typerating.replay runs/qwen3-14b "qwen3-14b|stock|M3_structured|1"

# 3. the ride: 8 manoeuvres x 5 variants x 3 arms (about 1 h 40 min of model time on an M4 Pro; --arms raw,stock halves it)
python -m typerating.ride --upstream http://127.0.0.1:8765 \
  --model mlx-community/Qwen3-14B-4bit --label my-ride --variants 5

# 4. the card, then the examiner's verdict
python -m typerating.card runs/my-ride
python -m typerating.examiner runs/my-ride       # talks to the server from step 1
```

`ride` creates an isolated `OPENMINION_HOME` per arm (`openminion setup --provider custom-openai-compatible`), so it never touches your own config. For the Cortensor Portal or Router, pass its OpenAI-compatible base URL as `--upstream` (with or without `/v1`) and export the key it needs.

## How OpenMinion is used

| SDK feature | Where | What the ride checks |
|---|---|---|
| `Agent(instructions=, tools=, session_id=)`, `agent.run(timeout_seconds=)` | `manoeuvres.run_sdk` | every manoeuvre |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | M1, M2, examiner tools | tool selection and arguments |
| `Agent(output_type=Review)` with a pydantic model, `result.output` | M3 | typed output |
| Two `Agent` instances on one `session_id`; one instance with two `run` calls; `run(thread_id=)` | M4, M4s, M4t | session resume, its control, the workaround |
| `subagent(parent, name=, instructions=, timeout_seconds=)` | M5 | bounded delegation |
| `@tool` without a read-only scope plus `approval_callback` that denies | M6 | the denied tool must not run |
| `openminion setup --provider custom-openai-compatible` | `ride.configure_home` | provider wiring per arm |
| An OpenMinion `Agent` as examiner: read-only tools, one write tool approved by `approval_callback`, session per model label | `examiner.py` | the verdict, then a number-grounding check |

## Files

| Path | Role |
|---|---|
| `typerating/manoeuvres.py` | manoeuvres, checker, SDK arm, raw control arm |
| `typerating/ride.py`, `arm.py` | starts the wiretaps, runs each arm in its own process |
| `wiretap/wiretap.py` | recording proxy; `--shim drop-question-quote` removes one field from the injected `task_update` schema |
| `typerating/card.py` | card: pass rates, fault split, requests and prompt tokens per user turn, request purposes |
| `typerating/examiner.py` | OpenMinion examiner agent and the grounding check |
| `typerating/replay.py` | serves recorded model replies back to OpenMinion: any SDK trial reruns with no model |
| `typerating/known_issues.json` | open upstream issues with their symptoms, used by the examiner |
| `runs/qwen3-14b/` | the ride behind this README: results, wire logs (paths redacted), card, verdict, replay results |
| `runs/qwen2.5-1.5b/` | partial second ride (raw on all rows, stock on M1 and M2) |
| `upstream/` | a fix for `examples/sdk/sessions.py` and a new issue draft, not filed yet |
| `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md` | hackathon write-ups |
| `tests/test_offline.py` | shim, checker, canned-reply detection, attribution, grounding, one replayed failure |
