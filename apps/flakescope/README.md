# FlakeScope

**A repeat-run reliability probe for OpenMinion agents.** FlakeScope runs your agent script N times against a real model and reads each run's OpenMinion telemetry and tool-call contracts. It groups what went wrong into symptoms, links each symptom to a known OpenMinion issue where one exists, and writes a report with evidence.

Built for Cortensor Hackathon #5 on `openminion==0.1.24`.

## Why

A single green run of an agent proves little. Probing the three-line README agent 8 times per build with DeepSeek turned up four OpenMinion bugs, all now reported upstream:

- [openminion#925](https://github.com/openminion/openminion/issues/925): in 4 of 16 runs the closure judge's verdict was thrown away because an *advisory* critique field was a few characters over its cap. On 0.1.24 this is silent; on `dev` it stops the turn with "closure judgment unavailable".
- [openminion#926](https://github.com/openminion/openminion/issues/926): every closure judgment logs a spurious `context.manifest.validation_failed` warning.
- [openminion#927](https://github.com/openminion/openminion/issues/927): a model-filled `question_quote` on a first turn always fails the task update, and the user gets "restate the task".
- [openminion#928](https://github.com/openminion/openminion/issues/928): runtime signal trailers such as `<confident_complete>` leak into the user's answer when two of them arrive in the "wrong" order. FlakeScope's own reviewer spotted this one in a probe.

FlakeScope turns that manual hunt into one command. Run the same probe against a fix branch to check the fix. On `dev`, the #926 fix took its symptom from 8/8 runs to 0/8, and the #927 fix took user-visible refusals from 2/8 to 0/8.

## How it works

```
CLI ──> FlakeScope reviewer (OpenMinion Agent, output_type=ProbeReport)
          ├─ run_probe(runs)          WRITE_SAFE → goes through approval_callback (token budget)
          │    └─ N × target script, each with its own OPENMINION_DATA_ROOT
          │         └─ flakescope.capture: records contract facts of every tool call
          ├─ inspect_symptom(symptom) READ_ONLY → evidence: runs, replies, telemetry, field errors
          └─ known_issue(symptom)     READ_ONLY → catalog of explained symptoms + upstream links
report.md = deterministic counts from the probe + the reviewer's verdict and next steps
```

Each run produces symptoms from three sources:

1. **Reply and exit code.** OpenMinion's own fallback messages, crashes and timeouts.
2. **Telemetry.** Warning and error events from `telemetry.db`, read-only, with ids stripped, for example `brain.closure_gate.failed` and `brain.task_context.rejected`.
3. **Contract facts.** `flakescope.capture` hooks `httpx` in the probed process and validates every model tool call against the runtime's own `ClosureJudgment` and `TaskContextUpdate` schemas. It stores only the field path, error type and input length; prompts, replies and argument values are never written.

The report's counts and run numbers always come from the probe data. The reviewer agent provides the verdict (`stable` / `flaky` / `broken`), the explanations and the next steps. If the reviewer fails (`ProviderError`, or a reply that doesn't match `ProbeReport`), FlakeScope still writes the deterministic report.

## Setup

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
export DEEPSEEK_API_KEY=...                    # or any provider your agents.json names
```

`examples/agents.json` is a stock OpenMinion config with the `openai` provider pointed at DeepSeek (`base_url=https://api.deepseek.com/v1`, `api_key_env=DEEPSEEK_API_KEY`). To use another OpenAI-compatible endpoint, change `providers.openai` there.

## Run

```bash
# Full workflow: the reviewer agent asks to run the probe, then explains the result
python -m flakescope --target examples/order_agent.py --config examples/agents.json --runs 8 --yes

# Without --yes the approval prompt asks before spending tokens:
#   Run 8 probe runs (spends model tokens)? [y/N]

# Deterministic only (no reviewer model call), e.g. for CI
python -m flakescope --target examples/order_agent.py --config examples/agents.json --runs 8 --no-agent
```

The output goes to `runs/<timestamp>/`:

- `report.md`
- `summary.json`
- `trials.json`, with per-run symptoms, telemetry counts and contract facts
- one folder per run holding that run's OpenMinion data

`examples/fix-checks/` holds the two 8-run `--no-agent` probes of the #926 and #927 fix branches.

To probe your own agent, point `--target` at any script that builds an OpenMinion `Agent` with `config_path=".openminion/agents.json"` and prints its reply. FlakeScope runs it with that folder as the working directory.

`--max-runs` (default 12) is the approval budget. A `run_probe` request above it is denied.

## Example result

`examples/live-run/` holds a real probe (8 runs, DeepSeek, `openminion==0.1.24`): `report.md`, `summary.json`, `trials.json` and the console log.

- 7 of 8 runs answered; run 1 was replaced by a freshness refusal.
- All 8 runs logged the untracked closure call (#926).
- The reviewer rated the agent `flaky` and put the refusal first.

**Demo video (73 s):** [`docs/flakescope-demo.mp4`](docs/flakescope-demo.mp4). It is a frame-by-frame replay of that run's captured output, rendered by [`docs/make_video.py`](docs/make_video.py).

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests are offline (no model calls). They cover contract capture, including tool calls returned as JSON text, telemetry parsing with id stripping, symptom joining, the summary and catalog roll-up, and the report.

## Hackathon notes

- [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md)
- [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md)

## License

MIT
