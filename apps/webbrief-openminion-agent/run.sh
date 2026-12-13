#!/usr/bin/env bash
# Run the WebBrief agent end-to-end.
# no_proxy/NO_PROXY: both cases must be clean or httpx crashes in
# environments whose proxy variables contain bracketed IPv6 entries.
set -euo pipefail
cd "$(dirname "$0")"
export no_proxy="localhost,127.0.0.1"
export NO_PROXY="localhost,127.0.0.1"
export OPENMINION_HOME="$PWD"
export OPENMINION_DATA_ROOT="$PWD/.openminion"
exec python3 agent.py "$@"
