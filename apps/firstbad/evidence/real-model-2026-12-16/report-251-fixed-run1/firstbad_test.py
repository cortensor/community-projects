import subprocess, sys, os, tempfile, json

home = tempfile.mkdtemp()
os.environ["HOME"] = home
os.environ["USERPROFILE"] = home
os.environ["OPENAI_API_KEY"] = "sk-dummy"
CLOSED = "http://127.0.0.1:9/v1/"

p = subprocess.run([sys.executable, "-m", "openminion", "setup", "--no-chat", "--provider", "openai"],
                   capture_output=True, text=True, env=os.environ, cwd=home, input="\n\n\n\n", timeout=120)
cfg = os.path.join(home, ".openminion", "agents.json")
assert os.path.exists(cfg), "setup did not write config: " + p.stdout + p.stderr

with open(cfg) as f:
    data = json.load(f)


def patch(o):
    if isinstance(o, dict):
        for k, v in list(o.items()):
            if k in ("base_url", "api_base", "endpoint", "baseUrl") and isinstance(v, str):
                o[k] = CLOSED
            else:
                patch(v)
    elif isinstance(o, list):
        for i in o:
            patch(i)


def force_openai(o):
    if isinstance(o, dict):
        for k, v in list(o.items()):
            if k == "openai" and isinstance(v, dict):
                v["base_url"] = CLOSED
            force_openai(v)
        if isinstance(o.get("provider_config_overrides"), dict):
            o["provider_config_overrides"]["base_url"] = CLOSED
    elif isinstance(o, list):
        for i in o:
            force_openai(i)


patch(data)
force_openai(data)
with open(cfg, "w") as f:
    json.dump(data, f)

from openminion import Agent

r = Agent(instructions="You are a test agent.", config_path=cfg).run("hi", timeout_seconds=40)
text = getattr(r, "text", "") or ""
state = getattr(r, "run_state", None)
print("run_state=", state, "text=", repr(text))

provider_failed = "provider failed" in text or "Connection refused" in text or "request failed" in text
assert provider_failed, "provider failure not reproduced (unexpected output): %r" % (text,)
assert state != "completed", "Provider connection failure returned as a successful answer (run_state=completed with error message text, no exception)"
