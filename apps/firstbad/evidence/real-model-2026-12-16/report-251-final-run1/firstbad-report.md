# FirstBad report: openminion

Test: `firstbad_test.py`

| | |
| --- | --- |
| Still broken on latest | no (0.1.27) |
| Broke in | 0.1.2 |
| Fixed in | 0.1.5 |
| Affected | >=0.1.2,<0.1.5 |
| Advice | Upgrade to 0.1.5 or later. |

```
0.1.0                                                                       0.1.27
.  .  x     x  .  .        .                 .                                   .
      ^        ^
      broke in 0.1.2
x bug   . ok   ? couldn't run   (blank) not tested
```

## Every release tested

| Release | Verdict | Reason | Seconds |
| --- | --- | --- | --- |
| 0.1.0 | ok | test passed | 31.6 |
| 0.1.1 | ok | test passed | 30.4 |
| 0.1.2 | bug | AssertionError: provider failure reported as completed answer | 78.0 |
| 0.1.4 | bug | AssertionError: provider failure reported as completed answer | 54.6 |
| 0.1.5 | ok | test passed | 41.8 |
| 0.1.6 | ok | test passed | 41.5 |
| 0.1.9 | ok | test passed | 56.1 |
| 0.1.15 | ok | test passed | 62.1 |
| 0.1.27 | ok | test passed | 50.2 |

## Test FirstBad's agent wrote

Symptom: `provider failure reported as completed answer`. Versions of the test: 1.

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

