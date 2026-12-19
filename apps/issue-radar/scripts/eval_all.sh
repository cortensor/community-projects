#!/bin/sh
# Background evaluation run: 12 real issues from the snapshot, free-tier provider.
set -eu
cd "$(dirname "$0")/.."
PY=".venv/bin/python"
mkdir -p var/requests artifacts
rm -f var/eval-provider-calls.jsonl
"$PY" -u tools/pollinations_proxy.py --port 8765 \
  --log var/eval-provider-calls.jsonl --dump-dir var/requests > var/eval-proxy.log 2>&1 &
PROXY_PID=$!
echo "proxy pid $PROXY_PID"
i=0
while [ $i -lt 20 ]; do
  if "$PY" - <<'EOF' >/dev/null 2>&1
import urllib.request
urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=2)
EOF
  then break; fi
  sleep 1
  i=$((i+1))
done
PYTHONPATH=src "$PY" -u -m issue_radar.cli \
  --config config/agents.json --db var/eval.db --out artifacts \
  triage --snapshot examples/snapshot.json --limit 12
echo "=== eval run finished ==="
kill $PROXY_PID 2>/dev/null || true
