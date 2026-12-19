#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
pip install -r requirements.txt
exec python3 -m uvicorn dryundo.server:app --host 0.0.0.0 --port "${PORT:-8000}"
