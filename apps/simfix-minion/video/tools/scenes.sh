#!/usr/bin/env bash
# One scene of the demo, typed out like a person at a terminal. Used by make_clips.sh.
#   bash scenes.sh <scene-id>
# PROVIDER/MODEL only matter for scene 04_real_run (needs the user's own key in the environment).
set -u
cd "$(dirname "$0")/../../app"
PY=${PY:-python3}
type_cmd() {  # print a green prompt and "type" the command, then run it
  printf '\033[1;32m$ \033[0m'
  local s="$*" i
  for ((i=0; i<${#s}; i++)); do printf '\033[1;32m%s\033[0m' "${s:i:1}"; sleep 0.04; done
  printf '\n'; sleep 0.4
}
run() { type_cmd "$*"; "$@"; sleep 1.5; }
case "$1" in
  02_tasks)       run $PY -m simfix tasks ;;
  03_spec)        run cat ../tasks/gray_code/spec.md ;;
  03b_dut)        run cat ../tasks/gray_code/dut.v ;;
  04_real_run)    EXTRA=(); [ -n "${MODEL:-}" ] && EXTRA+=(--model "$MODEL")
                  run $PY -m simfix run gray_code --provider "${PROVIDER:?set PROVIDER, e.g. gemini}" "${EXTRA[@]}" ;;
  04m_mock_run)   run $PY -m simfix run gray_code --provider mock ;;
  05_decline)     run $PY -m simfix run onehot_check --provider "${PROVIDER:-mock}" --deny
                  run cat ../tasks/onehot_check/dut.v ;;
  06_findings)    run sed -n '1,40p' ../probes/FINDINGS.md ;;
  07_pytest)      run $PY -m pytest -q ../tests ;;
  07b_new)        rm -rf /tmp/my_adder
                  run $PY -m simfix new /tmp/my_adder --dut ../tasks/sat_add8/dut.v --tb ../tasks/sat_add8/tb.v --title my_adder ;;
  *) echo "unknown scene $1"; exit 2 ;;
esac
