#!/usr/bin/env bash
# Run any TriageMinion / OpenMinion command in the environment this
# project needs on a sandboxed VM:
#
#   * Strip the sandbox proxy variables. With them present, the SDK's
#     HTTP client corrupts the *local* Ollama URL and every provider call
#     fails instantly ("InvalidURL: Invalid port: ':1]'"). Stripping only
#     HTTP(S)_PROXY is not enough — ALL_PROXY and NO_PROXY (whose value
#     contains bracketed IPv6 entries) must go too. Measured and logged
#     in logs/phase1-real-model.md.
#   * Point OpenMinion at the project-local home (override by exporting
#     OPENMINION_HOME before calling this script).
#
# Usage:
#   scripts/run.sh .venv/bin/python examples/run_triage.py --classifier sdk
#   OPENMINION_HOME=$PWD/.openminion-home-15b scripts/run.sh ...
set -euo pipefail
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY \
      http_proxy https_proxy all_proxy no_proxy
export OPENMINION_HOME="${OPENMINION_HOME:-$PROJECT_ROOT/.openminion-home}"
exec "$@"
