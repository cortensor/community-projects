#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/python demo/vuln_app.py 18099 &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
sleep 1
.venv/bin/python pocvalidator_cli.py \
  --report demo/report_xss.md \
  --poc demo/poc_xss.py \
  --target http://127.0.0.1:18099
.venv/bin/python pocvalidator_cli.py \
  --report demo/report_sqli.md \
  --poc demo/poc_sqli.py \
  --target http://127.0.0.1:18099
