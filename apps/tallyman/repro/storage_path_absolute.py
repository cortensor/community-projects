"""A config written by `openminion setup` under one data root keeps writing sessions there when used under another."""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

py = sys.executable
base = Path(tempfile.mkdtemp(prefix="om-root-"))
A, B = base / "A", base / "B"

def om(root, *args):
    env = dict(os.environ, OPENMINION_HOME=str(root), OPENMINION_DATA_ROOT=str(root / ".openminion"),
               OPENAI_COMPATIBLE_API_KEY="placeholder", PYTHONIOENCODING="utf-8")
    return subprocess.run([py, "-m", "openminion", *args], env=env, capture_output=True, text=True)

import openminion; print("openminion", openminion.__version__, sys.platform)
r = om(A, "config", "init", "--provider", "echo")
cfg_a = A / ".openminion" / "agents.json"
print("config init rc", r.returncode, "->", cfg_a.exists())
storage = json.loads(cfg_a.read_text())["storage"]
print("storage.path written by `config init`:", storage.get("path"))

# Reuse the same config under a second, empty data root (e.g. a CI job, a container, a per-worker root).
(B / ".openminion").mkdir(parents=True)
shutil.copyfile(cfg_a, B / ".openminion" / "agents.json")
r = om(B, "--config", str(B / ".openminion" / "agents.json"), "run", "--session", "probe-session", "hello")
print("run under B rc", r.returncode, (r.stdout or r.stderr).strip()[:120])
a_db, b_db = A / ".openminion" / "state" / "openminion.db", B / ".openminion" / "state" / "openminion.db"
def has_session(db):
    if not db.exists(): return None
    import sqlite3
    c = sqlite3.connect(db)
    tabs = [t for (t,) in c.execute("select name from sqlite_master where type='table'")]
    hits = 0
    for t in tabs:
        cols = [x[1] for x in c.execute(f"pragma table_info({t})")]
        if "session_id" in cols:
            hits += c.execute(f"select count(*) from {t} where session_id like '%probe-session%'").fetchone()[0]
    return hits
print("rows for probe-session in A's database:", has_session(a_db))
print("rows for probe-session in B's database:", has_session(b_db))
shutil.rmtree(base, ignore_errors=True)
