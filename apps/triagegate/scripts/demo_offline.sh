#!/usr/bin/env bash
set -euo pipefail

echo "This is an offline replay of scripted responses, not a model run."

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python}"
PYTHON="$("$PYTHON" -c 'import sys; print(sys.executable)')"
OUTPUT_ROOT="${1:-./}"
mkdir -p "$OUTPUT_ROOT"
OUTPUT_ROOT="$(cd "$OUTPUT_ROOT" && pwd)"
WORK_DIR="$(mktemp -d "$OUTPUT_ROOT/.triagegate-offline.XXXXXX")"
MOCK_PID=
cleanup() {
  if [[ -n "$MOCK_PID" ]]; then
    kill "$MOCK_PID" 2>/dev/null || true
    wait "$MOCK_PID" 2>/dev/null || true
  fi
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

export OPENMINION_HOME="$WORK_DIR/home"
export OPENAI_COMPATIBLE_API_KEY=mock-not-a-real-key
export OPENMINION_PROVIDER=custom-openai-compatible
export NO_PROXY=127.0.0.1
export no_proxy=127.0.0.1
export PYTHONPATH="$REPO_ROOT/src"
unset OPENMINION_AGENT OPENMINION_CONFIG_ROOT OPENMINION_DATA_ROOT OPENMINION_GENERATED_ROOT MOCK_REPLAY MOCK_LOG MOCK_LOG_BODY
cd "$WORK_DIR"
# Binding to port zero keeps the listener open while discovering the free port.
"$PYTHON" - "$REPO_ROOT/tests/mock" >mock.port <<'PY' &
import sys

sys.path.insert(0, sys.argv[1])
from mock_llm import serve

with serve(0) as server:
    print(server.server_port, flush=True)
    server.serve_forever()
PY
MOCK_PID=$!
for ((attempt = 0; attempt < 100; attempt++)); do
  [[ -s mock.port ]] && break
  kill -0 "$MOCK_PID"
  sleep 0.1
done
read -r PORT <mock.port
"${PYTHON%/*}/openminion" setup --provider "$OPENMINION_PROVIDER" \
  --base-url "http://127.0.0.1:$PORT/v1" --model mock-model --no-chat

ISSUES="$REPO_ROOT/fixtures/issues.json"
COMMON=(--issues "$ISSUES" --policy "$REPO_ROOT/policies/demo.json"
        --patterns "$REPO_ROOT/policies/secret_patterns.json" --session demo-001 --timeout 60)
"$PYTHON" -m triagegate run "${COMMON[@]}" --out "$OUTPUT_ROOT/out"
"$PYTHON" -m triagegate verify "$OUTPUT_ROOT/out" --issues "$ISSUES"
"$PYTHON" -m triagegate run "${COMMON[@]}" --out "$OUTPUT_ROOT/out-followup" \
  --from "$OUTPUT_ROOT/out/" --followup "From now on, label every issue about approvals as area/permissions."
"$PYTHON" -m triagegate verify "$OUTPUT_ROOT/out-followup" --issues "$ISSUES"

"$PYTHON" - "$OUTPUT_ROOT/out" "$OUTPUT_ROOT/out-followup" <<'PY'
import sys
from pathlib import Path

from triagegate.audit import read_audit
from triagegate.models import TriageReport

for directory in map(Path, sys.argv[1:]):
    print(f"\n{directory.name}")
    print(f"{'Issue':<8} {'Category':<10} {'Proposed':<36} {'Applied':<18} Decision")
    report = TriageReport.model_validate_json((directory / "triage_report.json").read_bytes())
    decisions = {record.args["issue_id"]: record for record in read_audit(directory / "audit.jsonl")}
    for item in report.items:
        record = decisions.get(item.issue_id)
        proposed = "close_issue" if item.category == "spam" else ", ".join(item.labels) or "-"
        applied = ", ".join(item.applied_labels) or "-"
        decision = f"{record.decision} ({record.policy_rule})" if record else "-"
        print(f"{item.issue_id:<8} {item.category or '-':<10} {proposed:<36} {applied:<18} {decision}")
PY
