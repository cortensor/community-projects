#!/usr/bin/env bash
# BriefRadar runner — idempotent, resume-friendly.
#
# The sandbox VM gets replaced without warning (three times on
# 2026-11-13/14 alone), killing every process. This wrapper is run by the
# systemd user service `brief-radar.service` (Restart=on-failure), and the
# agent conversation lives in the SDK's on-disk session store, so after a
# restart the SAME session id is resumed instead of starting over.
set -uo pipefail
cd "$(dirname "$0")"

export HOME=/home/hatch
export OPENMINION_HOME="$PWD"
export NO_PROXY=127.0.0.1,localhost
export no_proxy=127.0.0.1,localhost

SESSION="brief-radar-20261114-0400"
LOG="examples/sample-run.txt"
DONE_MARK="examples/.run-complete"

if [ -f "$DONE_MARK" ]; then
  echo "[runner] already complete; nothing to do"
  exit 0
fi

# Ollama lives entirely under $HOME so it survives VM replacement except
# for the process itself — restart it if the API is down.
if ! curl -s -m 3 http://127.0.0.1:11434/api/version >/dev/null; then
  echo "[runner] starting ollama from ~/ollama-dist"
  nohup "$HOME/ollama-dist/bin/ollama" serve >> "$HOME/models/ollama-serve.log" 2>&1 &
  for i in $(seq 1 30); do
    curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null && break
    sleep 2
  done
fi
curl -s -m 300 http://127.0.0.1:11434/api/generate \
  -d '{"model":"qwen2.5:1.5b","prompt":"warm","stream":false,"keep_alive":"120m","options":{"num_predict":1}}' \
  -o /dev/null || true

BRIEF_MTIME_BEFORE=0
[ -f briefs/latest.md ] && BRIEF_MTIME_BEFORE=$(stat -c %Y briefs/latest.md)

echo "RESUME $(date -u '+%F %T UTC') session=$SESSION" >> "$LOG"
.venv/bin/python -u brief_radar.py --session "$SESSION" >> "$LOG" 2>&1
rc=$?
echo "[runner] brief_radar exited rc=$rc $(date -u '+%F %T UTC')" >> "$LOG"

# Completion is asserted from SIDE EFFECTS, not from run_state: a small
# model can return run_state=completed with tool_calls=0 (pure narration —
# measured live, session ...0400). Require (a) both turns completed for the
# pinned session, (b) at least one approval-gated save in this session's
# transcript section, and (c) the brief file actually rewritten during
# this run (mtime newer than at launch).
BRIEF_MTIME_AFTER=0
[ -f briefs/latest.md ] && BRIEF_MTIME_AFTER=$(stat -c %Y briefs/latest.md)
SECTION=$(sed -n "/session=$SESSION/,\$p" "$LOG")
if [ "$(grep -c "run_state=completed session=$SESSION" "$LOG")" -ge 2 ] \
   && printf '%s' "$SECTION" | grep -q "tool=save_brief.*APPROVED" \
   && [ "$BRIEF_MTIME_AFTER" -gt "$BRIEF_MTIME_BEFORE" ]; then
  touch "$DONE_MARK"
  echo "[runner] RUN COMPLETE"
  exit 0
fi
exit 1
