"""skills: after `skill admit` the skill moves from pending to the catalogue and `skill show <id>` works
without a version.

PASS: admit returns ok/admitted, `skill list --json` has the id in skills (status verified) and not in
pending_versions, and `skill show <id>` returns it. FAIL: admit ok but list/show disagree.
"""
import json
import os
import subprocess
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))


def na(what):  # exit 3: the API under test does not exist yet (report shows n/a)
    print(f"{what} not in this version")
    sys.exit(3)


init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)
CFG = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")
from pathlib import Path

# getpass.getuser() (used for the operator id) needs a login-name variable; the isolated env strips them.
os.environ.setdefault("USERNAME", "fwprobe")


def om(*args):
    """Run one `openminion` CLI command; return (rc, parsed JSON or None, raw stdout)."""
    p = subprocess.run([sys.executable, "-m", "openminion", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=240)
    try:
        return p.returncode, json.loads(p.stdout), p.stdout
    except ValueError:
        return p.returncode, None, (p.stdout + p.stderr)[-400:]


def write_skill(folder, front, body="# Zebra notes\n\nWhen asked about zebra field notes, reply with three bullets.\n"):
    d = Path("skills_src") / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text("---\n" + front + "---\n\n" + body, encoding="utf-8")
    return str(d / "SKILL.md")
rc, ing, raw = om("skill", "ingest", "--file",
                  write_skill("zebra-notes", "name: zebra-notes\ndescription: Summarise zebra field notes.\n"))
if rc or not ing or not ing.get("ok"):
    print(f"skill ingest failed rc={rc}: {raw[-300:]}")
    sys.exit(3)
sid, ver = str(ing["skill_id"]), str(ing["version_hash"])
rc, adm, raw = om("skill", "admit", "--skill-id", sid, "--version-hash", ver, "--expected-active-version-hash", "none",
                  "--target-status", "verified", "--reason", "probe", "--verification-check", "manual",
                  "--verification-result", "passed", "--verification-evidence-ref", "probe:evidence")
if rc or not adm or not adm.get("ok"):
    print(f"skill admit not accepted rc={rc}: {raw[-300:]}")
    sys.exit(3)
rc, lst, raw = om("skill", "list", "--json")
if rc or not lst:
    print(f"skill list --json failed rc={rc}: {raw[-300:]}")
    sys.exit(3)
cat = [s for s in lst.get("skills") or [] if s.get("skill_id") == sid]
pend = [s for s in lst.get("pending_versions") or [] if s.get("skill_id") == sid]
src, show, raw = om("skill", "show", sid)
sk = (show or {}).get("skill") or {}
obs = (f"admit_state={adm.get('admission_state')!r} catalogue={[(s.get('status'), s.get('version_hash', '')[:8]) for s in cat]} "
       f"pending={len(pend)} show_rc={src} show_id={sk.get('skill_id')!r}")
good = (len(cat) == 1 and cat[0].get("status") == "verified" and cat[0].get("version_hash") == ver and not pend
        and src == 0 and sk.get("skill_id") == sid)
print(f"{'FIXED' if good else 'BUG'}: admitted skill is in the catalogue and showable; {obs}")
sys.exit(0 if good else 1)
