#!/usr/bin/env bash
# PR Saring runner.
# Sets up the environment the OpenMinion SDK needs and runs the CLI.
#   ./run.sh review OpenMinion/openminion 123 [--post] [--auto-approve]
set -euo pipefail
cd "$(dirname "$0")"

# The SDK's HTTP layer (httpx) mis-parses bracketed IPv6 entries in
# no_proxy ("InvalidURL: Invalid port: ':1]'"). External model requests
# go through the egress proxy either way, so drop those two variables.
unset no_proxy NO_PROXY
export OPENMINION_HOME="$PWD"

if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  # --no-build-isolation: pip's isolated build env unpacks under /tmp,
  # which is a small tmpfs on this machine and runs out of space.
  .venv/bin/pip install -q setuptools
  .venv/bin/pip install -q --no-build-isolation -e .
fi
# Fallback so the CLI works even if the editable install was skipped.
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

# github-models provider: take the key from `gh auth token` when the
# caller did not set one explicitly. The key is never written to disk.
if [ "${PR_SARING_PROVIDER:-pollinations}" = "github-models" ] \
   && [ -z "${OPENAI_COMPATIBLE_API_KEY:-}" ] \
   && [ -z "${PROVIDER_API_KEY:-}" ]; then
  export OPENAI_COMPATIBLE_API_KEY="$(gh auth token)"
fi

exec .venv/bin/python -m pr_saring "$@"
