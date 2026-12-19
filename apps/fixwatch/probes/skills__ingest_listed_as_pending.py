"""skills: `openminion skill ingest` of a SKILL.md stages it and `skill list --json` shows it.

PASS: ingest returns ok with skill_id derived from the front-matter name ("zebra-notes" -> "zebra_notes"),
and `skill list --json` lists that id in pending_versions with the front-matter description, not yet in
the admitted catalogue. FAIL: ingest ok but the list misses it, shows the wrong id, or loses the description.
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
DESC = "Summarise zebra field notes into three bullet points."
rc, ing, raw = om("skill", "ingest", "--file", write_skill("zebra-notes", f"name: zebra-notes\ndescription: {DESC}\n"))
if rc or not ing or not ing.get("ok"):
    print(f"skill ingest failed rc={rc}: {raw[-300:]}")
    sys.exit(3)
rc, lst, raw = om("skill", "list", "--json")
if rc or not lst:
    print(f"skill list --json failed rc={rc}: {raw[-300:]}")
    sys.exit(3)
pending = [s for s in lst.get("pending_versions") or [] if s.get("skill_id") == ing.get("skill_id")]
admitted = [s for s in lst.get("skills") or [] if s.get("skill_id") == ing.get("skill_id")]
desc = (pending[0].get("one_liner") or pending[0].get("short_description")) if pending else None
obs = f"skill_id={ing.get('skill_id')!r} version={str(ing.get('version_hash'))[:12]} pending={len(pending)} admitted={len(admitted)} desc={desc!r}"
good = ing.get("skill_id") == "zebra_notes" and len(pending) == 1 and not admitted and desc == DESC
print(f"{'FIXED' if good else 'BUG'}: ingested SKILL.md is listed as a pending version; {obs}")
sys.exit(0 if good else 1)
