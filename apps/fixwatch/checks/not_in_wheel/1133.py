"""#1133 Cortensor provider: default session_id=1 makes the doctor session probe pass on an unconfigured config.

Bug signal: probe_provider_session(OpenMinionConfig(), "cortensor") returns status "ok" with no
session configured. Fixed: status is fail or warn.
Source: reporter's snippet adapted (CORTENSOR_* env vars cleared first).
"""
import os
import sys

for k in [k for k in os.environ if k.upper().startswith("CORTENSOR")]:
    del os.environ[k]

from openminion.base.config import OpenMinionConfig
from openminion.services.health.probes import probe_provider_session

r = probe_provider_session(OpenMinionConfig(), "cortensor")
status = str(getattr(r.status, "value", r.status)).lower()
if status == "ok":
    print(f"BUG: {status} | {r.message}")
    sys.exit(1)
if status in ("fail", "warn", "error", "failed", "warning"):
    print(f"FIXED: {status} | {r.message}")
    sys.exit(0)
print(f"unexpected status {status} | {r.message}")
sys.exit(2)
