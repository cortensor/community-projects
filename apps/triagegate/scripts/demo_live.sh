#!/usr/bin/env bash
# Real-model run of TriageGate.
#
# Required environment variables (names only; values are never printed):
#   OPENMINION_PROVIDER   e.g. cortensor-portal or custom-openai-compatible
#   OPENMINION_MODEL      e.g. oss-20b
#   provider key          CORTENSOR_API_KEY for cortensor-portal,
#                         OPENAI_COMPATIBLE_API_KEY for custom-openai-compatible.
#                         Set OPENMINION_KEY_VAR to use a different variable name.
# Optional:
#   OPENMINION_BASE_URL   passed to `openminion setup --base-url` when set
#   OPENMINION_AGENT      agent id, passed through to triagegate
#   TRIAGEGATE_SESSION    session id (default demo-live-001)
#   TRIAGEGATE_APPROVE_CLOSE=1   adds --approve-close to the base run
#
# Outputs: out-live/ and out-live-followup/ in the repository root.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python}"
SESSION="${TRIAGEGATE_SESSION:-demo-live-001}"
FOLLOWUP_RULE="From now on, label every issue about approvals as area/permissions."

die() { echo "demo_live: $*" >&2; exit 1; }

[[ -n "${OPENMINION_PROVIDER:-}" ]] || die "set OPENMINION_PROVIDER"
[[ -n "${OPENMINION_MODEL:-}" ]] || die "set OPENMINION_MODEL"

if [[ -n "${OPENMINION_KEY_VAR:-}" ]]; then
  KEY_VAR="$OPENMINION_KEY_VAR"
elif [[ "$OPENMINION_PROVIDER" == "cortensor-portal" ]]; then
  KEY_VAR="CORTENSOR_API_KEY"
else
  KEY_VAR="OPENAI_COMPATIBLE_API_KEY"
fi
[[ "$KEY_VAR" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || die "OPENMINION_KEY_VAR is not a valid variable name"
[[ -n "${!KEY_VAR:-}" ]] || die "set $KEY_VAR (the provider key) in the environment"
export "${KEY_VAR?}"

command -v openminion >/dev/null 2>&1 || die "openminion is not on PATH; run: pip install -r requirements.txt"

# Isolated OpenMinion state and a neutral working directory (design D-9):
# OpenMinion writes the working directory path into the system prompt.
OPENMINION_HOME="$(mktemp -d /tmp/triagegate-home.XXXXXX)"
WORK_DIR="$(mktemp -d /tmp/triagegate-live.XXXXXX)"
export OPENMINION_HOME

cleanup() {
  local status=$?
  for d in out-live out-live-followup; do
    if [[ -d "$WORK_DIR/$d" ]]; then
      rm -rf "${REPO_ROOT:?}/$d"
      cp -R "$WORK_DIR/$d" "$REPO_ROOT/$d"
    fi
  done
  rm -rf "$OPENMINION_HOME" "$WORK_DIR"
  exit "$status"
}
trap cleanup EXIT

mkdir -p "$WORK_DIR/fixtures" "$WORK_DIR/policies"
cp "$REPO_ROOT/fixtures/issues.json" "$WORK_DIR/fixtures/"
cp "$REPO_ROOT/policies/demo.json" "$REPO_ROOT/policies/secret_patterns.json" "$WORK_DIR/policies/"
export PYTHONPATH="$REPO_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
cd "$WORK_DIR"

echo "== provider: $OPENMINION_PROVIDER, model: $OPENMINION_MODEL, key variable: $KEY_VAR (value not shown)"
echo "== openminion $("$PYTHON" -c 'import importlib.metadata as m; print(m.version("openminion"))')"

SETUP_ARGS=(--provider "$OPENMINION_PROVIDER" --model "$OPENMINION_MODEL" --no-chat)
if [[ -n "${OPENMINION_BASE_URL:-}" ]]; then
  SETUP_ARGS+=(--base-url "$OPENMINION_BASE_URL")
fi

echo "== openminion setup"
openminion setup "${SETUP_ARGS[@]}"

echo "== openminion doctor --check-turn"
openminion doctor --check-turn

COMMON=(--issues fixtures/issues.json --policy policies/demo.json
        --patterns policies/secret_patterns.json --session "$SESSION")
BASE_EXTRA=()
if [[ "${TRIAGEGATE_APPROVE_CLOSE:-0}" == "1" ]]; then
  BASE_EXTRA+=(--approve-close)
fi

echo "== run (base)"
"$PYTHON" -m triagegate run "${COMMON[@]}" ${BASE_EXTRA[@]+"${BASE_EXTRA[@]}"} --out out-live/

echo "== verify out-live/"
"$PYTHON" -m triagegate verify out-live/ --issues fixtures/issues.json

echo "== run (follow-up)"
"$PYTHON" -m triagegate run "${COMMON[@]}" --followup "$FOLLOWUP_RULE" \
  --from out-live/ --out out-live-followup/

echo "== verify out-live-followup/"
"$PYTHON" -m triagegate verify out-live-followup/ --issues fixtures/issues.json

echo "== done: outputs in out-live/ and out-live-followup/"
