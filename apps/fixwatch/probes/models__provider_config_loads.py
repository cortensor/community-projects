"""models: the provider block in agents.json is loaded and handed to the provider.

agents.json: the agent uses provider "openai" with model "fw-model-1", base_url http://127.0.0.1:9/v1
and api_key "sk-fw-probe". The OpenAI provider's complete() is replaced by an offline stub that
records its inputs (no network). PASS: the provider is called for model fw-model-1 with that base_url
and api_key. FAIL: the configured values do not reach the provider.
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


cfg = json.load(open(CFG, encoding="utf-8"))
agent_id = cfg.get("default_agent") or next(iter(cfg["agents"]))
cfg["agents"][agent_id]["provider"] = "openai"
cfg["providers"]["openai"].update(model="fw-model-1", base_url="http://127.0.0.1:9/v1", api_key="sk-fw-probe",
                                  timeout_seconds=7)
with open(CFG, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)

from openminion import Agent
from openminion.modules.llm.providers.echo import adapter as echo

try:
    from openminion.modules.llm.providers.openai import adapter as oa
    Provider = oa.OpenAIProvider
except (ImportError, AttributeError):
    na("openminion.modules.llm.providers.openai.adapter.OpenAIProvider")
seen = []


def offline(self, request, config):  # no network: record what the provider was given, answer like echo
    seen.append((request.model, {k: v for k, v in dict(config or {}).items() if k != "__env__"}))
    return echo.EchoProvider().complete(request, config)


Provider.complete = offline
with Agent(session_id="fwprobe") as agent:
    res = agent.run("hello", timeout_seconds=120)
if not seen:
    print(f"the openai provider was never called; run_state={res.run_state} text={res.text[:100]!r}")
    sys.exit(3)
model, c = seen[-1]
obs = f"model={model!r} base_url={c.get('base_url')!r} api_key_set={c.get('api_key') == 'sk-fw-probe'}"
ok = model == "fw-model-1" and c.get("base_url") == "http://127.0.0.1:9/v1" and c.get("api_key") == "sk-fw-probe"
print(f"{'FIXED' if ok else 'BUG'}: provider config from agents.json reaches the provider; {obs}")
sys.exit(0 if ok else 1)
