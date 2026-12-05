#!/usr/bin/env bash
# Scripted demo used for the hackathon video. Every output is produced live.
set -uo pipefail
cd "$(dirname "$0")/.."
say() { printf '\n\033[1;36m# %s\033[0m\n' "$*"; sleep 2; }
run() { printf '\033[1;32m$\033[0m %s\n' "$*"; sleep 1; eval "$@"; }

say "Release Minion: grounded release notes with the OpenMinion 0.1 Python SDK"
say "Model: local qwen2.5:7b via Ollama on an 8-vCPU box (no GPU). Waits over 20s (model thinking on CPU) are cut to 20s in this video; real timings print at the end."
run "python -c 'import openminion; print(\"openminion\", openminion.__version__)'"
run "curl -s localhost:11434/api/tags | python -c 'import json,sys; print([m[\"name\"] for m in json.load(sys.stdin)[\"models\"]])'"

say "1. A real git repo: tagged v0.1.0, then 7 new commits (one is a breaking change)"
run "./scripts/make_demo_repo.sh /tmp/demo-weather-cli >/dev/null && git -C /tmp/demo-weather-cli log --oneline v0.1.0..HEAD"

say "2. Unit tests (git helpers, grounding check, breaking-change guard, tools)"
run "python -m pytest -q -m 'not live' 2>&1 | tail -2"

say "3. Live run: drafter agent (read-only tools + typed output) -> grounding check -> repair in the same session -> publisher agent asks approval before writing"
run "release-minion --repo /tmp/demo-weather-cli --version v0.2.0 --approve yes --model qwen2.5:7b --changelog /tmp/demo-weather-cli/CHANGELOG.md --report runs/demo-report.json"

say "4. The file the approved tool wrote"
run "cat /tmp/demo-weather-cli/CHANGELOG.md"

say "5. Run report: attempts, grounding, guard, tool calls, real timings"
run "python -c 'import json; r=json.load(open(\"runs/demo-report.json\")); [print(k, \"=\", r[k]) for k in (\"rev_range\",\"attempts\",\"grounding_ok\",\"uncovered\",\"promoted_breaking\",\"tool_calls\",\"written\",\"timings\")]'"
say "Done. Source, tests and build notes: see README.md and BUILD_NOTES.md"
sleep 12
