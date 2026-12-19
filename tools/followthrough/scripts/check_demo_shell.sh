#!/usr/bin/env bash
# Runs demo/run.sh with a stand-in `docker` on PATH and checks the calls it makes, so the script's own shell code
# is tested under whichever bash runs this file. CI runs it under bash 3.2 (the macOS /bin/bash), where `set -u`
# and empty argument lists fail differently from bash 5. No Docker, network or key is needed.
set -eu
cd "$(dirname "$0")/.."
echo "check_demo_shell: bash $BASH_VERSION"
stub=$(mktemp -d)
trap 'rm -rf "$stub"' EXIT
cat > "$stub/docker" <<'STUB'
#!/bin/sh
echo "$*" >> "$DEMO_STUB_LOG"
STUB
chmod +x "$stub/docker"
DEMO_STUB_LOG="$stub/calls"
export DEMO_STUB_LOG

expect() {  # expect <label> <pattern>: one logged docker call matches the extended regex
  grep -Eq -- "$2" "$DEMO_STUB_LOG" || { echo "check_demo_shell: FAIL $1 (calls below)"; cat "$DEMO_STUB_LOG"; exit 1; }
}

# 1. No arguments: build, run offline with the image's default command, then remove the image.
: > "$DEMO_STUB_LOG"
PATH="$stub:$PATH" bash demo/run.sh
expect "build" '^build --quiet --file demo/Dockerfile --tag followthrough-demo:run-[0-9]+ \.$'
expect "run offline" '^run --rm --network none .*followthrough-demo:run-[0-9]+$'
expect "clean up" '^rmi -f followthrough-demo:run-[0-9]+$'

# 2. Arguments are passed through to the container unchanged.
: > "$DEMO_STUB_LOG"
PATH="$stub:$PATH" bash demo/run.sh sweep --fixture --lang ms
expect "arguments" '^run --rm --network none .*followthrough-demo:run-[0-9]+ sweep --fixture --lang ms$'

# 3. FOLLOWTHROUGH_DEMO_KEEP=1 keeps the image.
: > "$DEMO_STUB_LOG"
FOLLOWTHROUGH_DEMO_KEEP=1 PATH="$stub:$PATH" bash demo/run.sh
if grep -q '^rmi' "$DEMO_STUB_LOG"; then echo "check_demo_shell: FAIL keep (image removed)"; exit 1; fi

# 4. Without docker the script stops with exit code 2 and a message.
mkdir "$stub/nodocker"
ln -s "$(command -v dirname)" "$stub/nodocker/dirname"
rc=0
PATH="$stub/nodocker" "$BASH" demo/run.sh 2>"$stub/err" || rc=$?
[ "$rc" = 2 ] && grep -q "Docker is required" "$stub/err" || { echo "check_demo_shell: FAIL no-docker rc=$rc"; exit 1; }

echo "check_demo_shell: ok"
