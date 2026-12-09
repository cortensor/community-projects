#!/usr/bin/env bash
set -euo pipefail

echo "=== 1. Offline test suite (no keys, no network) ==="
pytest -q

echo ""
echo "=== 2. Offline MCP policy gate dry-run (openminion==0.1.25) ==="
smokejack gate --trust --dry-run --config examples/agents.example.json -- python fixtures/mcp/tiny_server.py

if [[ -n "${OPENROUTER_API_KEY:-}" && -n "${OPENMINION_SRC:-}" ]]; then
  echo ""
  echo "=== 3. Live doctor run against ${OPENMINION_SRC} ==="
  smokejack doctor \
    --target "${OPENMINION_SRC}" \
    --home-template "${SMOKEJACK_HOME_TEMPLATE:-examples/agents.example.json}" \
    --out smokejack-out/repro-live \
    --no-model || true
else
  echo ""
  echo "Skipping live doctor run (set OPENROUTER_API_KEY and OPENMINION_SRC=/path/to/openminion to run live examples)."
fi
