import inspect, pathlib, re
import openminion
from openminion import Agent
p = pathlib.Path(openminion.__file__).parent
out = []
src = inspect.getsource(Agent)
for m in re.finditer(r"config_path|config\b.*load|def run\b|def _build|OPENMINION_[A-Z_]+|environ", src):
    s = src.count("\n", 0, m.start())
    out.append(f"{s}:{src.splitlines()[s].strip()[:140]}")
seen = []
for x in out:
    if x not in seen:
        seen.append(x)
msg = " | ".join(seen[:40])
raise AssertionError("diagnostic result.run_state == \"completed\" :: " + msg)
