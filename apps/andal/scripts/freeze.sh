#!/bin/bash
# Freeze the overnight Portal runs into evidence/, re-derive every number, commit, push, sync the PR fork.
#   bash scripts/freeze.sh            # do it
#   bash scripts/freeze.sh --dry-run  # everything except commit/push/sync
set -euo pipefail
cd "$(dirname "$0")/.."
DRY=${1:-}
A=.venv/Scripts/andal.exe; [ -x "$A" ] || A=.venv/bin/andal

# gemma4 bench (whatever finished; NOTES.md says what is partial)
if [ -d runs/bench/portal-gemma4 ]; then
  E=evidence/portal-gemma4
  cp runs/bench/portal-gemma4/portal-gemma4__*.jsonl runs/bench/portal-gemma4/meta.json "$E"/
  cp runs/ledger-g4.jsonl "$E"/ledger.jsonl
  mkdir -p "$E"/traces && cp runs/traces-g4/*.json "$E"/traces/
  "$A" report "$E" > /dev/null
  "$A" replay "$E"/traces --strict --out "$E"/REPLAY.md > /dev/null
  "$A" verify-ledger "$E"/ledger.jsonl --anchor evidence/ANCHORS.md
fi

# second live trust-gate run
if [ -f runs/trust-gate-2/receipts.jsonl ]; then
  E=evidence/trust-gate-2
  mkdir -p "$E" && cp runs/trust-gate-2/{receipts.jsonl,results.json,REPORT.md} "$E"/ 2>/dev/null || true
  cp runs/ledger-trust.jsonl "$E"/ledger.jsonl
  "$A" verify-ledger "$E"/ledger.jsonl --anchor evidence/ANCHORS.md
fi

# OpenRouter task-level run (N=3)
if [ -d runs/bench/or-gpt-oss-20b-n3 ]; then
  E=evidence/openrouter-gpt-oss-20b-n3
  mkdir -p "$E" && cp runs/bench/or-gpt-oss-20b-n3/*.jsonl runs/bench/or-gpt-oss-20b-n3/meta.json "$E"/ 2>/dev/null || true
  cp runs/ledger-or.jsonl "$E"/ledger.jsonl
  "$A" report "$E" > /dev/null
  "$A" verify-ledger "$E"/ledger.jsonl --anchor evidence/ANCHORS.md
fi

# no secrets, no personal data in anything we are about to publish
if grep -rlE 'ctp_|sk-or-|sk-ant-|hf_[A-Za-z0-9]{20}|Bearer [A-Za-z0-9]{12}' evidence/; then
  echo "secret-looking string in evidence/: stopping" >&2; exit 1
fi

"$A" card evidence/portal-*/ledger.jsonl evidence/trust-gate*/ledger.jsonl --out evidence/PORTAL_CARD.md > /dev/null
.venv/Scripts/python.exe -m pytest -q 2>/dev/null | tail -1 || .venv/bin/python -m pytest -q | tail -1
for d in evidence/*/traces; do "$A" replay "$d" > /dev/null; done
"$A" demo > /dev/null && echo "demo ok"
git status --short | head -30

[ "$DRY" = "--dry-run" ] && { echo "dry run: nothing committed"; exit 0; }
git add -A evidence README.md WHAT_WE_LEARNED.md 2>/dev/null
git commit -q -m "Freeze overnight Portal evidence before submission

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" || echo "nothing new to commit"
git push -q
( cd ../cp-fork && rm -rf apps/andal && mkdir apps/andal && (cd ../andal && git archive HEAD) | tar -x -C apps/andal \
  && rm -rf apps/andal/.github && git add -A apps/andal && { git commit -q -m "andal: freeze evidence before submission" || true; } && git push -q )
# the site: GitHub Pages rebuilds on push; the Vercel copy is deployed from here when the CLI is logged in
python3 scripts/site.py > /dev/null 2>&1 || .venv/Scripts/python.exe scripts/site.py > /dev/null
if command -v vercel > /dev/null && vercel whoami > /dev/null 2>&1; then
  V="${TMPDIR:-${TEMP:-/tmp}}/andal-site"; mkdir -p "$V" && cp -r _site/. "$V"/ && (cd "$V" && vercel deploy --prod --yes > /dev/null) && echo "vercel deployed"
fi
echo "frozen at $(git rev-parse --short HEAD)"
