# QA Sentinel (Cortensor Hackathon #5)

A small, working QA / issue-triage agent built for **Cortensor Hackathon #5**
on the OpenMinion 0.1 Python SDK. It classifies issues, scores severity with a
transparent additive model, fingerprints duplicates, and renders a
release-blocking report. The deterministic core needs no API key and never
invents a severity; OpenMinion adds an explanation on top through the
documented `openminion run` CLI surface.

Standalone repository: https://github.com/Sungkono12/cortensor-qa-sentinel

## Run

```bash
python3 qa_sentinel.py                 # built-in demo issues
python3 qa_sentinel.py --file issues.json
python3 -m unittest -v                 # 9 tests, no dependencies

pip install "openminion==0.1.27"       # optional, for the explanation step
openminion config init --provider echo # or your real provider
python3 qa_sentinel.py --openminion    # deterministic report + OpenMinion run
```

## How OpenMinion fits

`OpenMinionRunner` is the single integration point. It sends the structured
triage rows to `openminion run` and prints the returned explanation. Sessions,
tools, permissions and memory stay in OpenMinion; release gating stays in
tested, deterministic code. Model output is only printed, never executed, so a
bad explanation cannot flip the ship verdict. If OpenMinion is unavailable,
the agent still prints the full report and says so on stderr.

See `docs/SDK_WORKFLOW.md` for the workflow, `BUILDING_BLOCKS_TESTED.md` for
what was exercised against openminion 0.1.27, and `WHAT_WE_LEARNED.md` for
findings, including a config-discovery bug we hit and worked around.

## Honest status

Tested live on 2026-12-18 with openminion 0.1.27 and the built-in `echo`
provider: config init, a one-shot `openminion run`, and the full
`qa_sentinel.py --openminion` path all complete with exit code 0. The echo
provider returns the prompt, so no live-model output is claimed here; point
the same config at a real provider (or Cortensor Portal, if you have access)
and the explanation step becomes model-written without code changes.

AI disclosure: developed with AI assistance. Demo issues are synthetic.
License: MIT.
