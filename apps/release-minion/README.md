# Release Minion

A small, grounded **release-notes agent** built on the [OpenMinion](https://github.com/openminion/openminion) 0.1 Python SDK, for Cortensor Hackathon #5.

Point it at a git repository and a version label. It drafts categorized release notes with a model,
**checks every claim against the real commit range**, repairs the draft in the same OpenMinion session
when it is wrong, and only writes `CHANGELOG.md` after OpenMinion's action policy has asked a human for approval.

```
git range (v0.1.0..HEAD)
   │
   ▼
release-drafter  Agent(output_type=ReleaseNotes, tools=[list_release_commits, show_commit])   READ_ONLY tools
   │  typed JSON draft
   ▼
grounding check  every cited sha must exist in the range, every commit must be cited      (deterministic)
   │  fail → repair turn in the same session_id, with the ground-truth commit list
   ▼
breaking guard   commits with `type!:` or a BREAKING CHANGE footer are forced into "Breaking changes"
   ▼
release-publisher Agent(tools=[write_changelog], forced_tools=[...])                     WRITE tool
   │  OpenMinion policy pauses → approval_callback → operator allow/deny
   ▼
CHANGELOG.md (prepended section) + JSON run report
```

Why this shape: small and local models happily invent commit hashes. In our runs `qwen2.5:7b`
skipped the commit tool and fabricated shas on the first draft in 5 of 6 runs; the grounding check
caught every one, and the repair turn (fed the real commit list) produced a fully grounded draft in
the last 3 runs. Nothing reaches disk unless it is grounded **and** approved.

## Setup

Requires Python 3.11+, git, and a model provider configured for OpenMinion. The demo uses a free local
model through Ollama (no API key, no account):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[test]'
ollama pull qwen2.5:7b            # any tool-capable model works; qwen2.5:3b is faster but less reliable
./scripts/setup_local.sh qwen2.5:7b
export OPENMINION_HOME=$PWD OPENMINION_DATA_ROOT=$PWD/.openminion
```

Any other OpenMinion provider works the same way, including Cortensor:
`openminion setup --provider cortensor-portal --model oss-20b --no-chat` (needs `CORTENSOR_API_KEY`) or
`--provider cortensor-router` for a self-hosted router. The application code does not change.

## Run

```bash
./scripts/make_demo_repo.sh /tmp/demo-weather-cli          # real git repo: tag v0.1.0 + 7 commits
release-minion --repo /tmp/demo-weather-cli --version v0.2.0   # asks y/N before writing
release-minion --repo . --version v1.4.0 --since v1.3.0 --approve no --report run.json   # dry run
```

Options: `--since/--until` (default: latest tag..HEAD), `--changelog PATH`, `--approve ask|yes|no`,
`--model`, `--config PATH` (an OpenMinion `agents.json`), `--report run.json`.

## Tests

```bash
python -m pytest -q                       # 14 unit tests, no model needed
RELEASE_MINION_LIVE=1 python -m pytest -q -m live   # real model-backed end-to-end test
```

## OpenMinion SDK workflow

| Building block | Where |
| --- | --- |
| `openminion.Agent` with `instructions`, `output_type` (Pydantic) | `release_minion/pipeline.py` drafter |
| `@openminion.tool(min_scope="READ_ONLY", idempotent=True)` read tools | `list_release_commits`, `show_commit` |
| `@openminion.tool()` write tool → default policy requires confirmation | `write_changelog` |
| `forced_tools`, per-run `tools=[...]` allowlist | both agents |
| `approval_callback` (allow once / deny) | `cli.make_approver` |
| Sessions: repair turns reuse the drafter's `session_id` | `pipeline.run` |
| `AgentOutputValidationError` handling and retry | `pipeline._draft` |
| Provider-neutral config (`openminion setup`, `agents.json`, `brain.auto_fact_extraction`) | `scripts/setup_local.sh` |
| Telemetry DB for diagnosing provider calls | see `BUILD_NOTES.md` |

See [BUILD_NOTES.md](BUILD_NOTES.md) for building blocks tested, bugs and rough edges, and what we learned.

## Demo

[`demo/release-minion-demo.mp4`](demo/release-minion-demo.mp4) (2:17, recorded live with asciinema; waits over 20 s are cut to 20 s,
real timings are printed at the end of the run). Reproduce with `./scripts/demo.sh`.

## License

MIT. Depends on `openminion` (Apache-2.0), `pydantic` (MIT) and `rich` (MIT). The demo model is
Qwen2.5 via Ollama (Apache-2.0 model licence). AI-assisted development was used, as the rules allow.
