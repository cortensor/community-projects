#!/usr/bin/env bash
# Rerun a run's errored probes in place until none are left, waiting between
# passes so a free-tier daily token quota can refill.
#   scripts/retry_until_clean.sh <target> <run id> [wait seconds] [max passes]
set -u
target="$1"; run="$2"; wait="${3:-2700}"; passes="${4:-30}"
cd "$(dirname "$0")/.."
db=.gauntlet/gauntlet.db
for ((i = 1; i <= passes; i++)); do
  left=$(sqlite3 "$db" "select count(*) from results where run_id='$run' and status='error'")
  echo "$(date '+%H:%M') pass $i: $left errored probes left in $run"
  [ "$left" -eq 0 ] && exit 0
  .venv/bin/gauntlet run --target "$target" --retry "$run" | tail -1
  left=$(sqlite3 "$db" "select count(*) from results where run_id='$run' and status='error'")
  [ "$left" -eq 0 ] && exit 0
  sleep "$wait"
done
exit 1
