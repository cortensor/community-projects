"""#329 check: does `openminion skill ingest` keep the declared skill_id? (offline, no model)"""
import json, os, sys, tempfile
from pathlib import Path
repo = Path(sys.argv[1]); sys.path.insert(0, str(repo))
from minionprobe.env import isolation_env, ingest_skill, ingest_and_admit, json_tail
from minionprobe.fakeprovider import FakeProvider, FakeScript
from minionprobe.runner import _prepare_local_home, SKILL_TEMPLATE
fake = FakeProvider(FakeScript()).start()
base = Path(tempfile.mkdtemp(prefix="mp-skill-"))
home = _prepare_local_home(base, fake)
os.environ.update(isolation_env(home))
f = home.root / "skills" / "release-codename" / "SKILL.md"
f.parent.mkdir(parents=True); f.write_text(SKILL_TEMPLATE.format(codename="CODENAME-TEST"), encoding="utf-8")
d = json_tail(ingest_skill(home, f).stdout)
a = ingest_and_admit(home, f, "minionprobe.release_codename")
listing = home.cli("skill", "list")
fake.stop()
print(json.dumps({"default_ok": d.get("ok"), "default_skill_id": d.get("skill_id"), "warnings": d.get("warnings"),
                  "admit_ok": a["admit_ok"], "admit_error": a["admit_error"], "listed": "release_codename" in listing.stdout}, indent=1))
