"""models: a provider that raises the public ProviderError keeps its code (e.g. AUTH_ERROR).

openminion.ProviderError(message, code=..., details=...) is the public provider error type. The echo
provider raises ProviderError("bad key", code="AUTH_ERROR", details={"request_id": "req-9"}).
PASS: Agent.run raises ProviderError with code AUTH_ERROR and the provider was called once (auth
failures are not retryable). FAIL: the code is replaced (e.g. by PROVIDER_ERROR) or the call is retried.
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
except ImportError:
    na("openminion.ProviderError")
from openminion.modules.llm.providers.echo import adapter as echo

calls = []


def bad_key(self, request, config):
    calls.append(1)
    raise ProviderError("bad key", code="AUTH_ERROR", details={"request_id": "req-9"})


echo.EchoProvider.complete = bad_key
try:
    with Agent(session_id="fwprobe") as agent:
        res = agent.run("hello", timeout_seconds=120)
except ProviderError as e:
    obs = f"caller code={getattr(e, 'code', None)} details={dict(getattr(e, 'details', {}) or {})} provider_calls={len(calls)}"
    ok = getattr(e, "code", None) == "AUTH_ERROR" and len(calls) == 1
    print(f"{'FIXED' if ok else 'BUG'}: ProviderError code from the provider reaches the caller; {obs}")
    sys.exit(0 if ok else 1)
except Exception as e:
    print(f"BUG: provider failure escaped as {type(e).__name__}: {str(e)[:150]}")
    sys.exit(1)
print(f"BUG: no ProviderError; run_state={res.run_state} text={res.text[:100]!r} provider_calls={len(calls)}")
sys.exit(1)
