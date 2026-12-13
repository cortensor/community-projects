#!/usr/bin/env bash
# Records each demo scene in a real terminal (`script`) and renders it to video/clips/<scene>.mp4
# plus a still in video/stills/<scene>.png. No screen recorder, no microphone.
#   bash video/tools/make_clips.sh                 # all keyless scenes
#   export GEMINI_API_KEY=...; PROVIDER=gemini bash video/tools/make_clips.sh 04_real_run
# For 04_real_run the approval prompt appears; type y and Enter (that keystroke is in the clip).
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"; V="$HERE/.."
mkdir -p "$V/clips" "$V/stills" "$V/raw"
PY=${PY:-python3}
SCENES=("$@"); [ ${#SCENES[@]} -eq 0 ] && SCENES=(02_tasks 03_spec 03b_dut 04m_mock_run 05_decline 07_pytest 07b_new)
for s in "${SCENES[@]}"; do
  echo "== $s"
  if [ "$s" = 04m_mock_run ] && [ ! -t 0 ]; then FEED="(sleep 14; printf 'y\n')"; else FEED=""; fi
  if [ -n "$FEED" ]; then
    eval "$FEED" | script -q -e --log-timing "$V/raw/$s.timing" --log-out "$V/raw/$s.typescript" -c "bash '$HERE/scenes.sh' $s" >/dev/null
  else
    script -q -e --log-timing "$V/raw/$s.timing" --log-out "$V/raw/$s.typescript" -c "bash '$HERE/scenes.sh' $s"
  fi
  $PY "$HERE/render_clip.py" "$V/raw/$s.typescript" "$V/raw/$s.timing" "$V/clips/$s.mp4" --still "$V/stills/$s.png"
done
