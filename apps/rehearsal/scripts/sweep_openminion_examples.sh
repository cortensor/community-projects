#!/usr/bin/env bash
# Run `rehearse check` (no key, no model) over 23 skills from OpenMinion's repo at $COMMIT: the 22 example
# skills in examples/skills/ (the 3 negative fixtures in cli-chat-smoke-invalid/ left out) and docs/skills/blockchain-evm.
# Usage: scripts/sweep_openminion_examples.sh [output.md]
set -euo pipefail
COMMIT="${OPENMINION_COMMIT:-737d4797b5b2ab8218ef29bc6d8e0445924073de}"   # openminion/openminion main, 2026-12-10
OUT="${1:-docs/sweep-openminion-examples.md}"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/rehearsal-sweep.XXXXXX")"
PATHS=(
  docs/skills/blockchain-evm
  examples/skills/api-account-create-post-share examples/skills/api-account-publish-share
  examples/skills/browser-pinchtab-quick examples/skills/browser-playwright-login
  examples/skills/cli-chat-smoke/api-post examples/skills/cli-chat-smoke/debug
  examples/skills/cli-chat-smoke/plan examples/skills/cli-chat-smoke/web-research
  examples/skills/commerce-order-care examples/skills/exec-safe-workspace examples/skills/hello
  examples/skills/ops-incident-handoff examples/skills/ops-linux-diagnostics examples/skills/perf-profile-basic
  examples/skills/plan-checkpoints examples/skills/react-status-ack examples/skills/repository-delivery
  examples/skills/research-brief-brave examples/skills/security-researcher-local-lab
  examples/skills/security-researcher-offline examples/skills/security-researcher-readonly
  examples/skills/security-reviewer-readonly
)
DIRS=()
for p in "${PATHS[@]}"; do
  d="$WORK/$(echo "$p" | sed -E 's#^(examples|docs)/skills/##; s#/#--#g')"
  mkdir -p "$d"
  curl -fsSL "https://raw.githubusercontent.com/openminion/openminion/$COMMIT/$p/SKILL.md" -o "$d/SKILL.md"
  DIRS+=("$d")
done
echo "fetched ${#DIRS[@]} skills at $COMMIT into $WORK" >&2
rehearse check "${DIRS[@]}" --markdown "$OUT" --out-dir .rehearsal/checks
echo "openminion commit: $COMMIT" >> "$OUT"
