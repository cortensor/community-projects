"""skills: a SKILL.md front-matter `id:` is used verbatim as the skill id (regression area: upstream #329).

PASS: ingest returns skill_id == the declared id (not the slug of `name`), and `skill show <id> --version <hash>`
returns that skill with the right name. FAIL: the id is replaced/slugged, or show cannot find it.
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
SID = "fw.zebra-id-7"
rc, ing, raw = om("skill", "ingest", "--file",
                  write_skill("zz", f"name: zebra-notes\nid: {SID}\ndescription: Summarise zebra field notes.\n"))
if rc or not ing or not ing.get("ok"):
    print(f"skill ingest failed rc={rc}: {raw[-300:]}")
    sys.exit(3)
rc, show, raw = om("skill", "show", str(ing.get("skill_id")), "--version", str(ing.get("version_hash")))
sk = (show or {}).get("skill") or {}
obs = f"ingest_id={ing.get('skill_id')!r} show_rc={rc} show_id={sk.get('skill_id')!r} show_name={sk.get('name')!r}"
if rc == 0 and not sk:
    print(f"skill show output has no 'skill' object; cannot read it: {raw[:300]}")
    sys.exit(3)
good = ing.get("skill_id") == SID and rc == 0 and sk.get("skill_id") == SID and sk.get("name") == "zebra-notes"
print(f"{'FIXED' if good else 'BUG'}: declared front-matter id is the skill id; {obs}")
sys.exit(0 if good else 1)
