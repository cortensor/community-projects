#!/bin/bash
# Repro: with a valid config and no TTY, `openminion --dir "$PWD"` prints the whole usage text and exits 1 without
# saying what is wrong, while `openminion --add-dir "$PWD"` says it needs a TTY. Offline; throwaway HOME.
# Needs openminion==0.1.25 on PATH.
set -u
T=$(mktemp -d); export HOME=$T/home OPENAI_API_KEY=x; mkdir -p $HOME; cd $HOME
openminion setup --provider openai --model gpt-4.1-mini --no-chat </dev/null >/dev/null 2>&1; echo "== setup in HOME: exit $?"
cd $T; mkdir work; cd work
echo '== openminion --dir "$PWD"   (no TTY)'; openminion --dir "$PWD" </dev/null >$T/out 2>&1; c=$?
echo "first line: $(head -1 $T/out)"; echo "lines: $(wc -l <$T/out)"; echo "last line: $(tail -1 $T/out)"; echo "lines starting with 'openminion: error': $(grep -c '^openminion: error' $T/out)"; echo "exit $c"
echo '== openminion --add-dir "$PWD"   (no TTY)'; openminion --add-dir "$PWD" </dev/null 2>&1 | tail -2 | sed "s#$T#\$T#g"; echo "exit ${PIPESTATUS[0]}"
rm -rf $T
