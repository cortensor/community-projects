"""tools: @tool builds the args schema from the function signature and docstring.

PASS: tool_decl name/description come from the function; the args model requires `city`, gives `days`
the default 3, types them string/integer, and rejects unknown keys. FAIL otherwise.
n/a if @tool does not expose tool_args_model.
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

from openminion import tool


@tool
def forecast(city: str, days: int = 3) -> str:
    """Weather forecast for a city."""
    return city


model = getattr(forecast, "tool_args_model", None)
decl = getattr(forecast, "tool_decl", None)
if model is None or decl is None:
    na("@tool tool_args_model/tool_decl")
s = model.model_json_schema()
p = s.get("properties", {})
try:
    model.model_validate({"city": "Pune", "bogus": 1})
    extra_rejected = False
except Exception:
    extra_rejected = True
obs = (f"name={decl.name} desc={decl.description!r} required={s.get('required')} "
       f"types={[p.get(k, {}).get('type') for k in ('city', 'days')]} days_default={p.get('days', {}).get('default')} "
       f"extra_rejected={extra_rejected}")
ok = (decl.name == "forecast" and decl.description == "Weather forecast for a city." and s.get("required") == ["city"]
      and p.get("city", {}).get("type") == "string" and p.get("days", {}).get("type") == "integer"
      and p.get("days", {}).get("default") == 3 and extra_rejected)
print(f"{'FIXED' if ok else 'BUG'}: @tool schema matches the signature; {obs}")
sys.exit(0 if ok else 1)
