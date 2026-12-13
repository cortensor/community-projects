#!/usr/bin/env bash
# The demo sequence. record_demo.sh runs this inside `script` so every keystroke and line is timed.
# PROVIDER (default gemini), MODEL and BASE_URL are optional env vars. Run from anywhere.
set -u
cd "$(dirname "$0")/../app"
PY=${PY:-python3}
P=${PROVIDER:-gemini}
EXTRA=()
[ -n "${MODEL:-}" ] && EXTRA+=(--model "$MODEL")
[ -n "${BASE_URL:-}" ] && EXTRA+=(--base-url "$BASE_URL")
say() { printf '\n\033[1;36m## %s\033[0m\n' "$*"; sleep "${PAUSE:-3}"; }
run() { printf '\033[1;32m$ %s\033[0m\n' "$*"; "$@"; }

say "SimFix Minion: an OpenMinion agent that fixes failing Verilog. Nothing is edited without my approval."
say "Six small RTL designs, each with a self-checking testbench that currently FAILS:"
run $PY -m simfix tasks
say "Task gray_code. The spec:"
run cat ../tasks/gray_code/spec.md
run cat ../tasks/gray_code/dut.v
say "Real run, model: $P ${MODEL:-}. Watch for OpenMinion's approval prompt before the patch is applied."
run $PY -m simfix run gray_code --provider "$P" "${EXTRA[@]}"
say "Decline path: I answer no, the design must stay untouched."
run $PY -m simfix run onehot_check --provider "$P" "${EXTRA[@]}" --deny
say "SDK findings from 13 probes (repeat guard, JSON decode bug with a one-line fix, judge context, cost):"
run sed -n '1,40p' ../probes/FINDINGS.md
say "Keyless reproduction: the test suite drives the real OpenMinion runtime with a scripted endpoint."
run $PY -m pytest -q ../tests
say "Repo, findings and bug report in the README. Thanks!"
