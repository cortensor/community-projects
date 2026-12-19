#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m garapan_watch.cli --sample --no-model --approve
