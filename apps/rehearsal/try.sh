#!/usr/bin/env bash
# Try Rehearsal in a few minutes, with no key and no account: nothing is sent to a model.
#
#   ./try.sh                 the free check, a replay of a recorded live run that PASSED, and `rehearse admit`
#                            switching that skill on in a throwaway OpenMinion home (yours is never touched)
#   ./try.sh --all           the same, plus replays of the two recorded live runs that FAIL (a minute each)
#   ./try.sh --install-only  only install Rehearsal into .venv (a GitHub Codespace does this for you)
#
# Needs macOS or Linux with Python 3.11 or newer, or a GitHub Codespace (one click, from the README).
# The first run installs Rehearsal and its dependencies, openminion 0.1.26 among them, into .venv.
set -euo pipefail
cd "$(dirname "$0")"

all=0 install_only=0
for arg in "$@"; do
  case "$arg" in
    --all) all=1 ;;
    --install-only) install_only=1 ;;
    -h | --help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "try.sh: unknown option $arg (see ./try.sh --help)" >&2; exit 2 ;;
  esac
done

if [ -t 1 ]; then bold=$'\033[1m' dim=$'\033[2m' off=$'\033[0m'; else bold='' dim='' off=''; fi
step() { printf '\n%s== %s%s\n' "$bold" "$*" "$off"; }
note() { printf '%s%s%s\n' "$dim" "$*" "$off"; }
run() { printf '%s$ %s%s\n' "$bold" "$*" "$off"; "$@"; }

# Install once, into .venv next to this script.
if ! .venv/bin/rehearse --version >/dev/null 2>&1; then
  py=""
  for candidate in python3.12 python3.11 python3.13 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      py=$candidate
      break
    fi
  done
  if [ -z "$py" ]; then
    echo "Rehearsal needs Python 3.11 or newer (found: $(python3 --version 2>&1 || echo 'no python3'))." >&2
    echo "Or try it in your browser: https://codespaces.new/Nailer/rehearsal?quickstart=1" >&2
    exit 1
  fi
  step "Installing Rehearsal and openminion 0.1.26 into .venv with $("$py" --version) (once; a minute or two)"
  if ! "$py" -m venv .venv; then
    echo "Could not create .venv. On Debian or Ubuntu: sudo apt install python3-venv, then run ./try.sh again." >&2
    exit 1
  fi
  # --prefer-binary: on Intel Macs the newest `cryptography` (an openminion dependency) has no wheel and would
  # be compiled from Rust source; this takes the newest version that has one (48.0.1 on 18 Dec 2026).
  .venv/bin/python -m pip install --quiet --disable-pip-version-check --prefer-binary -e .
fi
PATH="$PWD/.venv/bin:$PATH"
note "$(rehearse --version)"
if [ "$install_only" = 1 ]; then
  echo "Installed. Run ./try.sh to try it."
  exit 0
fi

runs=".rehearsal/try/$(date +%Y%m%d-%H%M%S)"   # this try's run folders, so step 3 finds its own report

step "1 of 3 · The free check: no key, no model, a few seconds"
note "What OpenMinion keeps from each skill file, and how much of it reaches the model when the skill is picked:"
note "OpenMinion's own example skill, our revised copy of it, and a short skill written to fit."
run rehearse check examples/skills/plan-checkpoints examples/skills/plan-checkpoints-revised \
  examples/skills/release-notes-compact

if [ "$all" = 1 ]; then
  step "Extra · Replay the two recorded live runs that FAIL (about a minute each)"
  note "OpenMinion's own example skill, then our revised copy (Cerebras gpt-oss-120b, 15 Dec 2026)."
  note "A replay runs the real OpenMinion runtime against the recorded model replies: no key, no network."
  run rehearse replay examples/rehearsals/plan-checkpoints.yaml examples/recordings/plan-checkpoints.jsonl \
    --out-dir "$runs"
  run rehearse replay examples/rehearsals/plan-checkpoints-revised.yaml \
    examples/recordings/plan-checkpoints-revised.jsonl --out-dir "$runs"
fi

step "2 of 3 · Replay a live run that PASSED (about a minute)"
note "The short skill, rehearsed live on 16 Dec 2026 (Cerebras gpt-oss-120b): 8 practice requests, 4 that"
note "should use it and 4 that should not. The replay runs the real OpenMinion runtime against the recorded"
note "model replies (no key, no network) and says whether it got the same result as the live run."
run rehearse replay examples/rehearsals/release-notes-compact.yaml examples/recordings/release-notes-compact.jsonl \
  --out-dir "$runs"
set -- "$runs"/*-release-notes-compact/report.json
report=$1

step "3 of 3 · admit: a passing rehearsal switches the skill on"
note "In a throwaway OpenMinion home made for this, so your own OpenMinion is never touched."
home="$(mktemp -d)"
trap 'rm -rf "$home"' EXIT
export OPENMINION_HOME="$home" OPENMINION_DATA_ROOT="$home"
run rehearse admit "$report" --yes
note "What OpenMinion now says about the skill:"
openminion skill show release-notes-compact | grep -E '"(skill_id|status|version_hash)"'

step "That was Rehearsal"
cat <<'EOF'
Now try your own skill (a folder with a SKILL.md):

  source .venv/bin/activate
  rehearse check path/to/your-skill        # free, no key: what reaches the model
  rehearse init path/to/your-skill         # writes path/to/your-skill/rehearsal.yaml: edit its practice requests
  rehearse ping --provider cerebras        # needs one free provider key in .env (copy .env.example)
  rehearse run path/to/your-skill/rehearsal.yaml --provider cerebras

What it found in OpenMinion, with the evidence: docs/FINDINGS.md. Everything else: README.md.
EOF
