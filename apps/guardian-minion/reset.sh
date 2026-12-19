#!/bin/sh
# Restore Guardian Minion to a clean demo state.
# - calendar.json back to the pristine seed (2 events)
# - removes all runtime outputs (outbox, traces, digest, followups, memory)
# Safe to run any time; the seeded inbox is never touched.
set -eu
cd "$(dirname "$0")"

cp data/calendar.pristine.json data/calendar.json
rm -rf outbox traces
rm -f data/digest.md data/followups.jsonl data/memory.json

echo "reset done: calendar restored, runtime outputs removed"
