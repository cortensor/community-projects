# NodeBrief

An OpenMinion agent that turns a Cortensor node metrics export into an
evidence-backed operator brief.

Every number in the brief comes from a deterministic Python tool, never from the
model. A reconciliation gate rejects the brief if it cites a number the tools
never produced, so an operator can read it without re-checking the arithmetic.

## Why

Cortensor operators and builders report on nodes with numbers: error rate, p95
latency, top error code. Language models are good at explaining a change and bad
at arithmetic. NodeBrief splits the job: Python computes, the model explains,
and the gate enforces the split.

## How it works

1. `list_metric_windows`, `window_stats`, `compare_windows`, `node_report` are
   read-only tools that compute the metrics.
2. The agent calls `node_report` once and returns a typed `Brief`
   (`headline`, `verdict`, `evidence[]`, `findings[]`, `actions[]`).
3. `reconcile.check()` compares every evidence row against the computed values
   and scans the prose for numbers that were never computed.
4. A second turn saves the brief with `write_brief`, a write tool that asks the
   operator for approval before it touches disk.

## Demo

`demo.mp4` in this directory is a 65-second walkthrough of the deterministic
path: the two windows, the computed metrics, the typed brief, the reconciliation
gate accepting a clean brief and rejecting one with an invented number, and the
approval step on the write tool. The same output comes from
`python demo_offline.py`, which needs no model provider.

## Run it

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export OPENROUTER_API_KEY=...          # or any OpenMinion provider
openminion setup --no-chat --provider openrouter --model <model-id> --check-provider
python fixtures/make_fixture.py        # regenerate the sample export
PYTHONPATH=src python -m nodebrief.demo --metrics fixtures/node-metrics.json --approve-writes
```

Exit codes: 0 brief accepted and saved, 1 provider error, 2 brief rejected by
the reconciliation gate, 3 turn timeout, 4 invalid model output.

## Layout

```
src/nodebrief/metrics.py     deterministic metric math
src/nodebrief/tools.py       four read tools and one write tool
src/nodebrief/reconcile.py   the number gate
src/nodebrief/agent.py       instructions, tool set, typed output
src/nodebrief/demo.py        end-to-end run with approvals and exit codes
fixtures/                    reproducible sample export and its generator
findings/                    building-block findings and product feedback
```

## Maintainer

Built for Cortensor Hackathon #5. MIT licensed.
