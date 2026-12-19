#!/bin/bash
# Run every check in JUDGES.md, offline and without keys, and print one PASS/FAIL table.
#   uv venv --python 3.12 && uv pip install -e ".[dev]" && bash scripts/judge_check.sh
cd "$(dirname "$0")/.."
A=.venv/bin/andal; [ -x "$A" ] || A=.venv/Scripts/andal.exe
P=.venv/bin/python; [ -x "$P" ] || P=.venv/Scripts/python.exe
T=$(mktemp -d)
fails=0
check() {  # check "<what>" "<expected text in the output>" <command...>
  local what=$1 want=$2; shift 2
  if out=$("$@" 2>&1) && grep -qF -- "$want" <<<"$out"; then
    printf '| PASS | %s |\n' "$what"
  else
    printf '| FAIL | %s |\n' "$what"; fails=$((fails + 1))
    tail -3 <<<"$out" | sed 's/^/    /' >&2
  fi
}
echo "| result | check (JUDGES.md) |"
echo "|---|---|"
check "offline test suite" " passed" "$P" -m pytest -q
check "andal demo recomputes every live number" "Every number above was recomputed" "$A" demo
check "Portal oss-20b: calls delivered 6/24 -> 13/16" "raw 6/24" "$A" demo
check "Portal gemma4: every rescue replays byte-identical (37/37)" "identical to the one delivered live: 37/37" "$A" replay evidence/portal-gemma4/traces
check "Portal failover chain replays byte-identical (2/2)" "identical to the one delivered live: 2/2" "$A" replay evidence/portal-v2/traces
check "strict-mode counterfactual on gemma4 (26/37)" "Andal, strict | 26/37" "$A" replay evidence/portal-gemma4/traces --strict
for l in evidence/*/ledger.jsonl; do
  check "ledger hash chain and published anchors: $l" "OK" "$A" verify-ledger "$l" --check-anchors evidence/ANCHORS.md
done
check "trust-gate receipts verify (12)" "True" "$P" -c "from andal.trust import verify_receipts; print(verify_receipts('evidence/trust-gate/receipts.jsonl'))"
check "mixed-family trust panel: 10/12" "Panel correct 10/12" "$P" examples/trust_gate_mix.py evidence/trust-gate evidence/trust-gate-haiku portal/oss-20b portal/gemma4 claude-haiku
check "fuzz: 0 unsafe promotions, 0 crashes" "promoted 0, crashes 0" "$A" fuzz --corpus evidence/portal-gemma4/traces evidence/portal-v2/traces --out "$T/fuzz.md"
check "explain: OpenRouter failures are all HTTP 402" "provider billing error (HTTP 402) inside the turn x7" "$A" explain evidence/openrouter-gpt-oss-20b-n3/gpt-oss-20b__andal.jsonl --ledger evidence/openrouter-gpt-oss-20b-n3/ledger.jsonl
check "control arm: Claude Haiku 16/21 -> 19/21" "19/21" cat evidence/claude-haiku-control-n3/REPORT.md
# lint exits 1 when it finds something (that is what fails a CI job), so read its output, not its status
check "lint catches the broken agent (3 findings)" "3 finding(s)" bash -c "\"$A\" lint examples/lint_demo || true"
check "reliability cards build from the ledgers" "## portal/oss-20b" "$A" card evidence/portal-oss-20b-t900/ledger.jsonl evidence/portal-v2/ledger.jsonl
rm -rf "$T"
echo
[ "$fails" -eq 0 ] && echo "All checks passed." || { echo "$fails check(s) failed."; exit 1; }
