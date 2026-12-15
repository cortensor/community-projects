"""Run single agent turns N times on the fixture and count outcomes (for BUILDING_BLOCKS_TESTED.md)."""
import collections, sys, time
from spam_sentry.__main__ import load_fixture
from spam_sentry import agent

n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
out = collections.Counter(); secs = []
for i in range(n):
    t = time.time()
    r, v, _ = agent.run("example/repo", 8, ".openminion/agents.json", load_fixture("examples/synthetic.json"), attempts=1)
    secs.append(time.time() - t)
    kind = "ok" if agent.ok(r) else "no-tool-call" if not v else "closure-error" if "closure judgment" in r.text else "error:" + r.text[:60]
    out[kind] += 1
    print(i + 1, kind, f"{secs[-1]:.0f}s", flush=True)
print(dict(out), f"median {sorted(secs)[len(secs)//2]:.0f}s")
