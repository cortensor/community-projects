#!/usr/bin/env bash
# One command for everything that needs a real model:
#   1. records the demo (terminal -> demo/demo.mp4, no screen recorder); type `y` once when asked
#   2. runs the other bundled tasks with the same model (not recorded; ALL=0 skips this)
#   3. writes demo/results.md and fills the real-run lines in submission-draft.md
#
#   export GEMINI_API_KEY=...                      # free key from Google AI Studio
#   bash scripts/record_demo.sh
# Other providers: PROVIDER=groq GROQ_API_KEY=... bash scripts/record_demo.sh
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$HERE/.."
OUT="$ROOT/demo"
mkdir -p "$OUT"
export PROVIDER=${PROVIDER:-gemini}
PY=${PY:-python3}
START=$(date +%s)
script -q -e --log-timing "$OUT/timing.txt" --log-out "$OUT/typescript.txt" -c "bash '$HERE/demo.sh'"
$PY "$HERE/render_video.py" "$OUT/typescript.txt" "$OUT/timing.txt" "$OUT/demo.mp4"
if [ "${ALL:-1}" = "1" ]; then
  echo "== running the remaining tasks with $PROVIDER (patches auto-approved; takes a while on a free key) =="
  EXTRA=()
  [ -n "${MODEL:-}" ] && EXTRA+=(--model "$MODEL")
  for t in sat_add8 prio_enc bcd_counter onehot_check lfsr8; do
    (cd "$ROOT/app" && $PY -m simfix run "$t" --provider "$PROVIDER" "${EXTRA[@]}" --yes) || true
  done
fi
$PY "$HERE/summarize_runs.py" --since "$START" --provider "$PROVIDER" --model "${MODEL:-}" \
    --out "$OUT/results.md" --fill "$ROOT/submission-draft.md"
echo
echo "video:   $OUT/demo.mp4"
echo "results: $OUT/results.md (also filled into submission-draft.md)"
