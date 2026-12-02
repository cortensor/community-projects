# Status

**Active** — v0.1.0, built for Cortensor Hackathon #5 on `openminion==0.1.24`.

## Works today

- Repeat-run probe with isolated OpenMinion data roots per run.
- Symptoms from replies, telemetry and tool-call contract checks.
- Reviewer agent with an approval-gated probe tool and typed `ProbeReport` output.
- Deterministic `--no-agent` mode for CI.

## Known limits

- Contract checks import OpenMinion's internal `ClosureJudgment` and `TaskContextUpdate` schemas; a future OpenMinion release may move them.
- Capture hooks the sync `httpx.Client`; a provider using a different transport is probed without contract facts (reply and telemetry symptoms still work).
- Runs are sequential.

## Roadmap

- Compare two probes, before and after a fix, and report symptoms that appeared or disappeared.
- Probe a Cortensor Portal model next to an OpenAI-compatible one once Portal access is available.
- Add catalog entries as upstream issues are filed or closed.
