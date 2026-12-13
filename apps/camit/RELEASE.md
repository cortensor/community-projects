# Release Notes

## [v0.1.0] - 2026-12-13

First release, built and tested on `openminion==0.1.26`.

- `camit audit module:factory`: runs an OpenMinion agent once against a local recording stand-in and reports what did not reach the model. Exit code 1 on a HIGH finding.
- `camit agent "..."`: an OpenMinion agent on a real model that chooses what to audit, then ranks and explains the findings.
- `camit limits`: measures what the installed OpenMinion version cuts.
- Helper agents (handoff targets) are audited the same way as the main agent.
- `scripts/real_runs.py`: repeats the real-model run and scores each one with code.
