# PoC Validator (Cortensor Hackathon #5)

An OpenMinion agent that checks whether a vulnerability report's proof of
concept actually reproduces the claimed effect.

Demo video: `docs/demo/poc-validator-demo.mp4` (68s, real GLM-5.3-Flash
model run, 18 Dec 2026; raw log in `examples/model-run-2026-12-18.log`).
Source: https://github.com/naplex666/cortensor-poc-validator

## How it works

1. The agent calls `read_file` (read-only tool) on the report and the PoC.
2. The agent calls `run_poc` to execute the PoC against the target.
   `run_poc` is an **approval-gated tool** (untrusted code never runs
   without the operator) and runs the PoC in a subprocess with a 30 s
   timeout against a localhost target.
3. The model replies with a verdict JSON
   (`claim`, `expected_effect`, `severity`, `verdict`).
4. The app layer validates the JSON and decides **CONFIRMED vs
   NOT CONFIRMED from observation alone**: the bug is confirmed iff the
   expected effect appears in the PoC output. A model verdict that
   disagrees with the observation is overridden (and flagged).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Configure an OpenMinion provider in `.openminion/agents.json`
(gitignored; the demo used GLM-5.3-Flash via an OpenAI-compatible gateway).
Set the provider key in the environment, e.g. `OPENROUTER_API_KEY`
(never commit a key).

## Run (demo)

Fastest path (starts the localhost demo target, then runs both cases; approve each PoC when asked):

```bash
./run.sh
```

Manual equivalent:

```bash
# terminal 1: start the demo target (stdlib only, intentionally vulnerable)
.venv/bin/python demo/vuln_app.py 18099

# terminal 2: true positive (reflected XSS) — expect CONFIRMED
.venv/bin/python pocvalidator_cli.py --report demo/report_xss.md \
  --poc demo/poc_xss.py --target http://127.0.0.1:18099

# false positive (claimed SQLi) — expect NOT CONFIRMED
.venv/bin/python pocvalidator_cli.py --report demo/report_sqli.md \
  --poc demo/poc_sqli.py --target http://127.0.0.1:18099
```

Approve the PoC run when asked.

## Tests (no model call)

```bash
.venv/bin/python -m pytest test_pocvalidator.py -q   # 7 tests
```

The tests start the demo target on port 18098 and exercise the verdict
parser plus the `run_poc` tool directly.

## SDK blocks exercised

tools (`@tool`, forced tools), sessions, approval callback. Typed output is
deliberately **not** used (see MinionForge README for why); verdict JSON is
requested in free text and validated in the app layer.

## Submission notes

- SDK workflow: `docs/SDK_WORKFLOW.md`
- Building blocks tested: `docs/BUILDING_BLOCKS_TESTED.md`
- What we learned: `docs/WHAT_WE_LEARNED.md`
- License: MIT

AI-assisted development was used; the workflow, tests, and findings above are
the submitted evidence.
