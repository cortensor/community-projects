#!/usr/bin/env bash
# Reproduces the whole flow. The first two steps need no model and no key.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== 1. open pull requests"
pr-conformance list --repo cortensor/community-projects --limit 5

echo
echo "== 2. deterministic checklist for one PR"
pr-conformance check --repo cortensor/community-projects --pr 171

echo
echo "== 3. same check, offline, from the saved fixture"
pr-conformance check --fixture fixtures/pr-171.json

echo
if [ -z "${GROQ_API_KEY:-}${CEREBRAS_API_KEY:-}${OPENROUTER_API_KEY:-}${CORTENSOR_API_KEY:-}${OPENAI_API_KEY:-}" ]; then
  echo "== 4. skipped: no provider key in the environment, so the model turn cannot run"
  exit 0
fi

echo "== 4. full agent review"
pr-conformance review --repo cortensor/community-projects --pr 171
