#!/usr/bin/env bash
# Configure the local OpenMinion provider profiles for ReproMinion.
# Reads everything from environment variables; never writes secrets to disk.
#
#   export OPENAI_COMPATIBLE_BASE_URL=...
#   export OPENAI_COMPATIBLE_MODEL=...
#   export OPENAI_COMPATIBLE_API_KEY=...
#   # optional fallback agent profile (different endpoint/key allowed)
#   export FALLBACK_BASE_URL=...
#   export FALLBACK_MODEL=...
#   export FALLBACK_API_KEY_ENV=TOKENROUTER_API_KEY
#   export TOKENROUTER_API_KEY=...
#   bash scripts/setup_provider.sh
set -euo pipefail

: "${OPENAI_COMPATIBLE_BASE_URL:?set OPENAI_COMPATIBLE_BASE_URL}"
: "${OPENAI_COMPATIBLE_MODEL:?set OPENAI_COMPATIBLE_MODEL}"
: "${OPENAI_COMPATIBLE_API_KEY:?set OPENAI_COMPATIBLE_API_KEY}"

cd "$(dirname "$0")/.."
if [ -f .venv/bin/activate ]; then
  # shellcheck disable=SC1091
  . .venv/bin/activate
fi
export OPENMINION_HOME="${OPENMINION_HOME:-$PWD/.om-home}"
mkdir -p "$OPENMINION_HOME"

openminion setup \
  --provider custom-openai-compatible \
  --base-url "$OPENAI_COMPATIBLE_BASE_URL" \
  --model "$OPENAI_COMPATIBLE_MODEL" \
  --no-chat

if [ -n "${FALLBACK_BASE_URL:-}" ] && [ -n "${FALLBACK_MODEL:-}" ]; then
  openminion setup \
    --agent fallback \
    --provider custom-openai-compatible \
    --base-url "$FALLBACK_BASE_URL" \
    --model "$FALLBACK_MODEL" \
    --no-chat
fi

# `openminion setup --agent fallback ...` switches default_agent to fallback
# and both profiles share OPENAI_COMPATIBLE_API_KEY by default. Restore the
# default agent and, when asked, point the fallback profile at its own key
# variable/base URL/model without touching any secret value.
OPENMINION_FALLBACK_BASE_URL="${FALLBACK_BASE_URL:-}" \
OPENMINION_FALLBACK_MODEL="${FALLBACK_MODEL:-}" \
OPENMINION_FALLBACK_KEY_ENV="${FALLBACK_API_KEY_ENV:-}" \
OPENMINION_PRIMARY_MODEL="${OPENAI_COMPATIBLE_MODEL}" \
python - <<'PY'
import json
import os
from pathlib import Path

home = Path(os.environ["OPENMINION_HOME"])
path = home / ".openminion" / "agents.json"
data = json.loads(path.read_text(encoding="utf-8"))
data["default_agent"] = "openminion"
primary_model = os.environ.get("OPENMINION_PRIMARY_MODEL", "")
primary = data.get("agents", {}).get("openminion")
if isinstance(primary, dict) and primary_model:
    for connection in (primary.get("model_connections") or {}).values():
        if isinstance(connection, dict):
            connection["models"] = [primary_model]
fallback = data.get("agents", {}).get("fallback")
base_url = os.environ.get("OPENMINION_FALLBACK_BASE_URL", "")
model = os.environ.get("OPENMINION_FALLBACK_MODEL", "")
key_env = os.environ.get("OPENMINION_FALLBACK_KEY_ENV", "")
if isinstance(fallback, dict) and base_url and model:
    for connection in (fallback.get("model_connections") or {}).values():
        if not isinstance(connection, dict):
            continue
        connection["models"] = [model]
        overrides = connection.setdefault("provider_config_overrides", {})
        overrides["base_url"] = base_url
        if key_env:
            overrides["api_key_env"] = key_env
        identity = overrides.setdefault("provider_identity", {})
        identity["model_family"] = model.split("/")[-1].split("-")[0]
    agent_overrides = fallback.get("provider_config_overrides")
    if isinstance(agent_overrides, dict):
        agent_overrides["base_url"] = base_url
        agent_overrides["model"] = model
        if key_env:
            agent_overrides["api_key_env"] = key_env
path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(f"agents.json updated: default_agent=openminion fallback={'configured' if fallback else 'none'}")
PY

echo "Provider setup complete under $OPENMINION_HOME."
echo "Export the credential variable(s) in this shell before running:"
echo "  OPENAI_COMPATIBLE_API_KEY (primary)"
[ -n "${FALLBACK_API_KEY_ENV:-}" ] && echo "  ${FALLBACK_API_KEY_ENV} (fallback)"
echo "Next: python -m reprominion demo"
