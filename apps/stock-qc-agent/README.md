# Stock Contributor QC Agent — Cortensor Hackathon #5

A small working agent built with the **OpenMinion 0.1 Python SDK**
(`openminion==0.1.25`) that QC-checks AI-generated stock images against six
tightened rejection rules from a real Adobe Stock workflow, and writes
upload metadata for the files that pass.

## The workflow (one repeatable job)

1. `inspect_image` measures one image: sharpness at 100%-zoom centre crop
   (Laplacian variance + Tenengrad), empty-centre fraction, exposure,
   colourfulness, hero-subject evidence.
2. The agent judges the numbers against the **six tightened QC rules** from
   a 1 Dec 2026 rejection analysis (18 quality + 8 similar rejections out
   of 50 submissions).
3. For a PASS, `write_metadata` writes Adobe (max 49 keywords) +
   Dreamstime (max 25 single-word keywords) metadata JSON.

Why this workflow: a stock contributor producing ~50 images a day lost
26/50 of one batch to moderation. The rules are documented, the job repeats
daily, and it demos on real files.

## Setup

```bash
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

You need a model backend. The recorded demo used the SDK's built-in
`openrouter` provider with **free** models only:

```bash
export OPENROUTER_API_KEY=<your key>   # never commit this
```

## Run the demo

```bash
./run.sh                 # the 5 sample images in demo-input/
# or directly:
./.venv/bin/python run_demo.py [image ...]
```

Outputs: `out/results.json`, `out/<id>.agent.txt`, `demo-log.md`, and
`out/metadata-<id>.json` for PASS files. To QC your own batch, point
`STOCK_QC_INPUT_ROOTS` at its folder (the read tool refuses paths outside
the allowed roots by design).

Smoke test (one model-backed turn, no QC):

```bash
./.venv/bin/python smoke_test.py
```

## How the OpenMinion SDK is used

Short version (full note: `docs/SDK_WORKFLOW.md`):

- `Agent` from `openminion` with `config_path="config/agents.json"`
  (agent `stock-qc`, provider `openrouter`), `instructions` carrying the
  six QC rules, and a per-image `session_id`.
- Two `@tool` functions (`inspect_image`, `write_metadata`);
  `inspect_image` is a `forced_tools` first call so every verdict is
  evidence-based, never judged from the filename.
- `Agent.run(prompt, timeout_seconds=180, approval_callback=...)`; the
  verdict is parsed from the reply's JSON block. The approval callback
  auto-allows the demo's only write (`write_metadata`, local JSON) so a
  scripted run does not stall on the confirmation gate.
- Free-model fallback list (`stock_qc/agent.py` `QC_MODELS`): if a model
  is rate-limited or times out, the runner retries the image on the next
  free model.

## Demo

- Video (1–5 min, real run): `docs/demo/stock-qc-agent-demo.mp4`
- Recorded run log: `demo-log.md`; raw outputs in `out/`
- Sample inputs: `demo-input/` (5 Winter Sports images)

## Files

| File | What it is |
| --- | --- |
| `stock_qc/tools.py` | The two tools (OpenCV measurements + metadata writer) |
| `stock_qc/agent.py` | Agent factory, instructions with the six QC rules, model list |
| `run_demo.py` | Demo runner: auth check, model fallback, verdict log |
| `run.sh` | One-command working example |
| `config/agents.json` | Project agent config (no secrets in it) |
| `docs/SDK_WORKFLOW.md` | How the SDK pieces fit together |
| `docs/BUILDING_BLOCKS_TESTED.md` | What was used, what worked, bugs found |
| `docs/WHAT_WE_LEARNED.md` | Lessons from building on OpenMinion 0.1 |

## Notes / limits

- The SDK's `Agent.run` takes text only: the model never sees the pixels.
  It judges the tools' measurements. That is honest for the measurable
  rules (sharpness, empty centre, exposure); hands/anatomy can only be
  flagged REVIEW, never auto-passed — by design.
- The contour-based hero-subject heuristic does not discriminate on the
  sample images (returns 0 everywhere); the agent is instructed to
  ignore it. See `docs/BUILDING_BLOCKS_TESTED.md`.

## License

MIT — see `LICENSE`.
