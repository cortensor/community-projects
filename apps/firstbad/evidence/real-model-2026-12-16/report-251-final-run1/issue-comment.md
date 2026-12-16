I checked this against 9 of 28 releases of `openminion` with [FirstBad](https://github.com/Investorquab/firstbad).

- **Still broken on latest:** no (0.1.27)
- **Broke in:** 0.1.2
- **Fixed in:** 0.1.5
- **Affected:** >=0.1.2,<0.1.5
- **Advice:** Upgrade to 0.1.5 or later.

<details><summary>Test used</summary>

```python
import os, sys, tempfile, subprocess, glob, json

home = tempfile.mkdtemp()
os.environ["OPENMINION_HOME"] = home
os.environ["OPENAI_API_KEY"] = "sk-dummy"
BASE = "http://127.0.0.1:9/v1/"

p = subprocess.run(
    [sys.executable, "-m", "openminion", "setup", "--provider", "openai",
     "--base-url", BASE, "--model", "gpt-4o-mini", "--no-chat"],
    env=dict(os.environ), capture_output=True, text=True, timeout=120,
)
cfgs = [f for f in glob.glob(os.path.join(home, "**", "*"), recursive=True)
        if os.path.isfile(f) and f.endswith((".json", ".yaml", ".yml", ".toml"))]
print("setup rc", p.returncode, p.stdout[-500:], p.stderr[-500:])
print("files", cfgs)

# Rewrite every endpoint in the config(s) to the closed port.
def fix(o):
    if isinstance(o, dict):
        for k, v in list(o.items()):
            if k in ("base_url", "api_base", "endpoint") and isinstance(v, str):
                o[k] = BASE
            else:
                fix(v)
    elif isinstance(o, list):
        for i in o:
            fix(i)

cfg = None
for f in cfgs:
    if f.endswith(".json"):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        if isinstance(d, dict) and ("agents" in d or "providers" in d):
            fix(d)
            json.dump(d, open(f, "w"), indent=2)
            cfg = f
print("cfg", cfg)

from openminion import Agent

raised = False
try:
    r = Agent(instructions="You are a test agent.", config_path=cfg).run("hi", timeout_seconds=40)
except Exception as e:
    raised = True
    print("raised", type(e), e)
if not raised:
    print(r.run_state, repr(r.text))
    assert r.run_state != "completed", "provider failure reported as completed answer"
```

</details>
