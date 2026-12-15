"""#913 runtime: persist audit events and record kill-switch interventions.

Accepted fix: PR #914 "persist audit events and record kill-switch interventions" (merged 2026-12-01).
What is tested, offline: the real writer. Runtime #1 (APIRuntime from an echo config) calls its
runtime_manager.kill_switch() with no active turns; per #914 that records an aggregate
intervention_issued AuditEvent (trace "runtime:manager:kill") in the durable audit log. A fresh
runtime #2 must read it back. Not proven: per-turn intervention events (needs live turns) and the
brain safety-service kill path.
Bug: the runtime has no durable_audit_log (none, or InMemoryAuditLog), or the kill switch's event is
not read back after restart. Fixed: runtime #2 reads the kill_switch intervention_issued event.
Source: issue text + PR #914 (services/runtime/manager.py _record_kill_audit).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess
from pathlib import Path

from openminion.modules.runtime.audit import InMemoryAuditLog

subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = Path(".openminion/agents.json")
if not cfg.exists():
    print("config init failed")
    sys.exit(3)

from openminion.api.runtime import APIRuntime

TRACE = "runtime:manager:kill"

rt1 = APIRuntime.from_config_path(str(cfg.resolve()))
try:
    log1 = getattr(rt1, "durable_audit_log", None)
    if log1 is None or isinstance(log1, InMemoryAuditLog):
        print(f"BUG: runtime audit log is {type(log1).__name__} (not durable)")
        sys.exit(1)
    manager = getattr(rt1, "runtime_manager", None)
    if manager is None:
        print("runtime has no runtime_manager; cannot drive the kill switch")
        sys.exit(3)
    manager.kill_switch(grace_s=0.5)
finally:
    rt1.close()

rt2 = APIRuntime.from_config_path(str(cfg.resolve()))
try:
    found = [e for _, e in rt2.durable_audit_log.iter_records() if e.trace_id == TRACE]
finally:
    rt2.close()
if found and found[0].kind == "intervention_issued" and found[0].policy_ref == "kill_switch":
    print(f"FIXED: kill_switch wrote intervention_issued; read back after restart via {type(rt2.durable_audit_log).__name__}")
    sys.exit(0)
print(f"BUG: kill_switch intervention not read back after restart: {[(e.kind, e.policy_ref) for e in found]}")
sys.exit(1)
