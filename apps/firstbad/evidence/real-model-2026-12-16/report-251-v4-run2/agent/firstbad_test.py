import json
import os
import tempfile

os.environ.setdefault("OPENAI_API_KEY", "sk-test")

from openminion import Agent

BASE = "http://127.0.0.1:9/v1/"
AGENT_ID = "openminion"

prov = {
    "model": "gpt-4.1-mini",
    "api_key": "sk-test",
    "base_url": BASE,
    "timeout_seconds": 5,
}

cfg = {
    "default_agent": AGENT_ID,
    "agents": {
        AGENT_ID: {
            "model_connections": {
                "default": {
                    "provider": "openai",
                    "model": "gpt-4.1-mini",
                    "provider_config_overrides": dict(prov),
                }
            }
        }
    },
    "providers": {"openai": dict(prov)},
    "system": {"providers": {"openai": dict(prov)}},
}

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    os.environ["HOME"] = d
    os.environ["USERPROFILE"] = d

    agent = Agent(instructions="You are a test agent.", config_path=path)
    try:
        r = agent.run("hi", timeout_seconds=40)
    except Exception as exc:
        # Correct behaviour: a typed provider error is raised.
        name = type(exc).__name__.lower()
        msg = str(exc).lower()
        if "provider" in name or "connection" in name or "refused" in msg or "provider" in msg:
            raise SystemExit(0)
        raise
    finally:
        agent.close()

    text = str(getattr(r, "text", "") or "")
    state = getattr(r, "run_state", None)
    failed_text = "provider failed" in text.lower() or "connection refused" in text.lower()
    if state == "completed" and failed_text:
        raise AssertionError("Provider connection failure returned as run_state=completed with error text as the answer, no exception: " + repr(text))
