#!/bin/bash
# Repro: `openminion setup` / `openminion config init` write ./.openminion/agents.json in the current directory,
# while a bare `openminion` reads ~/.openminion/agents.json. Following the README from any directory other than
# HOME ends in "Default config file not found". Offline; uses a throwaway HOME. Needs openminion==0.1.25 on PATH.
set -u
T=$(mktemp -d); export HOME=$T/home; mkdir -p $HOME $T/work; cd $T/work
echo "== openminion config init   (cwd: $PWD)"; openminion config init </dev/null >/dev/null 2>&1; echo "exit $?"
echo "== files written:"; find $T -name agents.json | sed "s#$T#\$T#"
echo "== openminion   (bare launch, no TTY)"; openminion </dev/null 2>&1 | head -3 | sed "s#$T#\$T#g"; echo "exit ${PIPESTATUS[0]}"
echo "== following the hint: OPENAI_API_KEY=x openminion setup --provider openai --model gpt-4.1-mini --no-chat"
OPENAI_API_KEY=x openminion setup --provider openai --model gpt-4.1-mini --no-chat </dev/null >/dev/null 2>&1; echo "exit $?"
echo "== files written:"; find $T -name agents.json | sed "s#$T#\$T#"
echo "== openminion   (bare launch again)"; openminion </dev/null 2>&1 | head -1 | sed "s#$T#\$T#g"; echo "exit ${PIPESTATUS[0]}"
rm -rf $T
