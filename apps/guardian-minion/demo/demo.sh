#!/usr/bin/env bash
# Record the credential-free echo demo (used for the demo video's dry run).
# Usage: ./demo/demo.sh   (from the repo root)
set -euo pipefail
cd "$(dirname "$0")/.."
./run.sh --auto-approve
echo "--- outbox ---"
ls outbox/
echo "--- digest ---"
cat data/digest.md
echo "--- latest trace ---"
ls -t traces/*.jsonl | head -1 | xargs cat
