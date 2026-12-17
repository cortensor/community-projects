import json, os, tempfile

URL = "http://127.0.0.1:9/v1/"
prov = {"base_url": URL, "api_key": "sk-test", "model": "test-model"}
agent_cfg = {
    "provider": "openai",
    "model": "test-model",
    "model_connections": {
        "main": {
            "provider": "openai",
            "model": "test-model",
            "provider_config_overrides": dict(prov),
        }
    },
}
cfg = {
    "agents": {"openminion": dict(agent_cfg)},
    "providers": {"openai": dict(prov)},
    "system": {"providers": {"openai": dict(prov)}},
}

d = tempfile.mkdtemp()
os.environ["OPENAI_API_KEY"] = "sk-test"
path = os.path.join(d, "config.json")
with open(path, "w") as f:
    json.dump(cfg, f)

from openminion import Agent

r = Agent(instructions="You are a test agent.", config_path=path).run(
    "hi", timeout_seconds=40
)
text = str(getattr(r, "text", "") or "")
state = getattr(r, "run_state", None)
print("STATE", state, repr(text))
if "provider failed" in text or "Connection refused" in text:
    assert state != "completed", (
        "provider connection failure returned as successful answer "
        "(run_state=completed, no exception): " + text
    )
else:
    raise RuntimeError("unexpected result: %r %r" % (state, text))
