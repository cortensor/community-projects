"""#486 api: POST requests lose their query string (POST /v1/tasks?agent_id=... -> agent_id_required).

Bug signal: _OpenMinionAPIHandler.do_POST calls dispatch_request without the request's query string.
Fixed: dispatch_request receives query="agent_id=agent-1" for POST /v1/tasks?agent_id=agent-1.
Fix PR: #507 (merged to dev 2026-11-04).
Source: written from fix PR 507 tests (handler driven in-process with a mocked dispatch, no socket).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import io
import json
from http import HTTPStatus
from unittest import mock

from openminion.api.server import app
from openminion.api.server.app import _OpenMinionAPIHandler

raw = json.dumps({"message": "hello"}).encode()
h = object.__new__(_OpenMinionAPIHandler)
h.path = "/v1/tasks?agent_id=agent-1"
h.headers = {"Accept": "application/json", "X-Request-ID": "req-q", "Content-Length": str(len(raw)),
             "Content-Type": "application/json"}
h.rfile, h.wfile = io.BytesIO(raw), io.BytesIO()
h.config_path, h.runtime, h.runtime_bootstrap_error = "cfg.json", None, None
h._write_json = mock.Mock()
with mock.patch.object(app, "dispatch_request", return_value=(HTTPStatus.OK, {"ok": True})) as dispatch:
    _OpenMinionAPIHandler.do_POST(h)
if dispatch.call_count != 1:
    print(f"setup: dispatch_request called {dispatch.call_count} times; write_json={h._write_json.call_args}")
    sys.exit(3)
args, kwargs = dispatch.call_args
if args[:2] != ("POST", "/v1/tasks"):
    print(f"setup: unexpected dispatch args {args}")
    sys.exit(3)
query = kwargs.get("query")
if query != "agent_id=agent-1":
    print(f"BUG: do_POST dispatched /v1/tasks with query={query!r} (query string dropped)")
    sys.exit(1)
print(f"FIXED: do_POST dispatched query={query!r}")
sys.exit(0)
