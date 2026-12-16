import json, os, subprocess, sys
from pathlib import Path

n = [0]
def emit(obs, ok=True):
    n[0] += 1
    print("CHECK " + json.dumps({"id": "d%d" % n[0], "claim": "discovery", "pass": ok,
          "observed": str(obs)[:280], "bug_specific": False, "scope": "here"}), flush=True)

def run(args, t=40):
    try:
        p = subprocess.run([sys.executable, "-m", "openminion"] + args, capture_output=True,
                           text=True, timeout=t, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:
        return -1, "", "EXC %s" % e

home = Path(os.environ.get("HOME", "."))
Path("cand.yaml").write_text("runtime:\n  log_level: WARNING\n")
Path("cand.json").write_text(json.dumps({"runtime": {"log_level": "WARNING"}}, indent=2))

rc, so, se = run(["config", "diff", "--help"])
emit("diffhelp rc=%s out=%s err=%s" % (rc, so.strip()[:160], se.strip()[:60]))
rc, so, se = run(["config", "diff", "cand.yaml"])
emit("diffyaml rc=%s out=%s err=%s" % (rc, so.strip()[:170], se.strip()[:70]))
rc, so, se = run(["config", "diff", "cand.json"])
emit("diffjson rc=%s out=%s err=%s" % (rc, so.strip()[:170], se.strip()[:70]))
rc, so, se = run(["config", "init"])
emit("init rc=%s out=%s err=%s" % (rc, so.strip()[:80], se.strip()[:80]))
found = []
for root, dirs, fs in os.walk(home):
    for f in fs:
        found.append(str((Path(root) / f).relative_to(home)))
emit("files=" + ",".join(found)[:230])
rc, so, se = run(["--version"])
emit("version rc=%s %s" % (rc, so.strip()))
for cand in sorted(home.rglob("agents.json")):
    emit("active=%s" % str(cand.relative_to(home)))
    emit("activebody=%s" % cand.read_text()[:230])
    break
print("DONE")
