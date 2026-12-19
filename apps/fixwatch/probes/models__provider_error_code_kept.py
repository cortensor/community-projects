"""models: a typed provider failure reaches the caller as ProviderError with its code and details.

The echo provider raises LLMCtlError("RATE_LIMITED", ..., details={"request_id": "req-9"}), which is how
the built-in providers report a 429. PASS: Agent.run raises ProviderError with code RATE_LIMITED and
details carrying request_id "req-9". FAIL: another code, lost details, or no ProviderError.
"""
import json
import os
import subprocess
import sys
import time
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))


def na(what):  # exit 3: the API under test does not exist yet (report shows n/a)
    print(f"{what} not in this version")
    sys.exit(3)


init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)
CFG = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")

from openminion import Agent

try:
    from openminion import ProviderError
    from openminion.modules.llm.errors import LLMCtlError
except ImportError:
    na("ProviderError / LLMCtlError")
from openminion.modules.llm.providers.echo import adapter as echo


def limited(self, request, config):
    raise LLMCtlError("RATE_LIMITED", "quota exhausted", details={"request_id": "req-9"})


echo.EchoProvider.complete = limited
try:
    with Agent(session_id="fwprobe") as agent:
        res = agent.run("hello", timeout_seconds=120)
except ProviderError as e:
    d = dict(getattr(e, "details", {}) or {})
    obs = f"code={getattr(e, 'code', None)} details={d}"
    ok = getattr(e, "code", None) == "RATE_LIMITED" and d.get("request_id") == "req-9"
    print(f"{'FIXED' if ok else 'BUG'}: provider error code and details reach the caller; {obs}")
    sys.exit(0 if ok else 1)
except Exception as e:
    print(f"BUG: provider failure escaped as {type(e).__name__}: {str(e)[:150]}")
    sys.exit(1)
print(f"BUG: no ProviderError; run_state={res.run_state} error_code={res.metadata.get('error_code')} text={res.text[:100]!r}")
sys.exit(1)
