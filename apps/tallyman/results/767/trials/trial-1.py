import json, os, subprocess, sys
from pathlib import Path

counter = [0]

def emit(observed, claim="discovery", ok=True, scope="here"):
    counter[0] += 1
    rec = {"id": "d%d" % counter[0], "claim": claim, "pass": ok,
           "observed": str(observed)[:300], "bug_specific": False, "scope": scope}
    print("CHECK " + json.dumps(rec), flush=True)

def run(args):
    try:
        p = subprocess.run([sys.executable, "-m", "openminion"] + args,
                           capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout, p.stderr
    except Exception as exc:
        return -1, "", "EXC %s" % exc

def dump(tag, text):
    text = (text or "").strip()
    if not text:
        emit(tag + ": <empty>")
        return
    step = 240
    for i in range(0, len(text), step):
        emit("%s[%d] %s" % (tag, i // step, text[i:i + step]))

rc, so, se = run(["--version"])
emit("version rc=%s out=%s err=%s" % (rc, so.strip(), se.strip()))
rc, so, se = run(["--help"])
emit("root-help rc=%s" % rc)
dump("root-help", so)
rc, so, se = run(["config", "--help"])
emit("config-help rc=%s" % rc)
dump("config-help", so)
rc, so, se = run(["config", "diff", "--help"])
emit("diff-help rc=%s err=%s" % (rc, se.strip()[:120]))
dump("diff-help", so)
rc, so, se = run(["config", "init", "--help"])
emit("init-help rc=%s" % rc)
dump("init-help", so)
rc, so, se = run(["config", "import", "--help"])
emit("import-help rc=%s" % rc)
dump("import-help", so)
rc, so, se = run(["config", "export", "--help"])
emit("export-help rc=%s" % rc)
dump("export-help", so)
rc, so, se = run(["config", "init"])
emit("init rc=%s out=%s err=%s" % (rc, so.strip()[:150], se.strip()[:150]))
home = Path(os.environ.get("HOME", "."))
files = []
for root, dirs, fs in os.walk(home):
    for f in fs:
        p = Path(root) / f
        files.append("%s size=%s" % (str(p.relative_to(home)), p.stat().st_size))
emit("files-after-init: " + ("; ".join(files)[:250]))
rc, so, se = run(["config", "show"])
emit("show rc=%s err=%s" % (rc, se.strip()[:120]))
dump("show", so)
rc, so, se = run(["config", "export"])
emit("export rc=%s err=%s" % (rc, se.strip()[:120]))
dump("export", so)
rc, so, se = run(["config", "diff", "/nonexistent/candidate.yaml"])
emit("diff-missing rc=%s err=%s" % (rc, se.strip()[:200]))
dump("diff-missing-out", so)
try:
    import yaml
    emit("yaml available %s" % yaml.__version__)
except Exception as exc:
    emit("yaml missing %s" % exc)
print("DONE")
