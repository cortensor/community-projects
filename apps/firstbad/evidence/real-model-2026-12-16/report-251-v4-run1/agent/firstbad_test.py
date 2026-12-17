import json, os, tempfile

home = tempfile.mkdtemp()
os.environ["HOME"] = home
os.environ["USERPROFILE"] = home
os.environ.setdefault("OPENAI_API_KEY", "sk-test")

BASE = "http://127.0.0.1:9/v1/"
prov = {"base_url": BASE, "api_key": "sk-test"}
cfg = {
    "default_agent": "openminion",
    "agents": {
        "openminion": {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "model_connections": {
                "openai": {
                    "provider": "openai",
                    "models": ["gpt-4o-mini"],
                    "provider_config_overrides": dict(prov),
                }
            },
        }
    },
    "providers": {"openai": dict(prov)},
    "system": {"providers": {"openai": dict(prov)}},
}
cfg_path = os.path.join(home, "openminion.json")
with open(cfg_path, "w") as f:
    json.dump(cfg, f)

from openminion import Agent

agent = Agent(instructions="You are a test agent.", config_path=cfg_path)
try:
    r = agent.run("hi", timeout_seconds=40)
except Exception as exc:
    name = type(exc).__name__.lower()
    if any(k in name for k in ("provider", "timeout", "connection", "runfailed", "agenterror")):
        print("correct: typed error raised:", type(exc).__name__)
        raise SystemExit(0)
    raise

text = str(getattr(r, "text", "") or "")
state = getattr(r, "run_state", None)
print(state, repr(text))
if "provider failed" in text.lower() or "connection refused" in text.lower():
    assert state not in ("completed", "success", "succeeded"), (
        "Provider connection failure returned as completed answer with no exception"
    )
else:
    raise RuntimeError("unexpected result, provider failure not reproduced: %r %r" % (state, text))
