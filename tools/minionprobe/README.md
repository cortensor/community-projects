# MinionProbe

Diagnose OpenMinion settings, review a proposed repair and check the resulting file. [Source](https://github.com/erick785/minionprobe) · [Video (61s)](https://x.com/yerick785/status/2133105259786760336) · Model: deepseek-flash · [MIT](LICENSE)

From the community repository root, run `cd tools/minionprobe`. From the standalone repository, start at its root.

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/minionprobe demo --mock
.venv/bin/pytest -v
```

The offline demo uses a local HTTP model substitute with real OpenMinion 0.1.27 tool calls, policy callbacks and SQLite sessions. It copies the sample, rejects one write, approves another and runs seven scenarios.

For live inference, copy `.env.example` to `.env` and **edit it** with a native tool-calling model, endpoint and API key. Tool observations go to that provider. Run `.venv/bin/minionprobe demo --live` for the four-case live suite. Decisions in both demos are scripted.

For interactive approval on a fresh copy:

```bash
work=$(mktemp -d)
cp -R examples/broken_agent_project "$work/project"
.venv/bin/minionprobe patch "$work/project"
```

Refusal exits 5. Approval clears listed inline keys. Configure their environment replacements first and protect the backup, which retains the original values.

Upstream OpenMinion contributions: [Issue #1188](https://github.com/openminion/openminion/issues/1188) / [PR #1190](https://github.com/openminion/openminion/pull/1190) and [Issue #1189](https://github.com/openminion/openminion/issues/1189) / [PR #1191](https://github.com/openminion/openminion/pull/1191).

[Building blocks](BUILDING_BLOCKS_TESTED.md) · [Feedback](WHAT_WE_LEARNED.md) · [Repros](BUG_REPORTS_AND_FIXES.md) · [Status](STATUS.md) · [Release](RELEASE.md) · [Project entry](PROJECTS.yml)
