# DeadlineSentinel — Cortensor Hackathon #5 (OpenMinion 0.1 SDK)

An agent that triages hackathon/bounty deadlines: urgency windows,
fee/KYC/X-post red-line blockers, and a prioritised action brief.
Built by OYOLO for Cortensor Hackathon #5 ($1,150 pool in $COR;
DoraHacks deadline 2026-12-19 15:59 CST; docs:
https://docs-v2.cortensor.network/ecosystem/hackathon-5/).

## Run (working example)

```bash
./run.sh        # venv + openminion==0.1.26 + echo config + example run
# or manually:
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export OPENMINION_HOME=$PWD OPENMINION_DATA_ROOT=$PWD/.openminion
.venv/bin/openminion config init --provider echo   # credential-free demo
.venv/bin/python deadline_sentinel.py --input examples/opportunities.json
.venv/bin/python -m pytest -q                      # 6 tests
```

Sample input: `examples/opportunities.json`; captured output:
`examples/sample-output.txt`. For a real model-backed run configure a
provider first, e.g. `openminion setup --provider openrouter`
(free-tier key) or `--provider cortensor-portal`, then re-run the
same command — no code change needed. **Honest status: the captured
run in this repo uses the echo/demo provider; a real-model run is a
one-command provider swap, not yet recorded (see STATUS.md).**

## OpenMinion SDK workflow

See `docs/SDK_WORKFLOW.md`. In short: `from openminion import Agent,
tool`; `@tool(min_scope="READ_ONLY", idempotent=True)` registers
`deadline_brief` so the default action policy runs it without a
confirmation prompt; `Agent(instructions=..., tools=[deadline_brief],
session_id="deadline-sentinel-demo")` context manager;
`agent.run(prompt)` → `result.text` / `result.session_id`, session
persisted under `.openminion/state/`. Deterministic classification is
pure Python (`classify`, `build_brief`) so it is unit-testable offline.

## Building Blocks Tested

See `docs/BUILDING_BLOCKS_TESTED.md` (config/providers, tools +
permissions, sessions, diagnostics, plus two rough edges found).

## What We Learned

See `docs/WHAT_WE_LEARNED.md`.

## Demo video

`docs/demo/deadline-sentinel-demo.mp4` (89s): walkthrough of the
example run and test suite, honestly labelled echo/demo provider.
Re-record with a real provider before final submission if possible
(script in `docs/demo/VIDEO-SCRIPT.md`).

## License

MIT (see LICENSE).
